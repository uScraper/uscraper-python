"""SDK unit tests against a stdlib mock server — no network, deterministic.

Covers the contract-critical behaviors: auth header shape, typed error
mapping, retry-with-honor-Retry-After, pagination draining, idempotency
key generation, and terminal-state polling.
"""

import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from uscraper import (
    Uscraper, RateLimitError, AuthenticationError, InsufficientCreditsError,
    UnsupportedCapabilityError, ValidationError,
)
from uscraper.types import Job, ScrapeResult


class MockApi(BaseHTTPRequestHandler):
    routes = {}
    hits = []

    def log_message(self, *args):
        pass

    def _handle(self):
        MockApi.hits.append((self.command, self.path, self.headers.get("Authorization")))
        for (method, prefix), responder in list(MockApi.routes.items()):
            if self.command == method and self.path.startswith(prefix):
                body = b""
                if self.command == "POST":
                    length = int(self.headers.get("Content-Length", 0))
                    body = self.rfile.read(length)
                status, payload, headers = responder(self, body)
                self.send_response(status)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode())
                return
        self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"code": "not_found", "title": "nf", "status": 404}).encode())

    do_GET = _handle
    do_POST = _handle


@pytest.fixture()
def server():
    MockApi.routes = {}
    MockApi.hits = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockApi)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
    srv.shutdown()


def client(server):
    return Uscraper("uc_test_" + "a" * 64, base_url=server, timeout=5, max_retries=2)


def test_auth_header_shape(server):
    def account(req, body):
        return 200, {"workspace": {}, "plan": {}, "limits": {}, "capabilities": {}}, None
    MockApi.routes[("GET", "/api/v1/account")] = account
    c = client(server)
    c.account()
    assert MockApi.hits[0][2].startswith("Bearer uc_test_")


def test_rate_limit_typed_error_with_retry_after(server):
    def limited(req, body):
        return 429, {"code": "rate_limited", "title": "Rate limit exceeded", "status": 429}, {"Retry-After": "0"}
    MockApi.routes[("GET", "/api/v1/account")] = limited
    c = client(server)
    with pytest.raises(RateLimitError) as exc:
        c.account()
    assert exc.value.code == "rate_limited"
    assert exc.value.retry_after == 0


def test_auth_error_typed(server):
    def unauth(req, body):
        return 401, {"code": "unauthorized", "title": "Invalid API key", "status": 401}, None
    MockApi.routes[("GET", "/api/v1/account")] = unauth
    c = client(server)
    with pytest.raises(AuthenticationError):
        c.account()


def test_insufficient_credits_402(server):
    def poor(req, body):
        return 402, {"code": "insufficient_credits", "title": "Insufficient credits", "status": 402}, None
    MockApi.routes[("POST", "/api/v1/scrape")] = poor
    c = client(server)
    with pytest.raises(InsufficientCreditsError):
        c.scrape("https://example.com/", wait=0)


def test_unsupported_capability_seam(server):
    def seam(req, body):
        return 422, {"code": "unsupported_capability", "title": "Unsupported capability", "status": 422}, None
    MockApi.routes[("POST", "/api/v1/scrape")] = seam
    c = client(server)
    with pytest.raises(UnsupportedCapabilityError):
        c.scrape("https://example.com/", extract={"schema": {}}, wait=0)


def test_scrape_sync_result_parsing(server):
    def scrape(req, body):
        payload = json.loads(body)
        assert payload["idempotency_key"].startswith("sdk-")
        return 200, {
            "job": {"id": "j1", "type": "scrape_urls", "status": "completed",
                    "pages_succeeded": 1, "pages_failed": 0, "credits_charged": 1},
            "records": [{"url": "https://example.com/", "data": {"title": "Example"}}],
        }, None
    MockApi.routes[("POST", "/api/v1/scrape")] = scrape
    c = client(server)
    result = c.scrape("https://example.com/")
    assert isinstance(result, ScrapeResult)
    assert result.job.status == "completed"
    assert result.records[0]["data"]["title"] == "Example"


def test_idempotency_key_stable_per_explicit_value(server):
    seen = []
    def scrape(req, body):
        seen.append(json.loads(body)["idempotency_key"])
        return 202, {"id": "j1", "type": "scrape_urls", "status": "queued"}, None
    MockApi.routes[("POST", "/api/v1/scrape")] = scrape
    c = client(server)
    c.scrape("https://example.com/", wait=0, idempotency_key="my-key")
    c.scrape("https://example.com/", wait=0, idempotency_key="my-key")
    assert seen == ["my-key", "my-key"]


def test_iter_records_drains_pagination(server):
    def records(req, body):
        if "cursor=" not in req.path:
            return 200, {"data": [{"url": "u1", "data": {}}], "next_cursor": "abc"}, None
        return 200, {"data": [{"url": "u2", "data": {}}], "next_cursor": None}, None
    MockApi.routes[("GET", "/api/v1/datasets/ds1/records")] = records
    c = client(server)
    rows = list(c.iter_records("ds1"))
    assert [r["url"] for r in rows] == ["u1", "u2"]


def test_wait_for_job_terminal(server):
    calls = {"n": 0}
    def job_status(req, body):
        calls["n"] += 1
        status = "running" if calls["n"] < 2 else "completed"
        return 200, {"id": "j1", "type": "scrape_urls", "status": status}, None
    MockApi.routes[("GET", "/api/v1/jobs/j1")] = job_status
    c = client(server)
    job = c.wait_for_job("j1", timeout=10, poll_interval=0.05)
    assert job.status == "completed"
    assert job.is_terminal


def test_wait_for_job_timed_out_is_terminal(server):
    def job_status(req, body):
        return 200, {"id": "j-timeout", "type": "scrape_urls", "status": "timed_out"}, None
    MockApi.routes[("GET", "/api/v1/jobs/j-timeout")] = job_status
    c = client(server)
    job = c.wait_for_job("j-timeout", timeout=2, poll_interval=0.01)
    assert job.status == "timed_out"
    assert job.is_terminal


def test_scrape_serializes_presets_flat_under_extract(server):
    seen = {}
    def scrape(req, body):
        payload = json.loads(body)
        seen.update(payload["extract"])
        return 202, {"id": "j1", "type": "scrape_urls", "status": "queued"}, None
    MockApi.routes[("POST", "/api/v1/scrape")] = scrape
    c = client(server)
    c.scrape("https://example.com/", extract={"presets": ["uscraper.preset.markdown"]}, wait=0)
    assert seen == {"presets": ["uscraper.preset.markdown"]}
    assert "extraction" not in seen


def test_crawl_serializes_presets_flat_under_extract(server):
    seen = {}
    def crawl(req, body):
        payload = json.loads(body)
        seen.update(payload["extract"])
        return 202, {"id": "j-crawl", "type": "crawl_site", "status": "queued"}, None
    MockApi.routes[("POST", "/api/v1/crawl")] = crawl
    c = client(server)
    c.crawl("https://example.com/", extract={"presets": ["uscraper.preset.markdown"]})
    assert seen == {"presets": ["uscraper.preset.markdown"]}
    assert "extraction" not in seen


def test_extract_with_ai_stops_polling_on_timed_out(server):
    def run_status(req, body):
        return 200, {"uuid": "r1", "status": "timed_out"}, None
    def run_create(req, body):
        return 202, {"uuid": "r1", "status": "queued"}, None
    def confirm(req, body):
        return 200, {"uuid": "p1", "status": "confirmed"}, None
    def plan(req, body):
        return 200, {"uuid": "p1", "status": "validated", "plan": {"fields": []}}, None

    # specific routes precede the less specific /plans prefix because the mock
    # uses prefix matching in insertion order
    MockApi.routes[("GET", "/api/v1/ai-extraction/runs/r1")] = run_status
    MockApi.routes[("POST", "/api/v1/ai-extraction/plans/p1/runs")] = run_create
    MockApi.routes[("POST", "/api/v1/ai-extraction/plans/p1/confirm")] = confirm
    MockApi.routes[("POST", "/api/v1/ai-extraction/plans")] = plan

    c = client(server)
    run = c.extract_with_ai("extract titles", ["https://example.com/"], timeout=2, poll_interval=0.01)
    assert run["status"] == "timed_out"


def test_validation_errors_carried(server):
    def bad(req, body):
        return 422, {"code": "validation_failed", "title": "Validation failed", "status": 422,
                     "errors": {"urls": ["required"]}}, None
    MockApi.routes[("POST", "/api/v1/scrape")] = bad
    c = client(server)
    with pytest.raises(ValidationError) as exc:
        c.scrape([], wait=0)
    assert exc.value.errors == {"urls": ["required"]}

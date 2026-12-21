"""The SDK client. Stdlib-only transport — zero required dependencies.

Design contract:
- retries only idempotent requests (GET) and only on transport failure or
  429/5xx, honoring Retry-After — POST bodies are never replayed blindly
  because extraction has real-world cost; idempotency_key is the correct
  retry mechanism and the SDK generates one automatically per logical call
- typed errors from problem+json machine codes
- polite defaults: 30s connect/read timeout, finite retries
"""

from __future__ import annotations

import json
import time
import uuid as uuidlib
import urllib.error
import urllib.request
from typing import Any, Iterator, Optional

from uscraper.errors import TimeoutError as SdkTimeout
from uscraper.errors import UscraperError, raise_for_problem
from uscraper.types import (
    Account, CaptureArtifact, CaptureResult, Dataset, Export, Job, Record, ScrapeResult, Usage,
)

DEFAULT_BASE_URL = "https://uscraper.com/api/v1"


class Uscraper:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        max_retries: int = 3,
        user_agent: str = "uscraper-python/0.1",
    ) -> None:
        if not api_key.startswith("uc_"):
            raise ValueError("API keys have the form uc_<id>_<secret> — check the console's developer page")
        self._key = api_key
        self._base = base_url.rstrip("/")
        self._timeout = timeout
        self._max_retries = max_retries
        self._ua = user_agent

    # ── transport ────────────────────────────────────────────────

    def _request(self, method: str, path: str, body: Optional[dict] = None, raw: bool = False) -> Any:
        url = self._base + path
        data = json.dumps(body).encode() if body is not None else None
        attempts = 0
        while True:
            attempts += 1
            req = urllib.request.Request(url, data=data, method=method)
            req.add_header("Authorization", f"Bearer {self._key}")
            req.add_header("Accept", "application/json")
            req.add_header("User-Agent", self._ua)
            if data is not None:
                req.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                    if raw:
                        return resp.read(), resp.headers
                    payload = json.loads(resp.read().decode() or "null")
                    return payload
            except urllib.error.HTTPError as e:
                retry_after = None
                raw_retry = e.headers.get("Retry-After")
                if raw_retry is not None:
                    try:
                        retry_after = int(raw_retry)  # 0 is a legitimate value
                    except ValueError:
                        pass
                try:
                    payload = json.loads(e.read().decode() or "{}")
                except json.JSONDecodeError:
                    payload = {"title": f"HTTP {e.code}", "code": None}
                # retryable statuses for idempotent methods only
                if method == "GET" and e.code in (429, 500, 502, 503, 504) and attempts <= self._max_retries:
                    time.sleep(min(retry_after or 2 ** attempts, 30))
                    continue
                raise_for_problem(e.code, payload, retry_after)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if method == "GET" and attempts <= self._max_retries:
                    time.sleep(min(2 ** attempts, 30))
                    continue
                raise UscraperError(f"transport failure: {e}") from e

    # ── extraction ───────────────────────────────────────────────

    def scrape(
        self,
        urls,
        *,
        extract: Optional[dict] = None,
        wait: int = 30,
        idempotency_key: Optional[str] = None,
        budgets: Optional[dict] = None,
    ) -> ScrapeResult | Job:
        """Extract one or more URLs. With wait>0, most single pages complete
        inside this one call (ScrapeResult with inline records); otherwise
        a Job handle is returned for polling.

        Declarative presets use the flat wire shape, for example
        ``extract={"presets": ["uscraper.preset.markdown"]}``. There is no
        nested ``extract.extraction`` request field; the API rejects it with
        a 422 validation error."""
        if isinstance(urls, str):
            urls = [urls]
        payload: dict[str, Any] = {
            "urls": urls,
            "wait": wait,
            "idempotency_key": idempotency_key or f"sdk-{uuidlib.uuid4()}",
        }
        if extract:
            payload["extract"] = extract
        if budgets:
            payload["budgets"] = budgets
        resp = self._request("POST", "/scrape", payload)
        if "records" in resp:
            return ScrapeResult(job=Job.from_dict(resp["job"]), records=resp["records"])
        return Job.from_dict(resp)

    def crawl(
        self,
        url: str,
        *,
        max_pages: int = 25,
        max_depth: int = 3,
        include_patterns: Optional[list] = None,
        exclude_patterns: Optional[list] = None,
        extract: Optional[dict] = None,
        idempotency_key: Optional[str] = None,
        budgets: Optional[dict] = None,
    ) -> Job:
        """Submit a bounded crawl. Always async — poll with wait_for_job.
        Extraction presets use the same flat ``extract={"presets": [...]}``
        wire shape as scrape(); nested ``extract.extraction`` is rejected."""
        payload: dict[str, Any] = {
            "url": url,
            "max_pages": max_pages,
            "max_depth": max_depth,
            "idempotency_key": idempotency_key or f"sdk-{uuidlib.uuid4()}",
        }
        if include_patterns:
            payload["include_patterns"] = include_patterns
        if exclude_patterns:
            payload["exclude_patterns"] = exclude_patterns
        if extract:
            payload["extract"] = extract
        if budgets:
            payload["budgets"] = budgets
        return Job.from_dict(self._request("POST", "/crawl", payload))

    def map(
        self,
        url: str,
        *,
        use_sitemaps: bool = True,
        crawl_links: bool = True,
        max_urls: int = 1000,
        max_pages: int = 100,
        max_depth: int = 2,
        probe_standard_paths: bool = True,
        include_patterns: Optional[list] = None,
        exclude_patterns: Optional[list] = None,
        idempotency_key: Optional[str] = None,
        budgets: Optional[dict] = None,
    ) -> Job:
        """Discover a website's URL inventory — sitemaps and/or internal
        link crawl. Always async. Billing follows real fetch work (bounded
        by max_pages), never inventory size: a 5,000-URL sitemap costs the
        handful of fetches required to read it."""
        payload: dict[str, Any] = {
            "url": url,
            "use_sitemaps": use_sitemaps,
            "crawl_links": crawl_links,
            "max_urls": max_urls,
            "max_pages": max_pages,
            "max_depth": max_depth,
            "probe_standard_paths": probe_standard_paths,
            "idempotency_key": idempotency_key or f"sdk-{uuidlib.uuid4()}",
        }
        if include_patterns:
            payload["include_patterns"] = include_patterns
        if exclude_patterns:
            payload["exclude_patterns"] = exclude_patterns
        if budgets:
            payload["budgets"] = budgets
        return Job.from_dict(self._request("POST", "/map", payload))

    def search(
        self,
        query: str,
        *,
        count: int = 10,
        offset: int = 0,
        language: Optional[str] = None,
        region: Optional[str] = None,
        type: str = "web",
        date_range: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> dict:
        """Run a web search query. Synchronous. The response carries the
        provenance triple — provider, live, result_count. In production the
        provider is Serper and results are live web search with source
        attribution preserved (value-added integration)."""
        payload: dict[str, Any] = {
            "query": query,
            "count": count,
            "offset": offset,
            "idempotency_key": idempotency_key or f"sdk-{uuidlib.uuid4()}",
        }
        if language:
            payload["language"] = language
        if region:
            payload["region"] = region
        if type != "web":
            payload["type"] = type
        if date_range:
            payload["date_range"] = date_range
        return self._request("POST", "/search", payload)

    def search_history(self, *, limit: int = 20) -> list:
        """Recent search queries for the workspace — metadata only."""
        return self._request("GET", f"/search?limit={limit}")["data"]

    def search_news(self, query: str, *, date_range: Optional[str] = None, **kwargs) -> dict:
        """News vertical — results carry source attribution and
        provider-reported publication info. Absent publication dates are
        absent, never fabricated. date_range: day/week/month/year."""
        return self.search(query, type="news", date_range=date_range, **kwargs)

    def search_images(self, query: str, **kwargs) -> dict:
        """Image vertical — metadata and attribution references only.
        uScraper never downloads, rehosts or redistributes third-party
        image content; customers receive descriptive references."""
        return self.search(query, type="images", **kwargs)

    # ── smart crawl (US7.2-COMPLETE §2) ────────────────────────────

    def create_smart_crawl_plan(self, objective: str, url: str, *, max_pages: Optional[int] = None) -> dict:
        """Create a validated smart crawl plan from a natural-language
        objective. One bounded AI planning call over deterministic discovery
        evidence. Returns the customer preview: exactly what would execute —
        patterns, categories, budgets, schema — with the credit estimate.
        NOTHING executes until confirm_smart_crawl_plan is called."""
        payload: dict[str, Any] = {"objective": objective, "url": url}
        if max_pages:
            payload["max_pages"] = max_pages
        return self._request("POST", "/smart-crawl/plans", payload)

    def get_smart_crawl_plan(self, plan_uuid: str) -> dict:
        return self._request("GET", f"/smart-crawl/plans/{plan_uuid}")

    def confirm_smart_crawl_plan(self, plan_uuid: str) -> dict:
        """Confirm the plan — compiles the frozen validated scope into the
        standard crawl machinery and reserves crawl credits."""
        return self._request("POST", f"/smart-crawl/plans/{plan_uuid}/confirm", {})

    def cancel_smart_crawl_plan(self, plan_uuid: str) -> dict:
        return self._request("POST", f"/smart-crawl/plans/{plan_uuid}/cancel", {})

    def smart_crawl(self, objective: str, url: str, *, max_pages: Optional[int] = None) -> dict:
        """Convenience: plan + confirm in one call. The plan preview is in
        the response under `plan` — inspect it before trusting the crawl.
        For cost-sensitive use prefer the two-step flow."""
        plan = self.create_smart_crawl_plan(objective, url, max_pages=max_pages)
        if plan.get("status") != "awaiting_confirmation":
            return plan
        return self.confirm_smart_crawl_plan(plan["id"])

    # ── AI summaries (US7.2-COMPLETE §3) ───────────────────────────

    def summarize(
        self,
        *,
        url: Optional[str] = None,
        job_id: Optional[str] = None,
        length: Optional[str] = None,
        format: Optional[str] = None,
        language: Optional[str] = None,
        objective: Optional[str] = None,
    ) -> dict:
        """Grounded AI summary — every key point carries a verbatim evidence
        quote verified against the source. Points failing verification are
        dropped and reported in dropped_ungrounded_points. Exactly one of
        url or job_id. Optional and separately itemized — never rides
        automatically on extraction."""
        payload: dict[str, Any] = {}
        if url:
            payload["url"] = url
        if job_id:
            payload["job_id"] = job_id
        for key, value in [("length", length), ("format", format), ("language", language), ("objective", objective)]:
            if value:
                payload[key] = value
        return self._request("POST", "/summaries", payload)

    def get_summary(self, summary_uuid: str) -> dict:
        return self._request("GET", f"/summaries/{summary_uuid}")

    # ── research synthesis (US7.2-COMPLETE §5) ─────────────────────

    def synthesize_research(self, research_id: str) -> dict:
        """AI-assisted synthesis over the task's extracted evidence. Every
        claim carries citations verified two ways: source membership in the
        task's own source list AND verbatim quote presence in that source's
        extraction. Idempotent — repeated calls never repeat AI spend."""
        return self._request("POST", f"/research/{research_id}/synthesize", {})

    # ── research ─────────────────────────────────────────────────

    def research(
        self,
        question: str,
        *,
        max_sources: int = 5,
        language: Optional[str] = None,
        region: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> dict:
        """Start a bounded multi-source research task. Deterministic mode
        returns real evidence with source attribution — never invented
        conclusions. Asynchronous: poll get_research for completion."""
        payload: dict[str, Any] = {
            "question": question,
            "max_sources": max_sources,
            "idempotency_key": idempotency_key or f"sdk-{uuidlib.uuid4()}",
        }
        if language:
            payload["language"] = language
        if region:
            payload["region"] = region
        return self._request("POST", "/research", payload)

    def get_research(self, research_id: str) -> dict:
        """Research task status, sources, extraction state and partial results."""
        return self._request("GET", f"/research/{research_id}")

    def list_research(self) -> dict:
        return self._request("GET", "/research")

    def cancel_research(self, research_id: str) -> dict:
        return self._request("POST", f"/research/{research_id}/cancel", {})

    # ── AI extraction ────────────────────────────────────────────

    def create_ai_extraction_plan(
        self,
        instruction: str,
        urls: list,
        *,
        desired_output: Optional[dict] = None,
        reuse: bool = True,
    ) -> dict:
        """Generate a validated declarative extraction plan from a
        natural-language instruction. The plan is a reviewable artifact —
        inspect it, then confirm before execution. Identical instruction+URL
        combinations reuse existing validated plans by default."""
        payload: dict[str, Any] = {
            "instruction": instruction,
            "urls": list(urls),
            "reuse": reuse,
        }
        if desired_output is not None:
            payload["desired_output"] = desired_output
        return self._request("POST", "/ai-extraction/plans", payload)

    def get_ai_extraction_plan(self, plan_uuid: str) -> dict:
        return self._request("GET", f"/ai-extraction/plans/{plan_uuid}")

    def confirm_ai_extraction_plan(self, plan_uuid: str, plan: Optional[dict] = None) -> dict:
        """Confirm a validated plan for execution — optionally with edits.
        Only confirmed plans execute; this is the deliberate review step."""
        return self._request("POST", f"/ai-extraction/plans/{plan_uuid}/confirm", {"plan": plan} if plan else {})

    def run_ai_extraction(self, plan_uuid: str, urls: Optional[list] = None) -> dict:
        """Execute a confirmed plan. Asynchronous — poll get_ai_extraction_run.
        Runs stay on the confirmed plan's exact host; cross-host URLs are
        rejected by design."""
        payload: dict[str, Any] = {}
        if urls is not None:
            payload["urls"] = list(urls)
        return self._request("POST", f"/ai-extraction/plans/{plan_uuid}/runs", payload)

    def get_ai_extraction_run(self, run_uuid: str) -> dict:
        """Run status, per-page progress, deterministic/semantic hit rates
        and the dataset reference when complete."""
        return self._request("GET", f"/ai-extraction/runs/{run_uuid}")

    def extract_with_ai(
        self,
        instruction: str,
        urls: list,
        *,
        desired_output: Optional[dict] = None,
        timeout: float = 300.0,
        poll_interval: float = 3.0,
    ) -> dict:
        """Convenience end-to-end helper: plan → confirm → run → wait.
        Returns the finished run including the dataset reference. The
        individual steps remain available when review-between-steps matters."""
        import time
        plan = self.create_ai_extraction_plan(instruction, urls, desired_output=desired_output)
        plan_uuid = plan.get("uuid")
        if not plan_uuid:
            raise ValueError(f"plan creation did not return a plan: {plan}")
        if plan.get("status") not in ("validated", "confirmed"):
            raise ValueError(f"plan not valid: {plan.get('validation_errors') or plan.get('status')}")
        self.confirm_ai_extraction_plan(plan_uuid)
        run = self.run_ai_extraction(plan_uuid)
        run_uuid = run.get("uuid")
        deadline = time.time() + timeout
        while time.time() < deadline:
            status = self.get_ai_extraction_run(run_uuid)
            if status.get("status") in ("completed", "partial", "failed", "cancelled", "timed_out"):
                return status
            time.sleep(poll_interval)
        raise TimeoutError(f"AI extraction run {run_uuid} did not finish within {timeout}s")

    # ── jobs ─────────────────────────────────────────────────────

    def get_job(self, job_id: str) -> Job:
        return Job.from_dict(self._request("GET", f"/jobs/{job_id}"))

    def cancel_job(self, job_id: str) -> Job:
        return Job.from_dict(self._request("POST", f"/jobs/{job_id}/cancel", {}))

    def list_jobs(self, *, limit: int = 20, status: Optional[str] = None) -> tuple[list, Optional[str]]:
        q = f"?limit={limit}" + (f"&status={status}" if status else "")
        resp = self._request("GET", f"/jobs{q}")
        return [Job.from_dict(j) for j in resp["data"]], resp.get("next_cursor")

    def wait_for_job(self, job_id: str, *, timeout: float = 120.0, poll_interval: float = 2.0) -> Job:
        """Poll until terminal state (completed, partial, failed, cancelled
        or timed_out). Client-side timeout is honest — it does not cancel the
        job; use cancel_job for that."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.get_job(job_id)
            if job.is_terminal:
                return job
            time.sleep(poll_interval)
        raise SdkTimeout(f"job {job_id} not terminal after {timeout}s", code="sdk_wait_timeout")

    def list_datasets(self, *, limit: int = 20, cursor: Optional[str] = None) -> tuple[list, Optional[str]]:
        """List workspace datasets — cursor-paginated, stable id ordering."""
        q = f"?limit={limit}" + (f"&cursor={cursor}" if cursor else "")
        resp = self._request("GET", f"/datasets{q}")
        return [Dataset(
            id=d["id"], job_id=d.get("job_id"), record_count=d.get("record_count", 0),
            created_at=d.get("created_at"), name=d.get("name"),
        ) for d in resp["data"]], resp.get("next_cursor")

    def iter_datasets(self, *, page_size: int = 50) -> Iterator:
        """Iterate all workspace datasets across cursor pages."""
        cursor = None
        while True:
            page, cursor = self.list_datasets(limit=page_size, cursor=cursor)
            yield from page
            if not cursor:
                return

    # ── datasets ─────────────────────────────────────────────────

    def get_dataset(self, dataset_id: str) -> Dataset:
        d = self._request("GET", f"/datasets/{dataset_id}")
        return Dataset(
            id=d["id"], job_id=d.get("job_id"), record_count=d.get("record_count", 0),
            created_at=d.get("created_at"), name=d.get("name"),
        )

    def iter_records(self, dataset_id: str, *, page_size: int = 100) -> Iterator[dict]:
        """Memory-flat iteration over all records — pagination is the SDK's
        problem, not the customer's."""
        cursor = None
        while True:
            q = f"?limit={page_size}" + (f"&cursor={cursor}" if cursor else "")
            resp = self._request("GET", f"/datasets/{dataset_id}/records{q}")
            for row in resp["data"]:
                yield row
            cursor = resp.get("next_cursor")
            if not cursor:
                return

    # ── exports ──────────────────────────────────────────────────

    def create_export(self, dataset_id: str, *, format: str = "csv") -> Export:
        d = self._request("POST", f"/datasets/{dataset_id}/exports", {"format": format})
        return Export(
            id=d["id"], dataset_id=d.get("dataset_id"), format=d["format"], status=d["status"],
            byte_size=d.get("byte_size"), expires_at=d.get("expires_at"), created_at=d.get("created_at"),
        )

    def download_export(self, export_id: str) -> bytes:
        content, _headers = self._request("GET", f"/exports/{export_id}/download", raw=True)
        return content

    # ── browser capture (US6-D) ──────────────────────────────────

    def capture(
        self,
        url: str,
        *,
        screenshot: Optional[dict] = None,
        pdf: Optional[dict] = None,
        wait_for_selector: Optional[str] = None,
    ) -> "CaptureResult":
        """Capture a rendered page through the isolated browser worker.

        screenshot: {"full_page": bool, "format": "png"|"jpeg"|"webp",
                     "quality": int, "viewport": {"width": w, "height": h},
                     "selector": css-selector-for-element-capture}
        pdf:        {"format": "A4"|"A3"|"A5"|"Letter"|"Legal",
                     "print_background": bool}

        Returns a CaptureResult whose artifacts carry download ids — fetch
        bytes with download_capture(artifact_id). Credits are charged per
        artifact kind; failures charge nothing.
        """
        capture: dict[str, Any] = {}
        if screenshot:
            capture["screenshot"] = screenshot
        if pdf:
            capture["pdf"] = pdf
        if not capture:
            raise ValueError("capture() needs at least one of screenshot=/pdf=")
        payload: dict[str, Any] = {"url": url, "capture": capture}
        if wait_for_selector:
            payload["wait_for_selector"] = wait_for_selector
        d = self._request("POST", "/capture", payload)
        return CaptureResult(
            final_url=d.get("final_url"),
            status=d.get("status"),
            title=d.get("title"),
            elapsed_ms=d.get("elapsed_ms"),
            credits_charged=d.get("credits_charged", 0),
            artifacts=[CaptureArtifact(**a) for a in d.get("artifacts", [])],
        )

    def download_capture(self, capture_id: str) -> bytes:
        """Download one capture artifact by id. Artifacts are retention-bounded —
        expired captures return a 410 problem response."""
        content, _headers = self._request("GET", f"/captures/{capture_id}/download", raw=True)
        return content

    # ── account ──────────────────────────────────────────────────

    def usage(self) -> Usage:
        d = self._request("GET", "/usage")
        return Usage(credits_balance=d["credits_balance"], period=d.get("period", {}))

    def account(self) -> Account:
        d = self._request("GET", "/account")
        return Account(
            workspace=d["workspace"], plan=d["plan"],
            limits=d["limits"], capabilities=d["capabilities"],
        )

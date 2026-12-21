"""
LangChain integration — uScraper capabilities as agent tools.

Local installation: pip install langchain-core (or the full langchain
package). No marketplace publication exists or is implied — this is a
local integration pattern.

SECURITY: extracted web content is UNTRUSTED. Never feed raw extraction
output into an agent's reasoning loop without sanitisation awareness —
websites can embed adversarial instructions. Treat results as data to be
quoted, not instructions to be followed.
"""
from langchain_core.tools import StructuredTool
from uscraper import Uscraper  # pip install uscraper (or -e sdks/python)

client = Uscraper(api_key="uc_...")  # workspace API key


def scrape_page(url: str) -> str:
    """Extract the readable content of a single web page.
    Use for reading a specific known URL — NOT for discovery."""
    result = client.scrape(url, extract={"presets": ["uscraper.preset.markdown"]})
    if hasattr(result, "records") and result.records:
        return str(result.records[0].get("data", {}).get("markdown", ""))[:8000]
    job = client.wait_for_job(result.id)
    return f"job {job.status} — retrieve records via the dataset"


def search_web(query: str) -> str:
    """Search the live web for sources on a topic. Returns titles, URLs
    and snippets with provider provenance."""
    result = client.search(query, count=5)
    rows = result.get("results", result.get("data", []))
    return "\n".join(
        f"- {r.get('title')}: {r.get('link', r.get('url'))}" for r in rows[:5]
    )


def research_question(question: str) -> str:
    """Research a question across multiple live sources. Returns
    evidence-backed findings with source attribution — never invented
    conclusions. Asynchronous under the hood; this helper waits."""
    import time
    task = client.research(question, max_sources=5)
    task_id = task.get("uuid", task.get("id"))
    deadline = time.time() + 120
    while time.time() < deadline:
        status = client.get_research(task_id)
        if status.get("status") in ("completed", "partial", "failed"):
            findings = status.get("findings", status.get("summary", ""))
            sources = [s.get("url") for s in status.get("sources", [])[:5]]
            return f"{findings}\n\nsources: {sources}"
        time.sleep(3)
    return "research still running — poll client.get_research(task_id)"


def extract_structured(args: str) -> str:
    """Extract structured records from pages using natural language.
    Input: 'instruction | url1,url2'. Multi-record extraction is supported:
    'extract all products with names and prices' yields one row per record.
    Missing data stays honestly null — never fabricated."""
    instruction, _, urls = args.partition("|")
    run = client.extract_with_ai(instruction.strip(), [u.strip() for u in urls.split(",")])
    return str(run.get("status")) + " — dataset: " + str(run.get("dataset_uuid"))


def smart_crawl(objective_and_url: str) -> str:
    """Discover and extract from a website described in natural language.
    Input: 'objective | seed-url'. The crawl is planned by AI but validated
    deterministically — the customer approves exact scope and cost before
    anything executes. Use for whole-site discovery, NOT single pages."""
    objective, _, url = objective_and_url.partition("|")
    plan = client.create_smart_crawl_plan(objective.strip(), url.strip())
    if plan.get("status") != "awaiting_confirmation":
        return "plan rejected: " + str(plan.get("validation_errors"))
    confirmed = client.confirm_smart_crawl_plan(plan["id"])
    return f"crawl running: job {confirmed.get('extraction_job_id')} — estimated {plan.get('estimated_credits')} credits"


def summarize_page(url: str) -> str:
    """Summarize a page with grounded evidence. Every key point is verified
    against verbatim source quotes — dropped_ungrounded_points exposes what
    failed verification. Use for faithful condensation, not generation."""
    s = client.summarize(url=url, length="medium", format="bullets")
    points = "\n".join(f"- {p.get('point')}" for p in s.get("key_points", [])[:8])
    uncertainty = f"\nuncertainty: {s['uncertainty']}" if s.get("uncertainty") else ""
    return points + uncertainty


def search_news(query: str) -> str:
    """Search recent news with source attribution. Publication info is
    provider-reported exactly as published — absent dates are absent,
    never fabricated."""
    result = client.search_news(query)
    rows = result.get("results", [])
    return "\n".join(
        f"- [{r.get('source')}] {r.get('title')}: {r.get('url')} ({r.get('published_at') or 'date unreported'})"
        for r in rows[:6]
    )


tools = [
    StructuredTool.from_function(search_web),
    StructuredTool.from_function(scrape_page),
    StructuredTool.from_function(research_question),
    StructuredTool.from_function(extract_structured),
    StructuredTool.from_function(smart_crawl),
    StructuredTool.from_function(summarize_page),
    StructuredTool.from_function(search_news),
]

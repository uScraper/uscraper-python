"""AI extraction quickstart — natural-language structured data.

    export USCRAPER_API_KEY=uc_...
    python ai_extraction.py

What this demonstrates:
- plan generation is a reviewable artifact (inspect before execution)
- multi-record extraction: 'extract all X' yields one dataset row per record
- honest missing data: unavailable fields are null, never invented
- exact credit accounting through the same ledger as every capability
"""

import os

from uscraper import Uscraper

client = Uscraper(os.environ["USCRAPER_API_KEY"])

# step 1 — the plan. Nothing executes yet; the plan is validated against
# a representative page and returned for review.
plan = client.create_ai_extraction_plan(
    "Extract all products with names, prices and availability — one row per product",
    ["https://example-shop.test/catalogue"],
)
print("plan status:", plan.get("status"))
print("record structure:", plan.get("plan", {}).get("record_structure"))
for field in plan.get("plan", {}).get("fields", []):
    print(f"  field: {field['name']} ({field['type']})")

if plan.get("status") != "validated":
    raise SystemExit(f"plan needs review: {plan.get('validation_errors')}")

# step 2 — confirmation is deliberate. Only confirmed plans execute.
client.confirm_ai_extraction_plan(plan["uuid"])

# step 3 — execution is asynchronous (measured semantic latency means
# sync extraction would time out on real workloads)
run = client.run_ai_extraction(plan["uuid"])
print("run:", run.get("uuid"), run.get("status"))

# step 4 — poll honestly, then read the dataset
import time

deadline = time.time() + 300
while time.time() < deadline:
    status = client.get_ai_extraction_run(run["uuid"])
    if status.get("status") in ("completed", "partial", "failed", "cancelled", "timed_out"):
        break
    time.sleep(3)

print("finished:", status.get("status"))
print("routing efficiency — semantic calls:", status.get("semantic_calls"),
      "deterministic hits:", status.get("deterministic_field_hits"))

if status.get("dataset_uuid"):
    for record in client.iter_records(status["dataset_uuid"]):
        print(record["data"])

usage = client.usage()
print("credits remaining:", usage.credits_balance)

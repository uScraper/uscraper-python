"""Quickstart — first extraction in five lines.

    pip install uscraper  # or: pip install -e sdks/python (local)
    export USCRAPER_API_KEY=uc_...
    python quickstart.py
"""

import os
import sys

from uscraper import Uscraper

client = Uscraper(os.environ["USCRAPER_API_KEY"])

# most single pages complete inside this one call — wait holds the
# response server-side for up to 30 seconds
result = client.scrape(
    "https://example.com/",
    extract={"metadata": True, "links": True},
)

if hasattr(result, "records"):
    for record in result.records:
        print(record["url"], "->", record["data"].get("metadata", {}).get("title", "(no title)"))
else:
    # still running — poll honestly
    job = client.wait_for_job(result.id)
    print("job finished:", job.status, f"({job.pages_succeeded} pages)")

usage = client.usage()
print(f"credits remaining: {usage.credits_balance}")

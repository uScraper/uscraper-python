"""Browser capture quickstart — screenshots and PDFs through the isolated
rendering pipeline.

    pip install uscraper
    export USCRAPER_API_KEY=uc_...
    python capture.py

Credits: screenshots cost 3 credits, PDFs 4 — charged only on success.
Artifacts are retention-bounded (default 30 days); download promptly.
"""
import os
import sys

from uscraper import Uscraper

client = Uscraper(api_key=os.environ["USCRAPER_API_KEY"])

# one render can yield several artifacts — page is loaded once, captured twice
result = client.capture(
    "https://quotes.toscrape.com/",
    screenshot={
        "full_page": True,
        "format": "png",           # png | jpeg | webp
        # "viewport": {"width": 390, "height": 844},   # mobile-shaped viewport
        # "selector": ".quote",                        # element-only capture
    },
    pdf={"format": "A4", "print_background": True},
)

print(f"{result.final_url} — {result.credits_charged} credits, {result.elapsed_ms}ms")
for artifact in result.artifacts:
    data = client.download_capture(artifact.id)
    filename = f"capture.{artifact.format}"
    with open(filename, "wb") as fh:
        fh.write(data)
    print(f"  {artifact.kind}: {len(data)} bytes → {filename}")

# uscraper-python

Official Python SDK for the uScraper web extraction API. Zero required
dependencies — the transport is pure standard library.

```python
from uscraper import Uscraper

client = Uscraper("uc_your_key_here")

# single-page extraction — most complete inside one call
result = client.scrape("https://example.com/", extract={"metadata": True})
for record in getattr(result, "records", []):
    print(record["data"])

# multi-page crawl — always async
job = client.crawl("https://example.com/", max_pages=25)
job = client.wait_for_job(job.id, timeout=300)

# datasets stream memory-flat — pagination is handled for you
for record in client.iter_records(job.dataset_id):
    process(record)

# typed errors branch on stable machine codes
from uscraper import RateLimitError, InsufficientCreditsError
try:
    client.scrape("https://example.com/")
except RateLimitError as e:
    time.sleep(e.retry_after)
except InsufficientCreditsError:
    upgrade_plan()
```

Development install (not yet published to PyPI — pending owner approval):

```
pip install -e sdks/python
pytest sdks/python/tests
```

## Documentation

Full API reference: https://uscraper.com/developers

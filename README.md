# uscraper-python

Official Python SDK for the uScraper web extraction API. Zero required
dependencies — the transport is pure standard library.

## Install

```bash
pip install uscraper
```

## Quick start

```python
import time
from uscraper import Uscraper, RateLimitError, InsufficientCreditsError

client = Uscraper("uc_your_key_here")

# single-page extraction — most pages complete inside one call
result = client.scrape(
    "https://example.com/",
    extract={"presets": ["uscraper.preset.markdown"]},
)
for record in getattr(result, "records", []):
    print(record["data"].get("markdown", ""))

# multi-page crawl — always async
job = client.crawl("https://example.com/", max_pages=25)
job = client.wait_for_job(job.id, timeout=300)

# datasets stream memory-flat — pagination is handled for you
for record in client.iter_records(job.dataset_id):
    process(record)

# typed errors branch on stable machine codes
try:
    client.scrape("https://example.com/")
except RateLimitError as e:
    time.sleep(e.retry_after)
except InsufficientCreditsError:
    upgrade_plan()
```

## Extraction presets and job states

Pass declarative presets directly under `extract["presets"]` — this is the wire
contract:

```python
client.scrape(
    "https://example.com/",
    extract={"presets": ["uscraper.preset.markdown"]},
)
```

There is no nested `extract["extraction"]` request field; the API rejects that
shape with a 422 validation error rather than silently ignoring it. Likewise,
`extract={"markdown": True}` is not a preset request — use the explicit preset
identifier above.

`wait_for_job()` and `Job.is_terminal` treat `completed`, `partial`, `failed`,
`cancelled` and `timed_out` as terminal job states. A `timed_out` job hit its
wall-clock budget and will never resume; retrieve any partial dataset it
produced, or submit a narrower job.

## Development

```bash
# from the SDK repository root
pip install -e .[dev]
pytest tests
```

## Documentation

Full API reference: https://uscraper.com/developers

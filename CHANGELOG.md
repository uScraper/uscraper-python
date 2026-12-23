# Changelog

## 0.2.2

### Corrected

- `Job.is_terminal` and `wait_for_job()` now recognize the production terminal
  state `timed_out`; wall-clock-timeout jobs resolve honestly instead of
  polling until the SDK-side wait timeout.
- AI-extraction convenience polling and examples also treat `timed_out` as
  terminal.
- README, docstrings and agent-integration examples now use the production
  flat preset wire shape, `extract={"presets": ["uscraper.preset.markdown"]}`.
  They no longer show the meaningless `extract={"markdown": True}` shape.
- Added mock-transport contract tests proving scrape and crawl serialize
  presets flat under `extract` and never emit nested `extract.extraction`.
- Package metadata now uses the official brand identity — author/maintainer
  `uScraper <support@uscraper.com>`, homepage `https://uscraper.com`, and
  accurate discovery keywords. README onboarding links install, API-key
  creation in the developer portal, first extraction, and documentation.
- The exported module `__version__` is synchronized with the package version
  (`0.2.2`).

### Compatibility

This is a corrective, backward-compatible release for every integration that
was functioning against the real API. The nested `extract["extraction"]` shape
was never a server wire field: it was silently meaningless before and is now
explicitly rejected by the server with 422, so no working integration could
have depended on it. Adding `timed_out` to terminal-state detection is
additive and does not remove or alter any prior state.

## 0.2.1

- Corrected PyPI project metadata.

## 0.2.0

Initial public release.

- Authenticated extraction, crawling, research and dataset operations
- Dataset listing with cursor pagination
- Structured error taxonomy with rate-limit handling
- Zero runtime dependencies

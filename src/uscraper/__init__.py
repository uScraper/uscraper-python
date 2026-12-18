"""uScraper Python SDK — official client for the uScraper Developer API v1.

Zero required dependencies: the transport uses only the standard library.
Optional extras may add convenience, never requirements.

Example:
    >>> from uscraper import Uscraper
    >>> client = Uscraper("uc_...")
    >>> result = client.scrape("https://example.com/")
    >>> for record in result.records:
    ...     print(record["data"])
"""

from uscraper.client import Uscraper
from uscraper.errors import (
    UscraperError,
    AuthenticationError,
    InsufficientCreditsError,
    InsufficientScopeError,
    NotFoundError,
    RateLimitError,
    UnsupportedCapabilityError,
    ValidationError,
    ExportExpiredError,
    ApiError,
)
from uscraper.types import Job, Dataset, Record, Export, Usage, Account, ScrapeResult, CaptureArtifact, CaptureResult

__version__ = "0.2.0"
__all__ = [
    "Uscraper",
    "UscraperError",
    "AuthenticationError",
    "InsufficientCreditsError",
    "InsufficientScopeError",
    "NotFoundError",
    "RateLimitError",
    "UnsupportedCapabilityError",
    "ValidationError",
    "ExportExpiredError",
    "ApiError",
    "Job",
    "Dataset",
    "Record",
    "Export",
    "Usage",
    "Account",
    "ScrapeResult",
    "CaptureArtifact",
    "CaptureResult",
    "__version__",
]

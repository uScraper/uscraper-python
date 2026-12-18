"""Typed errors bound to the API's stable machine `code` values.

Never branch on prose messages — they may change. The `code` field is the
contract. Each error carries the HTTP status, the machine code, the
problem detail, and for rate limits the retry-after hint.
"""

from __future__ import annotations

from typing import Optional


class UscraperError(Exception):
    """Base for every error this SDK raises deliberately."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        code: Optional[str] = None,
        detail: Optional[str] = None,
        errors: Optional[dict] = None,
        retry_after: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.detail = detail
        self.errors = errors or {}
        self.retry_after = retry_after


class ApiError(UscraperError):
    """Unclassified API failure — still carries status/code."""


class AuthenticationError(UscraperError):
    """Missing, invalid, revoked or expired API key."""


class InsufficientScopeError(UscraperError):
    """The key lacks the scope this endpoint requires."""


class InsufficientCreditsError(UscraperError):
    """Positive credit balance required — purchase or allocate credits."""


class ValidationError(UscraperError):
    """Request validation failed — `.errors` maps fields to messages."""


class UnsupportedCapabilityError(UscraperError):
    """A reserved extension seam was used before its capability shipped."""


class NotFoundError(UscraperError):
    """Resource absent in this workspace (or never existed)."""


class RateLimitError(UscraperError):
    """Rate limit exceeded — honor `.retry_after` seconds."""


class ExportExpiredError(UscraperError):
    """The export's retention window lapsed."""


class TimeoutError(UscraperError):
    """Client-side timeout waiting for the API or a job."""


_BY_CODE = {
    "unauthorized": AuthenticationError,
    "insufficient_scope": InsufficientScopeError,
    "insufficient_credits": InsufficientCreditsError,
    "validation_failed": ValidationError,
    "unsupported_capability": UnsupportedCapabilityError,
    "not_found": NotFoundError,
    "rate_limited": RateLimitError,
    "export_expired": ExportExpiredError,
}

_BY_STATUS = {
    401: AuthenticationError,
    402: InsufficientCreditsError,
    403: InsufficientScopeError,
    404: NotFoundError,
    410: ExportExpiredError,
    422: ValidationError,
    429: RateLimitError,
}


def raise_for_problem(status: int, payload: dict, retry_after: Optional[int] = None) -> None:
    """Map an RFC 9457 problem+json body onto the typed error hierarchy."""
    code = payload.get("code")
    title = payload.get("title") or f"API error {status}"
    cls = _BY_CODE.get(code) or _BY_STATUS.get(status) or ApiError
    raise cls(
        title,
        status=status,
        code=code,
        detail=payload.get("detail"),
        errors=payload.get("errors"),
        retry_after=retry_after,
    )

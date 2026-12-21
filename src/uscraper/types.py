"""Type shapes mirroring openapi.yaml. Dataclasses with tolerant parsing —
the API is frozen-additive, so unknown fields are ignored rather than fatal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


# `timed_out` is a real production terminal state: the job hit its wall-clock
# budget and will never resume. Keep this tuple aligned with the API contract.
TERMINAL_JOB_STATUSES = ("completed", "partial", "failed", "cancelled", "timed_out")


@dataclass
class JobError:
    category: str
    message: str


@dataclass
class Job:
    id: str
    type: str
    status: str
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    pages_succeeded: int = 0
    pages_failed: int = 0
    credits_charged: int = 0
    error: Optional[JobError] = None
    dataset_id: Optional[str] = None

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_JOB_STATUSES

    @classmethod
    def from_dict(cls, d: dict) -> "Job":
        err = d.get("error")
        return cls(
            id=d["id"],
            type=d["type"],
            status=d["status"],
            created_at=d.get("created_at"),
            started_at=d.get("started_at"),
            finished_at=d.get("finished_at"),
            pages_succeeded=d.get("pages_succeeded", 0),
            pages_failed=d.get("pages_failed", 0),
            credits_charged=d.get("credits_charged", 0),
            error=JobError(**err) if err else None,
            dataset_id=d.get("dataset_id"),
        )


@dataclass
class Record:
    url: str
    data: dict = field(default_factory=dict)
    extracted_at: Optional[str] = None


@dataclass
class ScrapeResult:
    job: Job
    records: list


@dataclass
class Dataset:
    id: str
    job_id: Optional[str]
    record_count: int
    created_at: Optional[str] = None
    name: Optional[str] = None


class CaptureArtifact:
    """One capture artifact — screenshot, pdf, or rendered document."""

    def __init__(self, id: str, kind: str, format: str, bytes: int,
                 download_url: Optional[str] = None, expires_at: Optional[str] = None, **_kw):
        self.id = id
        self.kind = kind
        self.format = format
        self.bytes = bytes
        self.download_url = download_url
        self.expires_at = expires_at

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"CaptureArtifact(id={self.id!r}, kind={self.kind!r}, format={self.format!r}, bytes={self.bytes})"


class CaptureResult:
    """Outcome of one browser capture — page metadata plus artifact handles."""

    def __init__(self, final_url, status, title, elapsed_ms, credits_charged, artifacts):
        self.final_url = final_url
        self.status = status
        self.title = title
        self.elapsed_ms = elapsed_ms
        self.credits_charged = credits_charged
        self.artifacts = artifacts


@dataclass
class Export:
    id: str
    dataset_id: Optional[str]
    format: str
    status: str
    byte_size: Optional[int] = None
    expires_at: Optional[str] = None
    created_at: Optional[str] = None


@dataclass
class Usage:
    credits_balance: int
    period: dict = field(default_factory=dict)


@dataclass
class Account:
    workspace: dict
    plan: dict
    limits: dict
    capabilities: dict

    def supports(self, capability: str) -> bool:
        """Feature-detect a capability seam — never version-sniff."""
        return bool(self.capabilities.get(capability, False))

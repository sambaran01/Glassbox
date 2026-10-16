"""Service job types and persistence protocol."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol


class JobStatus(StrEnum):
    """Persisted job lifecycle states."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"


@dataclass(frozen=True)
class Job:
    """A queue record with JSON-safe inputs and bounded progress/result metadata."""

    id: str
    kind: str
    payload: dict[str, object]
    status: JobStatus
    created_at: datetime
    updated_at: datetime
    attempts: int
    worker_id: str | None
    heartbeat_at: datetime | None
    progress: dict[str, object] | None
    result: dict[str, object] | None
    failure_reason: str | None
    error_message: str | None
    cancel_requested: bool
    idempotency_key: str | None = None
    lease_seconds: int | None = None
    lease_expires_at: datetime | None = None
    max_attempts: int = 1
    retry_safe: bool = False
    schema_version: int = 1


class JobQueue(Protocol):
    """Durable job lifecycle required by local, API, and later remote workers."""

    def submit(
        self,
        kind: str,
        payload: dict[str, object],
        *,
        idempotency_key: str | None = None,
        max_attempts: int = 1,
        retry_safe: bool = False,
        schema_version: int = 1,
    ) -> Job: ...

    def claim(
        self, worker_id: str, *, lease_seconds: int | None = None
    ) -> Job | None: ...

    def heartbeat(
        self, job_id: str, worker_id: str, progress: dict[str, object] | None = None
    ) -> Job: ...

    def complete(
        self, job_id: str, worker_id: str, result: dict[str, object]
    ) -> Job: ...

    def fail(
        self,
        job_id: str,
        worker_id: str,
        reason: str,
        message: str,
        *,
        timed_out: bool = False,
        retryable: bool = False,
    ) -> Job: ...

    def cancel(self, job_id: str) -> Job: ...

    def acknowledge_cancellation(self, job_id: str, worker_id: str) -> Job: ...

    def recover_expired(self, *, now: datetime | None = None) -> list[Job]: ...

    def get(self, job_id: str) -> Job | None: ...

    def list(self, *, limit: int = 100) -> list[Job]: ...

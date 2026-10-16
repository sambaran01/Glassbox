"""SQLite implementation of the service job queue."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import Engine, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from glassbox.orchestration.jobs import Job, JobStatus
from glassbox.orchestration.metadata.models import JobRecord

_MAX_JSON_BYTES = 64 * 1024


def _json_object(value: dict[str, object], field: str) -> str:
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must contain finite JSON values only") from exc
    if len(encoded.encode("utf-8")) > _MAX_JSON_BYTES:
        raise ValueError(f"{field} must not exceed {_MAX_JSON_BYTES} UTF-8 bytes")
    return encoded


def _job(record: JobRecord) -> Job:
    return Job(
        id=record.id,
        kind=record.kind,
        payload=cast(dict[str, object], json.loads(record.payload_json)),
        status=JobStatus(record.status),
        created_at=record.created_at,
        updated_at=record.updated_at,
        attempts=record.attempts,
        worker_id=record.worker_id,
        heartbeat_at=record.heartbeat_at,
        progress=(
            cast(dict[str, object], json.loads(record.progress_json))
            if record.progress_json is not None
            else None
        ),
        result=(
            cast(dict[str, object], json.loads(record.result_json))
            if record.result_json is not None
            else None
        ),
        failure_reason=record.failure_reason,
        error_message=record.error_message,
        cancel_requested=record.cancel_requested,
        idempotency_key=record.idempotency_key,
        lease_seconds=record.lease_seconds,
        lease_expires_at=record.lease_expires_at,
        max_attempts=record.max_attempts,
        retry_safe=record.retry_safe,
        schema_version=record.schema_version,
    )


class SQLiteJobQueue:
    """Atomic SQLite queue sharing the migrated metadata database engine."""

    def __init__(self, engine: Engine) -> None:
        if engine.dialect.name != "sqlite":
            raise ValueError("SQLiteJobQueue requires a SQLite metadata engine")
        self._engine = engine

    def submit(
        self,
        kind: str,
        payload: dict[str, object],
        *,
        idempotency_key: str | None = None,
        max_attempts: int = 1,
        retry_safe: bool = False,
        schema_version: int = 1,
    ) -> Job:
        if not kind.strip():
            raise ValueError("job kind must not be empty")
        self._validate_submission(idempotency_key, max_attempts, schema_version)
        payload_json = _json_object(payload, "payload")
        now = datetime.now(UTC)
        record = JobRecord(
            id=uuid.uuid4().hex,
            kind=kind,
            payload_json=payload_json,
            status=JobStatus.QUEUED.value,
            created_at=now,
            updated_at=now,
            attempts=0,
            cancel_requested=False,
            idempotency_key=idempotency_key,
            max_attempts=max_attempts,
            retry_safe=retry_safe,
            schema_version=schema_version,
        )
        try:
            with Session(self._engine) as session, session.begin():
                if idempotency_key is not None:
                    existing = session.scalar(
                        select(JobRecord).where(
                            JobRecord.kind == kind,
                            JobRecord.idempotency_key == idempotency_key,
                        )
                    )
                    if existing is not None:
                        return self._idempotent_result(existing, payload_json)
                session.add(record)
                session.flush()
                return _job(record)
        except IntegrityError:
            if idempotency_key is None:
                raise
            with Session(self._engine) as session:
                existing = session.scalar(
                    select(JobRecord).where(
                        JobRecord.kind == kind,
                        JobRecord.idempotency_key == idempotency_key,
                    )
                )
                if existing is None:
                    raise
                return self._idempotent_result(existing, payload_json)

    def claim(self, worker_id: str, *, lease_seconds: int | None = None) -> Job | None:
        if not worker_id.strip():
            raise ValueError("worker_id must not be empty")
        if lease_seconds is not None and not 5 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 5 and 3600")
        with self._engine.connect() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            try:
                job_id = connection.execute(
                    select(JobRecord.id)
                    .where(JobRecord.status == JobStatus.QUEUED.value)
                    .order_by(JobRecord.created_at, JobRecord.id)
                    .limit(1)
                ).scalar_one_or_none()
                if job_id is None:
                    connection.commit()
                    return None
                now = datetime.now(UTC)
                connection.execute(
                    update(JobRecord)
                    .where(
                        JobRecord.id == job_id,
                        JobRecord.status == JobStatus.QUEUED.value,
                    )
                    .values(
                        status=JobStatus.RUNNING.value,
                        worker_id=worker_id,
                        heartbeat_at=now,
                        updated_at=now,
                        attempts=JobRecord.attempts + 1,
                        lease_seconds=lease_seconds,
                        lease_expires_at=(
                            now + timedelta(seconds=lease_seconds)
                            if lease_seconds is not None
                            else None
                        ),
                    )
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        job = self.get(job_id)
        if job is None:
            raise RuntimeError("claimed job disappeared")
        return job

    def heartbeat(
        self, job_id: str, worker_id: str, progress: dict[str, object] | None = None
    ) -> Job:
        progress_json = (
            _json_object(progress, "progress") if progress is not None else None
        )
        now = datetime.now(UTC)
        with Session(self._engine) as session, session.begin():
            record = session.get(JobRecord, job_id)
            self._require_owner(record, worker_id, now=now)
            assert record is not None
            if record.cancel_requested:
                raise RuntimeError("job cancellation has been requested")
            record.heartbeat_at = now
            record.updated_at = now
            if record.lease_seconds is not None:
                record.lease_expires_at = now + timedelta(seconds=record.lease_seconds)
            if progress_json is not None:
                record.progress_json = progress_json
            session.flush()
            return _job(record)

    def complete(self, job_id: str, worker_id: str, result: dict[str, object]) -> Job:
        result_json = _json_object(result, "result")
        now = datetime.now(UTC)
        with Session(self._engine) as session, session.begin():
            record = session.get(JobRecord, job_id)
            if record is None:
                raise KeyError("job not found")
            if record.status == JobStatus.SUCCEEDED.value:
                if record.result_json == result_json:
                    return _job(record)
                raise RuntimeError("terminal job result is immutable")
            self._require_owner(record, worker_id, now=now)
            assert record is not None
            if record.cancel_requested:
                record.status = JobStatus.CANCELLED.value
            else:
                record.status = JobStatus.SUCCEEDED.value
                record.result_json = result_json
            record.updated_at = now
            record.lease_expires_at = None
            record.lease_seconds = None
            session.flush()
            return _job(record)

    def fail(
        self,
        job_id: str,
        worker_id: str,
        reason: str,
        message: str,
        *,
        timed_out: bool = False,
        retryable: bool = False,
    ) -> Job:
        if not reason.strip() or not message.strip():
            raise ValueError("failure reason and message must not be empty")
        now = datetime.now(UTC)
        with Session(self._engine) as session, session.begin():
            record = session.get(JobRecord, job_id)
            self._require_owner(record, worker_id, now=now)
            assert record is not None
            should_retry = (
                retryable
                and not record.cancel_requested
                and record.retry_safe
                and record.attempts < record.max_attempts
            )
            record.status = (
                JobStatus.CANCELLED.value
                if record.cancel_requested
                else (
                    JobStatus.QUEUED.value
                    if should_retry
                    else (
                        JobStatus.TIMED_OUT.value
                        if timed_out
                        else JobStatus.FAILED.value
                    )
                )
            )
            record.failure_reason = "CANCELLED" if record.cancel_requested else reason
            record.error_message = message
            record.updated_at = now
            record.worker_id = None
            record.lease_expires_at = None
            record.lease_seconds = None
            session.flush()
            return _job(record)

    def cancel(self, job_id: str) -> Job:
        now = datetime.now(UTC)
        with Session(self._engine) as session, session.begin():
            record = session.get(JobRecord, job_id)
            if record is None:
                raise KeyError("job not found")
            if record.status == JobStatus.QUEUED.value:
                record.status = JobStatus.CANCELLED.value
            elif record.status == JobStatus.RUNNING.value:
                record.cancel_requested = True
            else:
                return _job(record)
            record.updated_at = now
            session.flush()
            return _job(record)

    def acknowledge_cancellation(self, job_id: str, worker_id: str) -> Job:
        now = datetime.now(UTC)
        with Session(self._engine) as session, session.begin():
            record = session.get(JobRecord, job_id)
            self._require_owner(record, worker_id, now=now)
            assert record is not None
            if not record.cancel_requested:
                raise RuntimeError("job cancellation was not requested")
            record.status = JobStatus.CANCELLED.value
            record.updated_at = now
            record.worker_id = None
            record.lease_seconds = None
            record.lease_expires_at = None
            session.flush()
            return _job(record)

    def recover_expired(self, *, now: datetime | None = None) -> list[Job]:
        recovered_at = now or datetime.now(UTC)
        with self._engine.connect() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            try:
                candidates = connection.execute(
                    select(
                        JobRecord.id,
                        JobRecord.retry_safe,
                        JobRecord.attempts,
                        JobRecord.max_attempts,
                        JobRecord.cancel_requested,
                    )
                    .where(
                        JobRecord.status == JobStatus.RUNNING.value,
                        JobRecord.lease_expires_at.is_not(None),
                        JobRecord.lease_expires_at <= recovered_at,
                    )
                    .order_by(JobRecord.created_at, JobRecord.id)
                ).all()
                recovered_ids: list[str] = []
                for (
                    job_id,
                    retry_safe,
                    attempts,
                    max_attempts,
                    cancel_requested,
                ) in candidates:
                    retry = (
                        not cancel_requested and retry_safe and attempts < max_attempts
                    )
                    status = (
                        JobStatus.CANCELLED.value
                        if cancel_requested
                        else (
                            JobStatus.QUEUED.value if retry else JobStatus.FAILED.value
                        )
                    )
                    connection.execute(
                        update(JobRecord)
                        .where(
                            JobRecord.id == job_id,
                            JobRecord.status == JobStatus.RUNNING.value,
                            JobRecord.lease_expires_at <= recovered_at,
                        )
                        .values(
                            status=status,
                            failure_reason=(
                                "CANCELLED" if cancel_requested else "LEASE_EXPIRED"
                            ),
                            error_message=(
                                "cancellation completed after worker lease expired"
                                if cancel_requested
                                else (
                                    "worker lease expired; safe retry queued"
                                    if retry
                                    else "worker lease expired; automatic retry "
                                    "is not authorized"
                                )
                            ),
                            worker_id=None,
                            lease_seconds=None,
                            lease_expires_at=None,
                            updated_at=recovered_at,
                        )
                    )
                    recovered_ids.append(job_id)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return [
            job for job_id in recovered_ids if (job := self.get(job_id)) is not None
        ]

    def get(self, job_id: str) -> Job | None:
        with Session(self._engine) as session:
            record = session.get(JobRecord, job_id)
            return _job(record) if record is not None else None

    def list(self, *, limit: int = 100) -> list[Job]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with Session(self._engine) as session:
            rows = session.scalars(
                select(JobRecord)
                .order_by(JobRecord.created_at.desc(), JobRecord.id)
                .limit(limit)
            )
            return [_job(row) for row in rows]

    @staticmethod
    def _require_owner(
        record: JobRecord | None, worker_id: str, *, now: datetime
    ) -> None:
        if record is None:
            raise KeyError("job not found")
        if record.status != JobStatus.RUNNING.value or record.worker_id != worker_id:
            raise RuntimeError("job is not running under this worker")
        expiry = record.lease_expires_at
        if expiry is not None:
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=UTC)
            if expiry <= now:
                raise RuntimeError("job lease has expired")

    @staticmethod
    def _validate_submission(
        idempotency_key: str | None, max_attempts: int, schema_version: int
    ) -> None:
        if idempotency_key is not None and not 1 <= len(idempotency_key) <= 160:
            raise ValueError("idempotency_key must be between 1 and 160 characters")
        if not 1 <= max_attempts <= 5:
            raise ValueError("max_attempts must be between 1 and 5")
        if schema_version != 1:
            raise ValueError("unsupported job payload schema version")

    @staticmethod
    def _idempotent_result(record: JobRecord, payload_json: str) -> Job:
        if record.payload_json != payload_json:
            raise ValueError("idempotency key already exists with a different payload")
        return _job(record)

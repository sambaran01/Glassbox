"""SQLite implementation of the service job queue."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import cast

from sqlalchemy import Engine, select, update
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
    )


class SQLiteJobQueue:
    """Atomic SQLite queue sharing the migrated metadata database engine."""

    def __init__(self, engine: Engine) -> None:
        if engine.dialect.name != "sqlite":
            raise ValueError("SQLiteJobQueue requires a SQLite metadata engine")
        self._engine = engine

    def submit(self, kind: str, payload: dict[str, object]) -> Job:
        if not kind.strip():
            raise ValueError("job kind must not be empty")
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
        )
        with Session(self._engine) as session, session.begin():
            session.add(record)
            session.flush()
            return _job(record)

    def claim(self, worker_id: str) -> Job | None:
        if not worker_id.strip():
            raise ValueError("worker_id must not be empty")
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
            self._require_owner(record, worker_id)
            assert record is not None
            if record.cancel_requested:
                raise RuntimeError("job cancellation has been requested")
            record.heartbeat_at = now
            record.updated_at = now
            if progress_json is not None:
                record.progress_json = progress_json
            session.flush()
            return _job(record)

    def complete(self, job_id: str, worker_id: str, result: dict[str, object]) -> Job:
        result_json = _json_object(result, "result")
        now = datetime.now(UTC)
        with Session(self._engine) as session, session.begin():
            record = session.get(JobRecord, job_id)
            self._require_owner(record, worker_id)
            assert record is not None
            if record.cancel_requested:
                record.status = JobStatus.CANCELLED.value
            else:
                record.status = JobStatus.SUCCEEDED.value
                record.result_json = result_json
            record.updated_at = now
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
    ) -> Job:
        if not reason.strip() or not message.strip():
            raise ValueError("failure reason and message must not be empty")
        now = datetime.now(UTC)
        with Session(self._engine) as session, session.begin():
            record = session.get(JobRecord, job_id)
            self._require_owner(record, worker_id)
            assert record is not None
            record.status = (
                JobStatus.TIMED_OUT.value if timed_out else JobStatus.FAILED.value
            )
            record.failure_reason = reason
            record.error_message = message
            record.updated_at = now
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
            record.updated_at = now
            session.flush()
            return _job(record)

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
    def _require_owner(record: JobRecord | None, worker_id: str) -> None:
        if record is None:
            raise KeyError("job not found")
        if record.status != JobStatus.RUNNING.value or record.worker_id != worker_id:
            raise RuntimeError("job is not running under this worker")

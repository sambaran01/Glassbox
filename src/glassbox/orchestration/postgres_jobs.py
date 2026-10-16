"""PostgreSQL queue using JSONB, row locks, and bounded worker leases."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import cast

from alembic import command
from alembic.config import Config
from sqlalchemy import DateTime, Integer, String, Text, create_engine, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from glassbox.orchestration.jobs import Job, JobQueue, JobStatus
from glassbox.orchestration.sqlite_jobs import _json_object


class _PostgreSQLBase(DeclarativeBase):
    pass


class PostgreSQLJobRecord(_PostgreSQLBase):
    """PostgreSQL-native queue schema, created by Alembic revision 0007."""

    __tablename__ = "service_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    worker_id: Mapped[str | None] = mapped_column(String(128))
    lease_seconds: Mapped[int | None] = mapped_column(Integer)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    progress: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    result: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    failure_reason: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(default=False, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(160))
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    retry_safe: Mapped[bool] = mapped_column(default=False, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


def normalize_postgresql_url(value: str) -> str:
    """Normalize a PostgreSQL URL to the optional psycopg 3 SQLAlchemy driver."""
    try:
        url = make_url(value)
    except Exception as exc:
        raise ValueError("invalid GLASSBOX_DATABASE_URL") from exc
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise ValueError("GLASSBOX_DATABASE_URL must use PostgreSQL with psycopg 3")
    if not url.host or not url.database:
        raise ValueError("GLASSBOX_DATABASE_URL must include a host and database")
    return url.render_as_string(hide_password=False)


def migrate_postgresql(engine: Engine) -> None:
    """Apply packaged Alembic revisions; PostgreSQL migrations take an advisory lock."""
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL migrations require a PostgreSQL engine")
    from pathlib import Path

    migration_dir = Path(__file__).parent / "metadata" / "migrations"
    config = Config(str(migration_dir / "alembic.ini"))
    config.set_main_option("script_location", str(migration_dir))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


def _object_json(
    value: dict[str, object] | None, field: str
) -> dict[str, object] | None:
    if value is None:
        return None
    encoded = _json_object(value, field)
    return cast(dict[str, object], json.loads(encoded))


def _database_now(session: Session) -> datetime:
    """Use the PostgreSQL clock so host skew cannot extend or steal leases."""
    value = session.scalar(select(func.clock_timestamp()))
    if not isinstance(value, datetime):
        raise RuntimeError("PostgreSQL did not return a server timestamp")
    return value


def _as_job(record: PostgreSQLJobRecord) -> Job:
    return Job(
        id=record.id,
        kind=record.kind,
        payload=record.payload,
        status=JobStatus(record.status),
        created_at=record.created_at,
        updated_at=record.updated_at,
        attempts=record.attempts,
        worker_id=record.worker_id,
        heartbeat_at=record.heartbeat_at,
        progress=record.progress,
        result=record.result,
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


class PostgreSQLJobQueue(JobQueue):
    """Durable multi-worker queue with SKIP LOCKED claims and lease checks."""

    def __init__(self, engine: Engine) -> None:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQLJobQueue requires a PostgreSQL engine")
        self._engine = engine
        self._sessions = sessionmaker(engine, expire_on_commit=False)

    @classmethod
    def connect(cls, database_url: str, *, migrate: bool = True) -> PostgreSQLJobQueue:
        normalized = normalize_postgresql_url(database_url)
        try:
            engine = create_engine(
                normalized,
                pool_pre_ping=True,
                pool_size=5,
                connect_args={"connect_timeout": 5},
            )
        except Exception as exc:
            raise RuntimeError(
                "could not create PostgreSQL queue engine; install the 'service' extra"
            ) from exc
        try:
            if migrate:
                migrate_postgresql(engine)
            return cls(engine)
        except Exception as exc:
            engine.dispose()
            message = str(exc)
            if "psycopg" in message.lower() and "no module" in message.lower():
                raise RuntimeError(
                    "PostgreSQL queue requires psycopg 3; "
                    "install Glassbox's service extra"
                ) from exc
            raise RuntimeError(
                "PostgreSQL queue initialization failed; check connectivity, "
                "credentials, and migration compatibility"
            ) from exc

    def close(self) -> None:
        self._engine.dispose()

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
        self._validate_submission(kind, idempotency_key, max_attempts, schema_version)
        payload_object = cast(dict[str, object], _object_json(payload, "payload"))
        try:
            with self._sessions.begin() as session:
                now = _database_now(session)
                if idempotency_key is not None:
                    existing = session.scalar(
                        select(PostgreSQLJobRecord).where(
                            PostgreSQLJobRecord.kind == kind,
                            PostgreSQLJobRecord.idempotency_key == idempotency_key,
                        )
                    )
                    if existing is not None:
                        return self._idempotent_result(existing, payload_object)
                record = PostgreSQLJobRecord(
                    id=uuid.uuid4().hex,
                    kind=kind,
                    payload=payload_object,
                    status=JobStatus.QUEUED.value,
                    created_at=now,
                    updated_at=now,
                    attempts=0,
                    idempotency_key=idempotency_key,
                    max_attempts=max_attempts,
                    retry_safe=retry_safe,
                    schema_version=schema_version,
                    cancel_requested=False,
                )
                session.add(record)
                session.flush()
                return _as_job(record)
        except IntegrityError:
            if idempotency_key is None:
                raise
            with self._sessions() as session:
                existing = session.scalar(
                    select(PostgreSQLJobRecord).where(
                        PostgreSQLJobRecord.kind == kind,
                        PostgreSQLJobRecord.idempotency_key == idempotency_key,
                    )
                )
                if existing is None:
                    raise
                return self._idempotent_result(existing, payload_object)

    def claim(self, worker_id: str, *, lease_seconds: int | None = None) -> Job | None:
        if not worker_id.strip() or len(worker_id) > 128:
            raise ValueError("worker_id must contain 1 to 128 characters")
        if lease_seconds is None or not 5 <= lease_seconds <= 3600:
            raise ValueError("PostgreSQL claims require a 5 to 3600 second lease")
        with self._sessions.begin() as session:
            now = _database_now(session)
            record = session.scalar(
                select(PostgreSQLJobRecord)
                .where(PostgreSQLJobRecord.status == JobStatus.QUEUED.value)
                .order_by(PostgreSQLJobRecord.created_at, PostgreSQLJobRecord.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if record is None:
                return None
            record.status = JobStatus.RUNNING.value
            record.worker_id = worker_id
            record.attempts += 1
            record.lease_seconds = lease_seconds
            record.lease_expires_at = now + timedelta(seconds=lease_seconds)
            record.heartbeat_at = now
            record.updated_at = now
            session.flush()
            return _as_job(record)

    def heartbeat(
        self, job_id: str, worker_id: str, progress: dict[str, object] | None = None
    ) -> Job:
        progress_object = _object_json(progress, "progress")
        with self._sessions.begin() as session:
            now = _database_now(session)
            record = self._owned(session, job_id, worker_id, now)
            if record.cancel_requested:
                raise RuntimeError("job cancellation has been requested")
            record.heartbeat_at = now
            record.updated_at = now
            record.lease_expires_at = now + timedelta(seconds=record.lease_seconds or 0)
            if progress_object is not None:
                record.progress = progress_object
            session.flush()
            return _as_job(record)

    def complete(self, job_id: str, worker_id: str, result: dict[str, object]) -> Job:
        result_object = cast(dict[str, object], _object_json(result, "result"))
        with self._sessions.begin() as session:
            now = _database_now(session)
            record = session.get(PostgreSQLJobRecord, job_id, with_for_update=True)
            if record is None:
                raise KeyError("job not found")
            if record.status == JobStatus.SUCCEEDED.value:
                if record.result == result_object:
                    return _as_job(record)
                raise RuntimeError("terminal job result is immutable")
            self._check_owner(record, worker_id, now)
            if record.cancel_requested:
                record.status = JobStatus.CANCELLED.value
            else:
                record.status = JobStatus.SUCCEEDED.value
                record.result = result_object
            record.updated_at = now
            record.worker_id = None
            record.lease_seconds = None
            record.lease_expires_at = None
            session.flush()
            return _as_job(record)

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
        with self._sessions.begin() as session:
            now = _database_now(session)
            record = self._owned(session, job_id, worker_id, now)
            retry = (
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
                    if retry
                    else (
                        JobStatus.TIMED_OUT.value
                        if timed_out
                        else JobStatus.FAILED.value
                    )
                )
            )
            record.failure_reason = "CANCELLED" if record.cancel_requested else reason
            record.error_message = message[:4000]
            record.updated_at = now
            record.worker_id = None
            record.lease_seconds = None
            record.lease_expires_at = None
            session.flush()
            return _as_job(record)

    def cancel(self, job_id: str) -> Job:
        with self._sessions.begin() as session:
            now = _database_now(session)
            record = session.get(PostgreSQLJobRecord, job_id, with_for_update=True)
            if record is None:
                raise KeyError("job not found")
            if record.status == JobStatus.QUEUED.value:
                record.status = JobStatus.CANCELLED.value
            elif record.status == JobStatus.RUNNING.value:
                record.cancel_requested = True
            else:
                return _as_job(record)
            record.updated_at = now
            session.flush()
            return _as_job(record)

    def acknowledge_cancellation(self, job_id: str, worker_id: str) -> Job:
        with self._sessions.begin() as session:
            now = _database_now(session)
            record = self._owned(session, job_id, worker_id, now)
            if not record.cancel_requested:
                raise RuntimeError("job cancellation was not requested")
            record.status = JobStatus.CANCELLED.value
            record.updated_at = now
            record.worker_id = None
            record.lease_seconds = None
            record.lease_expires_at = None
            session.flush()
            return _as_job(record)

    def recover_expired(self, *, now: datetime | None = None) -> list[Job]:
        with self._sessions.begin() as session:
            recovered_at = now or _database_now(session)
            records = list(
                session.scalars(
                    select(PostgreSQLJobRecord)
                    .where(
                        PostgreSQLJobRecord.status == JobStatus.RUNNING.value,
                        PostgreSQLJobRecord.lease_expires_at <= recovered_at,
                    )
                    .order_by(
                        PostgreSQLJobRecord.lease_expires_at, PostgreSQLJobRecord.id
                    )
                    .with_for_update(skip_locked=True)
                )
            )
            for record in records:
                retry = (
                    not record.cancel_requested
                    and record.retry_safe
                    and record.attempts < record.max_attempts
                )
                record.status = (
                    JobStatus.CANCELLED.value
                    if record.cancel_requested
                    else (JobStatus.QUEUED.value if retry else JobStatus.FAILED.value)
                )
                record.failure_reason = (
                    "CANCELLED" if record.cancel_requested else "LEASE_EXPIRED"
                )
                record.error_message = (
                    "cancellation completed after worker lease expired"
                    if record.cancel_requested
                    else (
                        "worker lease expired; safe retry queued"
                        if retry
                        else "worker lease expired; automatic retry is not authorized"
                    )
                )
                record.updated_at = recovered_at
                record.worker_id = None
                record.lease_seconds = None
                record.lease_expires_at = None
            session.flush()
            return [_as_job(record) for record in records]

    def get(self, job_id: str) -> Job | None:
        with self._sessions() as session:
            record = session.get(PostgreSQLJobRecord, job_id)
            return _as_job(record) if record is not None else None

    def list(self, *, limit: int = 100) -> list[Job]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._sessions() as session:
            records = session.scalars(
                select(PostgreSQLJobRecord)
                .order_by(PostgreSQLJobRecord.created_at.desc(), PostgreSQLJobRecord.id)
                .limit(limit)
            )
            return [_as_job(record) for record in records]

    @staticmethod
    def _validate_submission(
        kind: str,
        idempotency_key: str | None,
        max_attempts: int,
        schema_version: int,
    ) -> None:
        if not kind.strip() or len(kind) > 80:
            raise ValueError("job kind must contain 1 to 80 characters")
        if idempotency_key is not None and not 1 <= len(idempotency_key) <= 160:
            raise ValueError("idempotency_key must be between 1 and 160 characters")
        if not 1 <= max_attempts <= 5:
            raise ValueError("max_attempts must be between 1 and 5")
        if schema_version != 1:
            raise ValueError("unsupported job payload schema version")

    @staticmethod
    def _idempotent_result(
        record: PostgreSQLJobRecord, payload: dict[str, object]
    ) -> Job:
        if record.payload != payload:
            raise ValueError("idempotency key already exists with a different payload")
        return _as_job(record)

    @staticmethod
    def _check_owner(
        record: PostgreSQLJobRecord, worker_id: str, now: datetime
    ) -> None:
        expiry = record.lease_expires_at
        if (
            record.status != JobStatus.RUNNING.value
            or record.worker_id != worker_id
            or expiry is None
            or expiry <= now
        ):
            raise RuntimeError("job ownership was lost or its lease expired")

    def _owned(
        self, session: Session, job_id: str, worker_id: str, now: datetime
    ) -> PostgreSQLJobRecord:
        record = session.get(PostgreSQLJobRecord, job_id, with_for_update=True)
        if record is None:
            raise KeyError("job not found")
        self._check_owner(record, worker_id, now)
        return record

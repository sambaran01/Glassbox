"""Shared SQLAlchemy metadata implementation and SQLite adapter."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, Engine, create_engine, event, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from glassbox.ledger.models import Actor, LedgerEntry
from glassbox.ledger.store import LedgerStore
from glassbox.orchestration.metadata.models import (
    ArtifactTrustEvent,
    Dataset,
    DatasetVersion,
    Experiment,
    ExperimentRun,
    IngestSource,
    LedgerRecord,
    Project,
    ProjectPlanHead,
    Run,
)
from glassbox.orchestration.metadata.protocol import MetadataStore


def _as_entry(row: LedgerRecord) -> LedgerEntry:
    timestamp = row.timestamp
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    return LedgerEntry(
        run_id=row.run_id,
        seq=row.seq,
        stage=row.stage,
        subject=row.subject,
        decision=row.decision,
        reasons=json.loads(row.reasons_json),
        evidence=json.loads(row.evidence_json),
        confidence=row.confidence,
        alternatives=json.loads(row.alternatives_json),
        overridable=row.overridable,
        overrides=row.overrides_seq,
        actor=cast(Actor, row.actor),
        reason_for_override=row.reason_for_override,
        timestamp=timestamp,
    )


class _SQLAlchemyLedgerStore:
    def __init__(self, engine: Engine, run_id: str) -> None:
        self._engine = engine
        self._run_id = run_id

    def append(self, entry: LedgerEntry) -> LedgerEntry:
        return self.append_many([entry])[0]

    def append_many(self, entries: list[LedgerEntry]) -> list[LedgerEntry]:
        if not entries:
            return []
        if any(entry.run_id != self._run_id for entry in entries):
            raise ValueError("ledger entry belongs to another run")
        with self._engine.connect() as connection:
            if connection.dialect.name == "sqlite":
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            else:
                connection.begin()
            try:
                if connection.dialect.name == "postgresql":
                    locked_run = connection.execute(
                        select(Run.id).where(Run.id == self._run_id).with_for_update()
                    ).scalar_one_or_none()
                    if locked_run is None:
                        raise KeyError("run not found")
                latest = connection.execute(
                    select(func.max(LedgerRecord.seq)).where(
                        LedgerRecord.run_id == self._run_id
                    )
                ).scalar_one()
                first_seq = (latest or 0) + 1
                assigned = [
                    entry.model_copy(update={"seq": first_seq + index})
                    for index, entry in enumerate(entries)
                ]
                values = [
                    {
                        "run_id": entry.run_id,
                        "seq": entry.seq,
                        "stage": entry.stage,
                        "subject": entry.subject,
                        "decision": entry.decision,
                        "reasons_json": json.dumps(entry.reasons, ensure_ascii=False),
                        "evidence_json": json.dumps(entry.evidence, ensure_ascii=False),
                        "confidence": entry.confidence,
                        "alternatives_json": json.dumps(
                            entry.alternatives, ensure_ascii=False
                        ),
                        "overridable": entry.overridable,
                        "overrides_seq": entry.overrides,
                        "actor": entry.actor,
                        "reason_for_override": entry.reason_for_override,
                        "timestamp": entry.timestamp,
                    }
                    for entry in assigned
                ]
                connection.execute(insert(LedgerRecord), values)
                connection.commit()
                return assigned
            except Exception:
                connection.rollback()
                raise

    def list_for_run(self, run_id: str) -> list[LedgerEntry]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(LedgerRecord)
                .where(LedgerRecord.run_id == run_id)
                .order_by(LedgerRecord.seq)
            ).all()
            return [_as_entry(row) for row in rows]

    def get(self, run_id: str, seq: int) -> LedgerEntry | None:
        with Session(self._engine) as session:
            row = session.scalar(
                select(LedgerRecord).where(
                    LedgerRecord.run_id == run_id, LedgerRecord.seq == seq
                )
            )
            return _as_entry(row) if row is not None else None


class SQLAlchemyMetadataStore(MetadataStore):
    """Shared metadata domain implementation for SQLite and PostgreSQL."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def __enter__(self) -> SQLAlchemyMetadataStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self.engine.dispose()

    def begin_write(self, connection: Any) -> None:
        """Begin a write transaction with backend-appropriate serialization."""
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            connection.begin()

    def lock_project(self, connection: Any, project_id: str) -> None:
        """Serialize project-scoped mutations on PostgreSQL."""
        if connection.dialect.name != "postgresql":
            return
        locked_project = connection.execute(
            select(Project.id).where(Project.id == project_id).with_for_update()
        ).scalar_one_or_none()
        if locked_project is None:
            raise KeyError("project not found")

    def register_dataset(
        self,
        *,
        name: str,
        dataset_hash: str,
        schema_hash: str,
        source_sha256: str,
        rows: int,
        columns: int,
        size_bytes: int,
        storage_uri: str,
        parent_version_id: str | None = None,
        derivation_json: str | None = None,
    ) -> tuple[str, str, bool]:
        try:
            with Session(self.engine) as session:
                with session.begin():
                    found = session.scalar(
                        select(DatasetVersion).where(
                            DatasetVersion.dataset_hash == dataset_hash
                        )
                    )
                    if found is not None:
                        return found.dataset_id, found.id, False
                    dataset_id, version_id = uuid.uuid4().hex, uuid.uuid4().hex
                    now = datetime.now(UTC)
                    session.add(Dataset(id=dataset_id, name=name, created_at=now))
                    session.add(
                        DatasetVersion(
                            id=version_id,
                            dataset_id=dataset_id,
                            dataset_hash=dataset_hash,
                            schema_hash=schema_hash,
                            source_sha256=source_sha256,
                            rows=rows,
                            columns=columns,
                            size_bytes=size_bytes,
                            storage_uri=storage_uri,
                            created_at=now,
                            parent_version_id=parent_version_id,
                            derivation_json=derivation_json,
                        )
                    )
                    session.flush()
                    return dataset_id, version_id, True
        except IntegrityError:
            # Two workers may register the same immutable content hash. The
            # unique version constraint selects one and the loser resolves it.
            with Session(self.engine) as session:
                found = session.scalar(
                    select(DatasetVersion).where(
                        DatasetVersion.dataset_hash == dataset_hash
                    )
                )
                if found is None:
                    raise
                return found.dataset_id, found.id, False

    @staticmethod
    def _version_dict(row: DatasetVersion) -> dict[str, object]:
        return {
            "id": row.id,
            "dataset_id": row.dataset_id,
            "dataset_hash": row.dataset_hash,
            "schema_hash": row.schema_hash,
            "source_sha256": row.source_sha256,
            "rows": row.rows,
            "columns": row.columns,
            "size_bytes": row.size_bytes,
            "storage_uri": row.storage_uri,
            "created_at": row.created_at,
            "parent_version_id": row.parent_version_id,
            "derivation_json": row.derivation_json,
        }

    def find_derived_version(
        self, parent_version_id: str, derivation_json: str
    ) -> dict[str, object] | None:
        with Session(self.engine) as session:
            row = session.scalar(
                select(DatasetVersion).where(
                    DatasetVersion.parent_version_id == parent_version_id,
                    DatasetVersion.derivation_json == derivation_json,
                )
            )
            return self._version_dict(row) if row is not None else None

    def get_dataset_version(self, dataset_hash: str) -> dict[str, object] | None:
        with Session(self.engine) as session:
            row = session.scalar(
                select(DatasetVersion).where(
                    DatasetVersion.dataset_hash == dataset_hash
                )
            )
            return self._version_dict(row) if row is not None else None

    def find_versions_by_prefix(self, prefix: str) -> list[dict[str, object]]:
        with Session(self.engine) as session:
            rows = session.scalars(
                select(DatasetVersion).where(
                    DatasetVersion.dataset_hash.startswith(prefix)
                )
            ).all()
            return [self._version_dict(row) for row in rows]

    def list_datasets(self) -> list[dict[str, object]]:
        with Session(self.engine) as session:
            rows = session.execute(
                select(Dataset, DatasetVersion)
                .join(DatasetVersion, Dataset.id == DatasetVersion.dataset_id)
                .order_by(Dataset.created_at)
            ).all()
            return [
                {**self._version_dict(version), "name": dataset.name}
                for dataset, version in rows
            ]

    def find_ingest_source(self, source_sha256: str, options_hash: str) -> str | None:
        with Session(self.engine) as session:
            row = session.get(IngestSource, (source_sha256, options_hash))
            return row.dataset_hash if row is not None else None

    def remember_ingest_source(
        self, source_sha256: str, options_hash: str, dataset_hash: str
    ) -> None:
        with Session(self.engine) as session:
            with session.begin():
                session.merge(
                    IngestSource(
                        source_sha256=source_sha256,
                        options_hash=options_hash,
                        dataset_hash=dataset_hash,
                        created_at=datetime.now(UTC),
                    )
                )

    def create_run(
        self, *, kind: str, dataset_version_id: str | None, code_version: str
    ) -> str:
        run_id = uuid.uuid4().hex
        with Session(self.engine) as session:
            with session.begin():
                session.add(
                    Run(
                        id=run_id,
                        kind=kind,
                        dataset_version_id=dataset_version_id,
                        status="running",
                        started_at=datetime.now(UTC),
                        finished_at=None,
                        code_version=code_version,
                    )
                )
        return run_id

    def finish_run(self, run_id: str, status: str) -> None:
        with Session(self.engine) as session:
            with session.begin():
                run = session.get(Run, run_id)
                if run is None:
                    raise KeyError("run not found")
                run.status = status
                run.finished_at = datetime.now(UTC)

    def get_run(self, run_id: str) -> dict[str, object] | None:
        with Session(self.engine) as session:
            run = session.get(Run, run_id)
            if run is None:
                return None
            return {
                "id": run.id,
                "kind": run.kind,
                "dataset_version_id": run.dataset_version_id,
                "status": run.status,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "code_version": run.code_version,
            }

    def run_ids_for_version(self, version_id: str) -> list[str]:
        with Session(self.engine) as session:
            return list(
                session.scalars(
                    select(Run.id)
                    .where(Run.dataset_version_id == version_id)
                    .order_by(Run.started_at)
                )
            )

    def ledger_store_for(self, run_id: str) -> LedgerStore:
        if self.get_run(run_id) is None:
            raise KeyError("run not found")
        return _SQLAlchemyLedgerStore(self.engine, run_id)

    def create_experiment(
        self,
        *,
        run_id: str,
        dataset_version_id: str,
        task: str,
        config_json: str,
        config_hash: str,
        seed: int,
        code_version: str,
    ) -> str:
        """Allocate the next annual experiment identifier atomically."""
        year = datetime.now(UTC).year
        prefix = f"EXP-{year}-"
        with self.engine.connect() as connection:
            self.begin_write(connection)
            try:
                if connection.dialect.name == "postgresql":
                    # Serialize annual IDs across API and CLI processes.
                    connection.exec_driver_sql(
                        "SELECT pg_advisory_xact_lock(1195463459)"
                    )
                identifiers = (
                    connection.execute(
                        select(Experiment.id).where(Experiment.id.startswith(prefix))
                    )
                    .scalars()
                    .all()
                )
                maximum = max(
                    (int(identifier.rsplit("-", 1)[1]) for identifier in identifiers),
                    default=0,
                )
                experiment_id = f"{prefix}{maximum + 1:05d}"
                connection.execute(
                    insert(Experiment).values(
                        id=experiment_id,
                        run_id=run_id,
                        dataset_version_id=dataset_version_id,
                        task=task,
                        config_json=config_json,
                        config_hash=config_hash,
                        status="created",
                        seed=seed,
                        code_version=code_version,
                        created_at=datetime.now(UTC),
                        finished_at=None,
                    )
                )
                connection.commit()
                return experiment_id
            except Exception:
                connection.rollback()
                raise

    def update_experiment(self, experiment_id: str, *, status: str) -> None:
        with Session(self.engine) as session:
            with session.begin():
                record = session.get(Experiment, experiment_id)
                if record is None:
                    raise KeyError("experiment not found")
                record.status = status
                if status in {
                    "succeeded",
                    "completed_with_warnings",
                    "failed",
                    "cancelled",
                }:
                    record.finished_at = datetime.now(UTC)

    def add_experiment_run(
        self,
        *,
        experiment_id: str,
        model: str,
        rung: int | None,
        params_json: str,
        metrics_json: str,
        train_seconds: float | None,
        peak_rss_mb: float | None,
        status: str,
        failure_reason: str | None = None,
    ) -> int:
        with Session(self.engine) as session:
            with session.begin():
                record = ExperimentRun(
                    experiment_id=experiment_id,
                    model=model,
                    rung=rung,
                    params_json=params_json,
                    metrics_json=metrics_json,
                    train_seconds=train_seconds,
                    peak_rss_mb=peak_rss_mb,
                    status=status,
                    failure_reason=failure_reason,
                    created_at=datetime.now(UTC),
                )
                session.add(record)
                session.flush()
                return int(record.id)

    def update_experiment_run(
        self,
        experiment_run_id: int,
        *,
        metrics_json: str,
        status: str | None = None,
        failure_reason: str | None = None,
    ) -> None:
        with Session(self.engine) as session:
            with session.begin():
                record = session.get(ExperimentRun, experiment_run_id)
                if record is None:
                    raise KeyError("experiment run not found")
                record.metrics_json = metrics_json
                if status is not None:
                    record.status = status
                if failure_reason is not None:
                    record.failure_reason = failure_reason

    @staticmethod
    def _experiment_dict(row: Experiment) -> dict[str, object]:
        return {
            "id": row.id,
            "run_id": row.run_id,
            "dataset_version_id": row.dataset_version_id,
            "task": row.task,
            "config_json": row.config_json,
            "config_hash": row.config_hash,
            "status": row.status,
            "seed": row.seed,
            "code_version": row.code_version,
            "created_at": row.created_at,
            "finished_at": row.finished_at,
        }

    def get_experiment(self, experiment_id: str) -> dict[str, object] | None:
        with Session(self.engine) as session:
            row = session.get(Experiment, experiment_id)
            return self._experiment_dict(row) if row is not None else None

    def list_experiments(
        self, dataset_version_id: str | None = None
    ) -> list[dict[str, object]]:
        with Session(self.engine) as session:
            statement = select(Experiment).order_by(Experiment.created_at)
            if dataset_version_id is not None:
                statement = statement.where(
                    Experiment.dataset_version_id == dataset_version_id
                )
            return [self._experiment_dict(row) for row in session.scalars(statement)]

    def list_runs(self, experiment_id: str) -> list[dict[str, object]]:
        with Session(self.engine) as session:
            rows = session.scalars(
                select(ExperimentRun)
                .where(ExperimentRun.experiment_id == experiment_id)
                .order_by(ExperimentRun.id)
            )
            return [
                {
                    "id": row.id,
                    "experiment_id": row.experiment_id,
                    "model": row.model,
                    "rung": row.rung,
                    "params_json": row.params_json,
                    "metrics_json": row.metrics_json,
                    "train_seconds": row.train_seconds,
                    "peak_rss_mb": row.peak_rss_mb,
                    "status": row.status,
                    "failure_reason": row.failure_reason,
                    "created_at": row.created_at,
                }
                for row in rows
            ]

    @staticmethod
    def _project_dict(session: Session, row: Project) -> dict[str, object]:
        version = session.get(DatasetVersion, row.dataset_version_id)
        if version is None:  # guarded by the foreign key; protects corrupted DBs
            raise RuntimeError("project dataset version is missing")
        dataset = session.get(Dataset, version.dataset_id)
        if dataset is None:
            raise RuntimeError("project dataset is missing")
        plan_head = session.get(ProjectPlanHead, row.id)

        def utc_iso(value: datetime) -> str:
            normalized = (
                value.replace(tzinfo=UTC)
                if value.tzinfo is None
                else value.astimezone(UTC)
            )
            return normalized.isoformat().replace("+00:00", "Z")

        return {
            "id": row.id,
            "name": row.name,
            "dataset_version_id": row.dataset_version_id,
            "dataset_hash": version.dataset_hash,
            "schema_hash": version.schema_hash,
            "dataset_name": dataset.name,
            "rows": version.rows,
            "columns": version.columns,
            "size_bytes": version.size_bytes,
            "target": row.target,
            "current_plan_id": plan_head.source_plan_id if plan_head else None,
            "current_plan_identity": plan_head.plan_identity if plan_head else None,
            "current_plan_revision_id": plan_head.revision_id if plan_head else None,
            "created_at": utc_iso(row.created_at),
            "updated_at": utc_iso(row.updated_at),
        }

    def create_project(
        self,
        *,
        name: str,
        dataset_version_id: str,
        target: str | None = None,
    ) -> dict[str, object]:
        project = Project(
            id=uuid.uuid4().hex,
            name=name,
            dataset_version_id=dataset_version_id,
            target=target,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        with Session(self.engine) as session:
            with session.begin():
                if session.get(DatasetVersion, dataset_version_id) is None:
                    raise ValueError("dataset version is not registered")
                session.add(project)
                session.flush()
                return self._project_dict(session, project)

    def get_project(self, project_id: str) -> dict[str, object] | None:
        with Session(self.engine) as session:
            row = session.get(Project, project_id)
            return None if row is None else self._project_dict(session, row)

    def list_projects(self) -> list[dict[str, object]]:
        with Session(self.engine) as session:
            rows = session.scalars(
                select(Project).order_by(Project.updated_at.desc(), Project.id)
            )
            return [self._project_dict(session, row) for row in rows]

    def update_project(
        self,
        project_id: str,
        *,
        name: str,
        target: str | None,
    ) -> dict[str, object]:
        with Session(self.engine) as session:
            with session.begin():
                row = session.get(Project, project_id)
                if row is None:
                    raise KeyError("project not found")
                row.name = name
                row.target = target
                row.updated_at = datetime.now(UTC)
                session.flush()
                return self._project_dict(session, row)

    def append_artifact_trust_event(self, event: dict[str, object]) -> None:
        """Append one immutable, idempotent artifact trust record."""
        from glassbox.leakage.models import canonical_bytes

        event_id = event.get("event_id")
        if not isinstance(event_id, str) or len(event_id) != 64:
            raise ValueError("artifact trust event identity is invalid")
        event_body = {key: value for key, value in event.items() if key != "event_id"}
        if hashlib.sha256(canonical_bytes(event_body)).hexdigest() != event_id:
            raise ValueError("artifact trust event identity does not match its content")
        event_json = json.dumps(
            event.get("evidence"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        evidence_digest = hashlib.sha256(
            canonical_bytes(json.loads(event_json))
        ).hexdigest()
        if evidence_digest != event.get("evidence_sha256"):
            raise ValueError("artifact trust evidence checksum is invalid")
        row_values = {
            "event_id": event_id,
            "schema_version": event.get("schema_version"),
            "training_job_id": event.get("training_job_id"),
            "project_id": event.get("project_id"),
            "status": event.get("status"),
            "reason_code": event.get("reason_code"),
            "dataset_fingerprint": event.get("dataset_fingerprint"),
            "plan_identity": event.get("plan_identity"),
            "package_manifest_sha256": event.get("package_manifest_sha256"),
            "evidence_json": event_json,
            "evidence_sha256": event.get("evidence_sha256"),
        }
        with Session(self.engine) as session:
            with session.begin():
                current = session.get(ArtifactTrustEvent, event_id)
                if current is not None:
                    existing = {
                        key: getattr(current, key)
                        for key in row_values
                        if key != "evidence_json"
                    }
                    expected = {
                        key: value
                        for key, value in row_values.items()
                        if key != "evidence_json"
                    }
                    if existing != expected or current.evidence_json != event_json:
                        raise ValueError("artifact trust event ID conflicts")
                    return
                session.add(
                    ArtifactTrustEvent(
                        **row_values,
                        created_at=datetime.now(UTC),
                    )
                )

    def list_artifact_trust_events(
        self,
        *,
        training_job_id: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, object]]:
        with Session(self.engine) as session:
            statement = select(ArtifactTrustEvent).order_by(
                ArtifactTrustEvent.created_at,
                ArtifactTrustEvent.event_id,
            )
            if training_job_id is not None:
                statement = statement.where(
                    ArtifactTrustEvent.training_job_id == training_job_id
                )
            if project_id is not None:
                statement = statement.where(ArtifactTrustEvent.project_id == project_id)
            return [
                {
                    "event_id": row.event_id,
                    "schema_version": row.schema_version,
                    "training_job_id": row.training_job_id,
                    "project_id": row.project_id,
                    "status": row.status,
                    "reason_code": row.reason_code,
                    "dataset_fingerprint": row.dataset_fingerprint,
                    "plan_identity": row.plan_identity,
                    "package_manifest_sha256": row.package_manifest_sha256,
                    "evidence": json.loads(row.evidence_json),
                    "evidence_sha256": row.evidence_sha256,
                    "created_at": row.created_at,
                }
                for row in session.scalars(statement)
            ]


class SQLiteMetadataStore(SQLAlchemyMetadataStore):
    """Own a SQLite engine, applying packaged Alembic migrations on open."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db_url = URL.create("sqlite", database=str(self.path.resolve()))
        migration_dir = Path(__file__).parent / "migrations"
        config = Config(str(migration_dir / "alembic.ini"))
        config.set_main_option("script_location", str(migration_dir))
        config.set_main_option(
            "sqlalchemy.url",
            db_url.render_as_string(hide_password=False).replace("%", "%%"),
        )
        command.upgrade(config, "head")
        engine = create_engine(db_url, connect_args={"timeout": 30})

        @event.listens_for(engine, "connect")
        def set_sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.close()

        super().__init__(engine)

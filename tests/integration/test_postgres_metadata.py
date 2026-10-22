"""PostgreSQL persistence for shared metadata and explicit migration."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from glassbox.ledger.ledger import Ledger
from glassbox.orchestration.artifact_trust import build_trust_event
from glassbox.orchestration.metadata.migration import (
    MetadataMigrationConflict,
    migrate_sqlite_metadata_to_postgresql,
)
from glassbox.orchestration.metadata.models import (
    Dataset,
    LeakageDecisionRecord,
    ProjectPlanHead,
)
from glassbox.orchestration.metadata.postgres_store import PostgreSQLMetadataStore
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from tests.integration import test_postgres_jobs

pytestmark = pytest.mark.postgresql
postgres_url = test_postgres_jobs.postgres_url


def test_postgres_metadata_serializes_ledger_and_experiment_ids(
    postgres_url: str,
) -> None:
    store = PostgreSQLMetadataStore.connect(postgres_url)
    dataset_request = {
        "name": "concurrency",
        "dataset_hash": hashlib.sha256(b"concurrency-dataset").hexdigest(),
        "schema_hash": hashlib.sha256(b"concurrency-schema").hexdigest(),
        "source_sha256": hashlib.sha256(b"concurrency-source").hexdigest(),
        "rows": 1,
        "columns": 1,
        "size_bytes": 1,
        "storage_uri": "registered://concurrency",
    }
    with ThreadPoolExecutor(max_workers=8) as executor:
        registrations = list(
            executor.map(lambda _: store.register_dataset(**dataset_request), range(8))
        )
    assert (
        len({(dataset_id, version_id) for dataset_id, version_id, _ in registrations})
        == 1
    )
    assert sum(created for _, _, created in registrations) == 1
    _, version_id, _ = registrations[0]
    run_ids = [
        store.create_run(
            kind="metadata_concurrency",
            dataset_version_id=version_id,
            code_version="test",
        )
        for _ in range(4)
    ]

    def append_events(run_id: str) -> None:
        ledger = Ledger(store.ledger_store_for(run_id), run_id)
        for index in range(25):
            ledger.record(
                stage="concurrency",
                subject=str(index),
                decision="recorded",
                reasons=["postgres row lock"],
                evidence={},
            )

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(append_events, run_ids * 2))
    for run_id in run_ids:
        entries = store.ledger_store_for(run_id).list_for_run(run_id)
        assert len(entries) == 50
        assert [entry.seq for entry in entries] == list(range(1, 51))

    def create_experiment(run_id: str) -> str:
        return store.create_experiment(
            run_id=run_id,
            dataset_version_id=version_id,
            task="regression",
            config_json="{}",
            config_hash=hashlib.sha256(b"{}").hexdigest(),
            seed=3,
            code_version="test",
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        identifiers = list(executor.map(create_experiment, run_ids * 2))
    assert len(set(identifiers)) == 8
    store.close()

    reopened = PostgreSQLMetadataStore.connect(postgres_url, migrate=False)
    try:
        assert (
            reopened.get_dataset_version(
                hashlib.sha256(b"concurrency-dataset").hexdigest()
            )
            is not None
        )
        for run_id in run_ids:
            assert len(reopened.ledger_store_for(run_id).list_for_run(run_id)) == 50
    finally:
        reopened.close()


def test_sqlite_metadata_migration_dry_run_apply_and_retry(
    tmp_path: Path, postgres_url: str
) -> None:
    sqlite_path = tmp_path / "glassbox.db"
    store = SQLiteMetadataStore(sqlite_path)
    _, version_id, _ = store.register_dataset(
        name="migration",
        dataset_hash=hashlib.sha256(b"migration-dataset").hexdigest(),
        schema_hash=hashlib.sha256(b"migration-schema").hexdigest(),
        source_sha256=hashlib.sha256(b"migration-source").hexdigest(),
        rows=7,
        columns=3,
        size_bytes=123,
        storage_uri="registered://migration",
    )
    run_id = store.create_run(
        kind="leakage_review", dataset_version_id=version_id, code_version="test"
    )
    entry = Ledger(store.ledger_store_for(run_id), run_id).record(
        stage="leakage_review",
        subject="finding",
        decision="dismiss",
        reasons=["domain review"],
        evidence={"status": "confirmed"},
        actor="user",
    )
    project = store.create_project(
        name="migration project",
        dataset_version_id=version_id,
        target="target",
    )
    decision_id = hashlib.sha256(b"migration-decision").hexdigest()
    with Session(store.engine) as session, session.begin():
        session.add(
            ProjectPlanHead(
                project_id=str(project["id"]),
                source_plan_id="a" * 32,
                plan_identity="b" * 64,
                revision_id=None,
            )
        )
        session.add(
            LeakageDecisionRecord(
                id=decision_id,
                schema_version=1,
                project_id=str(project["id"]),
                idempotency_key="migration-review",
                request_hash="c" * 64,
                scan_id=run_id,
                finding_id="d" * 64,
                decision_type="dismiss",
                dataset_fingerprint=hashlib.sha256(b"migration-dataset").hexdigest(),
                artifact_manifest_sha256="e" * 64,
                base_plan_identity="b" * 64,
                proposed_plan_identity=None,
                proposed_plan_path=None,
                plan_diff_json="[]",
                selected_columns_json="[]",
                reason="domain review",
                ledger_run_id=run_id,
                ledger_sequence=entry.seq,
                created_at=datetime.now(UTC),
            )
        )
    trust_event = build_trust_event(
        training_job_id="f" * 32,
        status="Verified",
        reason_code="execution_provenance_verified",
        dataset_fingerprint=hashlib.sha256(b"migration-dataset").hexdigest(),
        plan_identity="b" * 64,
        package_manifest_sha256="e" * 64,
        evidence={"package_manifest_verified": True},
        project_id=str(project["id"]),
    )
    store.append_artifact_trust_event(trust_event)
    store.close()
    source_sha256_before = hashlib.sha256(sqlite_path.read_bytes()).hexdigest()

    dry_run = migrate_sqlite_metadata_to_postgresql(
        sqlite_path=sqlite_path, database_url=postgres_url, apply=False
    )
    assert dry_run.applied is False
    dry_run_by_table = {item.table: item for item in dry_run.tables}
    assert sum(item.rows_to_copy for item in dry_run.tables) > 0
    assert dry_run_by_table["projects"].rows_to_copy == 1
    assert dry_run_by_table["project_plan_heads"].rows_to_copy == 1
    assert dry_run_by_table["leakage_decisions"].rows_to_copy == 1
    assert dry_run_by_table["artifact_trust_events"].rows_to_copy == 1
    empty = PostgreSQLMetadataStore.connect(postgres_url, migrate=False)
    try:
        assert empty.get_project(str(project["id"])) is None
    finally:
        empty.close()

    applied = migrate_sqlite_metadata_to_postgresql(
        sqlite_path=sqlite_path, database_url=postgres_url, apply=True
    )
    assert applied.applied is True
    assert hashlib.sha256(sqlite_path.read_bytes()).hexdigest() == source_sha256_before
    reopened = PostgreSQLMetadataStore.connect(postgres_url, migrate=False)
    try:
        assert reopened.get_project(str(project["id"])) is not None
        assert (
            reopened.list_artifact_trust_events(training_job_id="f" * 32)[0]["status"]
            == "Verified"
        )
        assert len(reopened.ledger_store_for(run_id).list_for_run(run_id)) == 1
        appended = Ledger(reopened.ledger_store_for(run_id), run_id).record(
            stage="migration_check",
            subject="after_migration",
            decision="writable",
            reasons=["sequence advanced"],
            evidence={},
        )
        assert appended.seq == 2
    finally:
        reopened.close()

    retried = migrate_sqlite_metadata_to_postgresql(
        sqlite_path=sqlite_path, database_url=postgres_url, apply=True
    )
    assert [table.rows_to_copy for table in retried.tables] == [0] * len(retried.tables)
    assert [table.identity_sha256 for table in applied.tables] == [
        table.identity_sha256 for table in retried.tables
    ]


def test_sqlite_migration_conflict_rolls_back_prior_table_inserts(
    tmp_path: Path, postgres_url: str
) -> None:
    sqlite_path = tmp_path / "conflict.db"
    source = SQLiteMetadataStore(sqlite_path)
    dataset_hash_value = hashlib.sha256(b"shared-version").hexdigest()
    source_dataset_id, _, _ = source.register_dataset(
        name="source",
        dataset_hash=dataset_hash_value,
        schema_hash="a" * 64,
        source_sha256="b" * 64,
        rows=2,
        columns=1,
        size_bytes=10,
        storage_uri="registered://source",
    )
    source.close()

    destination = PostgreSQLMetadataStore.connect(postgres_url)
    _, existing_version_id, _ = destination.register_dataset(
        name="existing",
        dataset_hash=dataset_hash_value,
        schema_hash="a" * 64,
        source_sha256="b" * 64,
        rows=2,
        columns=1,
        size_bytes=10,
        storage_uri="registered://existing",
    )
    existing = destination.get_dataset_version(dataset_hash_value)
    assert existing is not None and existing["id"] == existing_version_id
    destination.close()

    with pytest.raises(
        MetadataMigrationConflict, match="unique or foreign-key conflict"
    ):
        migrate_sqlite_metadata_to_postgresql(
            sqlite_path=sqlite_path, database_url=postgres_url, apply=True
        )
    reopened = PostgreSQLMetadataStore.connect(postgres_url, migrate=False)
    try:
        assert reopened.get_dataset_version(dataset_hash_value) is not None
        with Session(reopened.engine) as session:
            assert session.get(Dataset, source_dataset_id) is None
    finally:
        reopened.close()

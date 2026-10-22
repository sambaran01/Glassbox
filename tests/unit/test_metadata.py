"""SQLite metadata persistence and migration tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.orchestration.artifact_trust import build_trust_event
from glassbox.orchestration.metadata.models import Base
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore


def _store(path: Path) -> SQLiteMetadataStore:
    return SQLiteMetadataStore(path)


@pytest.mark.parametrize("sqlite", [False, True], ids=["memory", "sqlite"])
def test_ledger_store_contract(tmp_path: Path, sqlite: bool) -> None:
    if sqlite:
        store: object = _store(tmp_path / "metadata.db")
        metadata = store
        dataset, version, _ = metadata.register_dataset(
            name="name",
            dataset_hash="a" * 64,
            schema_hash="b" * 64,
            source_sha256="c" * 64,
            rows=1,
            columns=1,
            size_bytes=2,
            storage_uri="somewhere",
        )
        run_id = metadata.create_run(
            kind="test", dataset_version_id=version, code_version="test"
        )
        ledger_store = metadata.ledger_store_for(run_id)
    else:
        ledger_store = InMemoryLedgerStore()
        run_id = "run"
    ledger = Ledger(ledger_store, run_id, lambda: datetime(2026, 1, 1, tzinfo=UTC))
    one = ledger.record(
        stage="s",
        subject="sub",
        decision="one",
        reasons=["why"],
        evidence={"x": [1, "two"]},
    )
    two = ledger.record(
        stage="s", subject="sub2", decision="two", reasons=["why"], evidence={}
    )
    assert [row.seq for row in ledger.query()] == [1, 2]
    assert ledger_store.get(run_id, one.seq) == one
    assert ledger_store.list_for_run(run_id) == [one, two]
    replacement = ledger.override(1, "replacement", "shared contract override")
    assert replacement.overrides == 1
    assert {row.decision for row in ledger.effective()} == {"replacement", "two"}
    restored = Ledger.from_json(ledger.export_json(), InMemoryLedgerStore(), run_id)
    assert restored.store.list_for_run(run_id) == ledger.store.list_for_run(run_id)
    if sqlite:
        metadata.close()


def test_ledger_batch_and_timezone_round_trip(tmp_path: Path) -> None:
    store = _store(tmp_path / "metadata.db")
    _, version, _ = store.register_dataset(
        name="n",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        source_sha256="c" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="u",
    )
    run = store.create_run(kind="test", dataset_version_id=version, code_version="v")
    ledger = Ledger(
        store.ledger_store_for(run),
        run,
        lambda: datetime(
            2026, 1, 1, 12, tzinfo=timezone(timedelta(hours=5, minutes=30))
        ),
    )
    entries = ledger.record_many(
        [
            {
                "stage": "s",
                "subject": str(i),
                "decision": "d",
                "reasons": ["r"],
                "evidence": {"i": i},
            }
            for i in range(3)
        ]
    )
    assert [entry.seq for entry in entries] == [1, 2, 3]
    assert all(
        entry.timestamp.hour == 6 and entry.timestamp.minute == 30 for entry in entries
    )
    stored = store.ledger_store_for(run).list_for_run(run)
    assert stored == entries
    assert all(
        entry.timestamp.utcoffset() == UTC.utcoffset(entry.timestamp)
        for entry in stored
    )
    store.close()


def test_metadata_idempotence_persistence_prefix_and_hostile_values(
    tmp_path: Path,
) -> None:
    db = tmp_path / "glassbox.db"
    store = _store(db)
    hostile = "x'; DROP TABLE datasets; -- ü " + "v" * 10000
    dataset, version, created = store.register_dataset(
        name=hostile,
        dataset_hash="1" * 64,
        schema_hash="2" * 64,
        source_sha256="3" * 64,
        rows=3,
        columns=1,
        size_bytes=2,
        storage_uri=hostile,
    )
    assert created
    assert store.register_dataset(
        name="new name",
        dataset_hash="1" * 64,
        schema_hash="2" * 64,
        source_sha256="3" * 64,
        rows=3,
        columns=1,
        size_bytes=2,
        storage_uri="uri",
    ) == (dataset, version, False)
    assert store.find_versions_by_prefix("1" * 8)[0]["id"] == version
    run_id = store.create_run(
        kind="ingest", dataset_version_id=version, code_version="v"
    )
    ledger = Ledger(store.ledger_store_for(run_id), run_id)
    entry = ledger.record(
        stage="ingestion",
        subject=hostile,
        decision=hostile,
        reasons=[hostile],
        evidence={"hostile": hostile},
    )
    store.close()
    reopened = _store(db)
    assert reopened.list_datasets()[0]["name"] == hostile
    assert reopened.ledger_store_for(run_id).get(run_id, 1) == entry
    reopened.close()


def test_sqlite_foreign_keys_and_unique_hash(tmp_path: Path) -> None:
    store = _store(tmp_path / "meta.db")
    dataset_id, _, _ = store.register_dataset(
        name="n",
        dataset_hash="h" * 64,
        schema_hash="s" * 64,
        source_sha256="x" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="u",
    )
    with store.engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO dataset_versions "
                    "(id,dataset_id,dataset_hash,schema_hash,source_sha256,rows,columns,"
                    "size_bytes,storage_uri,created_at) VALUES "
                    "('v','missing','h','s','x',0,0,0,'u','2026-01-01')"
                )
            )
        conn.rollback()
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO dataset_versions "
                    "(id,dataset_id,dataset_hash,schema_hash,source_sha256,rows,columns,"
                    "size_bytes,storage_uri,created_at) VALUES "
                    "('v',:dataset_id,:hash,'s','x',0,0,0,'u','2026-01-01')"
                ),
                {"dataset_id": dataset_id, "hash": "h" * 64},
            )
    store.close()


def test_concurrent_appends_do_not_lose_sequences(tmp_path: Path) -> None:
    store = _store(tmp_path / "meta.db")
    version: str
    _, version, _ = store.register_dataset(
        name="n",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        source_sha256="c" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="u",
    )
    run_ids = [
        store.create_run(kind="x", dataset_version_id=version, code_version="v")
        for _ in range(2)
    ]

    def append(run_id: str) -> None:
        ledger = Ledger(store.ledger_store_for(run_id), run_id)
        for index in range(100):
            ledger.record(
                stage="s", subject=str(index), decision="d", reasons=["r"], evidence={}
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(append, run_ids))
    for run_id in run_ids:
        entries = store.ledger_store_for(run_id).list_for_run(run_id)
        assert len(entries) == 100
        assert [entry.seq for entry in entries] == list(range(1, 101))
    store.close()


def test_ingest_source_index_is_idempotent_and_option_specific(tmp_path: Path) -> None:
    store = _store(tmp_path / "ingest-source.db")
    _, version, _ = store.register_dataset(
        name="source",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        source_sha256="c" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="uri",
    )
    assert store.find_ingest_source("s", "o") is None
    store.remember_ingest_source("s", "o", "a" * 64)
    assert store.find_ingest_source("s", "o") == "a" * 64
    assert store.find_ingest_source("s", "x") is None
    store.close()


def test_migration_fresh_reopen_and_models_match(tmp_path: Path) -> None:
    db = tmp_path / "new.db"
    store = _store(db)
    store.close()
    store = _store(db)
    store.close()
    engine = create_engine(f"sqlite:///{db}")
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == {
        "alembic_version",
        "datasets",
        "dataset_versions",
        "runs",
        "ledger_entries",
        "experiments",
        "experiment_runs",
        "ingest_sources",
        "jobs",
        "projects",
        "project_plan_heads",
        "leakage_decisions",
        "artifact_trust_events",
    }
    # SQLAlchemy metadata is the same declarative metadata used as Alembic's target.
    assert set(Base.metadata.tables) == {
        "datasets",
        "dataset_versions",
        "runs",
        "ledger_entries",
        "experiments",
        "experiment_runs",
        "ingest_sources",
        "jobs",
        "projects",
        "project_plan_heads",
        "leakage_decisions",
        "artifact_trust_events",
    }
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []
    engine.dispose()


def test_artifact_trust_events_are_persistent_idempotent_and_immutable(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path / "artifact-trust.db")
    _, version, _ = store.register_dataset(
        name="trust",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        source_sha256="c" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="registered://trust",
    )
    project = store.create_project(name="trust project", dataset_version_id=version)
    verified = build_trust_event(
        training_job_id="d" * 32,
        status="Verified",
        reason_code="execution_provenance_verified",
        dataset_fingerprint="a" * 64,
        plan_identity="e" * 64,
        package_manifest_sha256="f" * 64,
        project_id=str(project["id"]),
        evidence={"package_manifest_verified": True},
    )

    store.append_artifact_trust_event(verified)
    store.append_artifact_trust_event(verified)
    assert len(store.list_artifact_trust_events(training_job_id="d" * 32)) == 1

    conflicting = {**verified, "reason_code": "changed_after_recording"}
    with pytest.raises(ValueError, match="identity does not match"):
        store.append_artifact_trust_event(conflicting)
    store.close()

    reopened = _store(tmp_path / "artifact-trust.db")
    events = reopened.list_artifact_trust_events(
        training_job_id="d" * 32,
        project_id=str(project["id"]),
    )
    assert events[0]["status"] == "Verified"
    assert events[0]["evidence"] == {"package_manifest_verified": True}
    reopened.close()


def test_experiment_ids_are_unique_concurrently(tmp_path: Path) -> None:
    store = _store(tmp_path / "experiments.db")
    _, version, _ = store.register_dataset(
        name="d",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        source_sha256="c" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="uri",
    )
    runs = [
        store.create_run(
            kind="experiment", dataset_version_id=version, code_version="v"
        )
        for _ in range(6)
    ]

    def create(run_id: str) -> str:
        return store.create_experiment(
            run_id=run_id,
            dataset_version_id=version,
            task="regression",
            config_json="{}",
            config_hash="d" * 64,
            seed=4,
            code_version="v",
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(create, runs))
    assert len(set(ids)) == 6
    assert all(value.startswith("EXP-") for value in ids)
    experiment_id = ids[0]
    store.add_experiment_run(
        experiment_id=experiment_id,
        model="dummy",
        rung=None,
        params_json="{}",
        metrics_json='{"rmse": 1.0}',
        train_seconds=0.1,
        peak_rss_mb=12,
        status="succeeded",
    )
    assert len(store.list_runs(experiment_id)) == 1
    assert store.get_experiment(experiment_id) is not None
    store.update_experiment(experiment_id, status="succeeded")
    assert store.get_experiment(experiment_id)["status"] == "succeeded"
    store.close()


@pytest.mark.slow
def test_ten_thousand_entry_round_trip_timing(tmp_path: Path) -> None:
    import time

    store = _store(tmp_path / "meta.db")
    version: str
    _, version, _ = store.register_dataset(
        name="n",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        source_sha256="c" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="u",
    )
    run = store.create_run(kind="test", dataset_version_id=version, code_version="v")
    ledger = Ledger(store.ledger_store_for(run), run)
    started = time.perf_counter()
    for index in range(10_000):
        ledger.record(
            stage="test",
            subject=str(index),
            decision="done",
            reasons=["recorded"],
            evidence={"index": index},
        )
    entries = ledger.query(include_superseded=True)
    elapsed = time.perf_counter() - started
    print(f"10,000 SQLite ledger appends and readback: {elapsed:.3f}s")
    assert len(entries) == 10_000
    assert entries[-1].seq == 10_000
    batch_run = store.create_run(
        kind="test", dataset_version_id=version, code_version="v"
    )
    batch_ledger = Ledger(store.ledger_store_for(batch_run), batch_run)
    drafts = [
        {
            "stage": "test",
            "subject": str(index),
            "decision": "done",
            "reasons": ["recorded"],
            "evidence": {"index": index},
        }
        for index in range(10_000)
    ]
    batch_started = time.perf_counter()
    batch_ledger.record_many(drafts)
    batch_entries = batch_ledger.query(include_superseded=True)
    batch_elapsed = time.perf_counter() - batch_started
    print(f"10,000 SQLite ledger record_many and readback: {batch_elapsed:.3f}s")
    assert len(batch_entries) == 10_000
    assert batch_entries[-1].seq == 10_000
    # Recorded for the requested final report; avoid a speed threshold.
    assert elapsed > 0
    assert batch_elapsed > 0
    store.close()

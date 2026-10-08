"""Ingestion report bridge tests."""

from pathlib import Path

from benchmarks.generate import generate

from glassbox.core.budget import ResourceBudget
from glassbox.core.settings import Settings
from glassbox.ingest.registry import ingest_dataset
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.register import register_ingested_dataset
from glassbox.storage.local import LocalDatasetStorage


def test_register_ingested_dataset_and_repeat_is_idempotent(tmp_path: Path) -> None:
    source = generate(5_000, tmp_path / "source.parquet", chunk_rows=1_000)
    settings = Settings(home=tmp_path / "home")
    budget = ResourceBudget(memory_gb=2, threads=2, time_minutes=5)
    storage = LocalDatasetStorage(settings.home)
    report = ingest_dataset(source, storage, settings, budget)
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        first = register_ingested_dataset(
            metadata,
            report,
            storage_uri=str(storage.dataset_path(report.dataset_hash)),
        )
        entries1 = metadata.ledger_store_for(first.run_id).list_for_run(first.run_id)
        assert len(entries1) == len(report.decisions)
        repeated_report = ingest_dataset(source, storage, settings, budget)
        second = register_ingested_dataset(
            metadata,
            repeated_report,
            storage_uri=str(storage.dataset_path(report.dataset_hash)),
        )
        assert second.already_registered
        assert first.dataset_id == second.dataset_id
        assert len(metadata.list_datasets()) == 1
        assert len(metadata.run_ids_for_version(first.dataset_version_id)) == 2
        entries2 = metadata.ledger_store_for(second.run_id).list_for_run(second.run_id)
        assert [item.decision for item in entries2].count("already registered") == 1

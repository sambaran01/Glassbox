"""Metadata persistence boundary used by orchestration."""

from datetime import datetime
from typing import Protocol

from glassbox.ledger.store import LedgerStore


class MetadataStore(Protocol):
    """Dataset and run metadata operations."""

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
    ) -> tuple[str, str, bool]: ...

    def find_derived_version(
        self, parent_version_id: str, derivation_json: str
    ) -> dict[str, object] | None: ...

    def get_dataset_version(self, dataset_hash: str) -> dict[str, object] | None: ...

    def find_versions_by_prefix(self, prefix: str) -> list[dict[str, object]]: ...

    def list_datasets(self) -> list[dict[str, object]]: ...

    def find_ingest_source(
        self, source_sha256: str, options_hash: str
    ) -> str | None: ...

    def remember_ingest_source(
        self, source_sha256: str, options_hash: str, dataset_hash: str
    ) -> None: ...

    def create_run(
        self, *, kind: str, dataset_version_id: str | None, code_version: str
    ) -> str: ...

    def finish_run(self, run_id: str, status: str) -> None: ...

    def get_run(self, run_id: str) -> dict[str, object] | None: ...

    def run_ids_for_version(self, version_id: str) -> list[str]: ...

    def ledger_store_for(self, run_id: str) -> LedgerStore: ...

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
    ) -> str: ...

    def update_experiment(self, experiment_id: str, *, status: str) -> None: ...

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
    ) -> int: ...

    def update_experiment_run(
        self,
        experiment_run_id: int,
        *,
        metrics_json: str,
        status: str | None = None,
        failure_reason: str | None = None,
    ) -> None: ...

    def get_experiment(self, experiment_id: str) -> dict[str, object] | None: ...

    def list_experiments(
        self, dataset_version_id: str | None = None
    ) -> list[dict[str, object]]: ...

    def list_runs(self, experiment_id: str) -> list[dict[str, object]]: ...

    def create_project(
        self,
        *,
        name: str,
        dataset_version_id: str,
        target: str | None = None,
    ) -> dict[str, object]: ...

    def get_project(self, project_id: str) -> dict[str, object] | None: ...

    def list_projects(self) -> list[dict[str, object]]: ...

    def update_project(
        self,
        project_id: str,
        *,
        name: str,
        target: str | None,
    ) -> dict[str, object]: ...

    def append_artifact_trust_event(self, event: dict[str, object]) -> None: ...

    def list_artifact_trust_events(
        self,
        *,
        training_job_id: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, object]]: ...


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    from datetime import UTC

    return datetime.now(UTC)

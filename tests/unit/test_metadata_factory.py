from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.core.settings import Settings
from glassbox.orchestration.jobs import JobQueue
from glassbox.orchestration.metadata.factory import open_metadata_store
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.worker import WorkerRuntime


def test_metadata_factory_keeps_sqlite_as_local_default(tmp_path: Path) -> None:
    store = open_metadata_store(
        Settings(home=tmp_path, job_backend="sqlite", _env_file=None)
    )
    try:
        assert isinstance(store, SQLiteMetadataStore)
        assert store.engine.dialect.name == "sqlite"
    finally:
        store.close()


def test_metadata_factory_does_not_fall_back_without_postgresql_url(
    tmp_path: Path,
) -> None:
    settings = Settings(
        home=tmp_path,
        job_backend="postgresql",
        database_url=None,
        _env_file=None,
    )
    with pytest.raises(ValueError, match="GLASSBOX_DATABASE_URL is required"):
        open_metadata_store(settings)


def test_worker_child_environment_forwards_postgresql_binding(tmp_path: Path) -> None:
    url = "postgresql://glassbox:secret@db.example/glassbox"
    settings = Settings(
        home=tmp_path,
        job_backend="postgresql",
        database_url=url,
        memory_gb=2,
        threads=1,
        time_minutes=2,
        _env_file=None,
    )
    runtime = WorkerRuntime(cast(JobQueue, object()), settings)
    environment = runtime._child_environment(
        ResourceBudget(memory_gb=2, threads=1, time_minutes=2)
    )
    assert environment["GLASSBOX_JOB_BACKEND"] == "postgresql"
    assert environment["GLASSBOX_DATABASE_URL"] == url

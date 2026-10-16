"""Explicit queue backend selection and no-fallback behavior."""

import pytest
from pydantic import SecretStr

from glassbox.core.settings import Settings
from glassbox.orchestration.postgres_jobs import normalize_postgresql_url
from glassbox.orchestration.queue_factory import open_job_queue


def test_sqlite_remains_default_and_rejects_misleading_database_url(
    tmp_path,
) -> None:
    settings = Settings(home=tmp_path / "home", _env_file=None)
    with open_job_queue(settings) as handle:
        assert handle.queue is not None
    with pytest.raises(ValueError, match="select GLASSBOX_JOB_BACKEND=postgresql"):
        open_job_queue(
            Settings(
                home=tmp_path / "other",
                database_url=SecretStr("postgresql://user:secret@host/db"),
                _env_file=None,
            )
        )


def test_postgresql_selection_never_falls_back_to_sqlite(tmp_path) -> None:
    settings = Settings(
        home=tmp_path / "home",
        job_backend="postgresql",
        _env_file=None,
    )
    with pytest.raises(ValueError, match="GLASSBOX_DATABASE_URL is required"):
        open_job_queue(settings)


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///glassbox.db",
        "postgresql://",
        "https://example.test/database",
    ],
)
def test_postgresql_url_requires_supported_scheme_and_target(url: str) -> None:
    with pytest.raises(ValueError, match="GLASSBOX_DATABASE_URL"):
        normalize_postgresql_url(url)


def test_postgresql_url_normalizes_to_psycopg_driver() -> None:
    normalized = normalize_postgresql_url(
        "postgresql://worker:private-secret@db.example.test/glassbox"
    )
    assert normalized.startswith("postgresql+psycopg://")
    assert "private-secret" in normalized

from pathlib import Path

import pytest

from glassbox.core.settings import Settings


def test_default_home(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", lambda: Path("C:/users/test"))
    assert Settings().home == Path("C:/users/test/.glassbox")


def test_home_environment_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GLASSBOX_HOME", "C:/data/glassbox")
    assert Settings().home == Path("C:/data/glassbox")


def test_ingestion_limits_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.max_input_gb == 20
    assert settings.min_free_disk_factor == 2.5
    assert settings.duckdb_memory_fraction == 0.7


def test_ingestion_limits_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GLASSBOX_MAX_INPUT_GB", "5")
    monkeypatch.setenv("GLASSBOX_MIN_FREE_DISK_FACTOR", "3")
    settings = Settings(_env_file=None)
    assert settings.max_input_gb == 5
    assert settings.min_free_disk_factor == 3


@pytest.mark.parametrize("fraction", [0.3, 0.9])
def test_duckdb_memory_fraction_accepts_boundaries(fraction: float) -> None:
    assert (
        Settings(duckdb_memory_fraction=fraction, _env_file=None).duckdb_memory_fraction
        == fraction
    )


@pytest.mark.parametrize("fraction", [0.29, 0.91])
def test_duckdb_memory_fraction_rejects_out_of_range(fraction: float) -> None:
    with pytest.raises(ValueError):
        Settings(duckdb_memory_fraction=fraction, _env_file=None)

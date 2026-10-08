from pathlib import Path

import pytest

from glassbox.core.settings import Settings


def test_default_home(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", lambda: Path("C:/users/test"))
    assert Settings().home == Path("C:/users/test/.glassbox")


def test_home_environment_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GLASSBOX_HOME", "C:/data/glassbox")
    assert Settings().home == Path("C:/data/glassbox")

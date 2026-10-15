from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from glassbox.plugins import registry, runtime
from glassbox.plugins.api import PluginMetadata


class FakeEntryPoint:
    def __init__(self, name: str, group: str, value: str = "sample:plugin") -> None:
        self.name = name
        self.group = group
        self.value = value
        self.dist = SimpleNamespace(name="sample-dist", version="1.2.3")
        self.loaded = 0

    def load(self) -> object:
        self.loaded += 1
        raise AssertionError("metadata discovery must not import plugins")


class FakePoints:
    def __init__(self, entries: list[FakeEntryPoint]) -> None:
        self.entries = entries

    def select(self, *, group: str) -> list[FakeEntryPoint]:
        return [entry for entry in self.entries if entry.group == group]


def test_discovery_is_metadata_only_and_deterministically_sorted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = FakeEntryPoint("zeta", registry.TRAINER_GROUP)
    second = FakeEntryPoint("alpha", registry.ANALYZER_GROUP)
    monkeypatch.setattr(
        registry.importlib.metadata,
        "entry_points",
        lambda: FakePoints([first, second]),
    )

    entries = registry.discover_plugins()

    assert [entry.plugin_id for entry in entries] == ["alpha", "zeta"]
    assert all(entry.status == "discoverable" for entry in entries)
    assert first.loaded == second.loaded == 0


def test_discovery_marks_duplicate_and_builtin_collisions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entries = FakePoints(
        [
            FakeEntryPoint("same", registry.TRAINER_GROUP, "one:plugin"),
            FakeEntryPoint("same", registry.TRAINER_GROUP, "two:plugin"),
            FakeEntryPoint("logistic", registry.TRAINER_GROUP),
        ]
    )
    monkeypatch.setattr(registry.importlib.metadata, "entry_points", lambda: entries)

    discovered = registry.discover_plugins()

    assert [item.status for item in discovered if item.plugin_id == "same"] == [
        "conflict",
        "conflict",
    ]
    assert (
        next(item for item in discovered if item.plugin_id == "logistic").status
        == "conflict"
    )


def test_structured_config_rejects_non_json_and_missing_validator() -> None:
    class Plugin:
        def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
            return config

    assert registry.validate_structured_config(Plugin(), {"depth": 2}) == {"depth": 2}
    with pytest.raises(ValueError, match="JSON serializable"):
        registry.validate_structured_config(Plugin(), {"bad": object()})
    with pytest.raises(ValueError, match="validate_config"):
        registry.validate_structured_config(object(), {})


def test_plugin_identity_freezes_installed_distribution_and_capabilities() -> None:
    entry = registry.PluginEntry(
        plugin_id="trainer.one",
        kind="trainer",
        entry_point="example:plugin",
        distribution="example-dist",
        distribution_version="1.2.3",
        status="discoverable",
    )
    metadata = PluginMetadata(
        plugin_id="trainer.one",
        kind="trainer",
        display_name="Example",
        api_version=1,
        implementation_version="4.5",
        capabilities={
            "tasks": ["binary_classification"],
            "training_modes": ["IN_MEMORY"],
            "feature_types": ["numeric"],
            "preprocessing": ["none"],
            "search": False,
            "prediction": "sklearn",
            "serialization": "joblib",
            "resource_estimation": True,
            "generated_execution": True,
            "replay": True,
        },
    )

    identity = registry.plugin_identity(entry, metadata)

    assert identity["plugin_id"] == "trainer.one"
    assert identity["distribution_version"] == "1.2.3"
    assert identity["implementation_version"] == "4.5"
    assert identity["capabilities"]["training_modes"] == ["IN_MEMORY"]


def test_selected_plugin_rejects_changed_approved_distribution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plugin = object()
    entry = registry.PluginEntry(
        plugin_id="trainer.one",
        kind="trainer",
        entry_point="example:plugin",
        distribution="example-dist",
        distribution_version="2.0",
        status="discoverable",
    )
    metadata = PluginMetadata(
        plugin_id="trainer.one",
        kind="trainer",
        display_name="Example",
        api_version=1,
        implementation_version="2.0",
        capabilities={
            "tasks": ["binary_classification"],
            "training_modes": ["IN_MEMORY"],
            "feature_types": ["numeric"],
            "preprocessing": ["none"],
            "search": False,
            "prediction": "sklearn",
            "serialization": "joblib",
            "resource_estimation": True,
            "generated_execution": True,
            "replay": True,
        },
    )
    monkeypatch.setattr(
        runtime, "load_plugin", lambda *args, **kwargs: (plugin, entry, metadata)
    )
    monkeypatch.setattr(
        runtime,
        "plugin_identity",
        lambda _entry, _metadata: {
            "plugin_id": "trainer.one",
            "kind": "trainer",
            "distribution_version": "2.0",
        },
    )
    monkeypatch.setattr(runtime, "validate_plugin_dependencies", lambda _metadata: [])

    with pytest.raises(ValueError, match="identity differs"):
        runtime.validate_binding(
            {
                "plugin_id": "trainer.one",
                "kind": "trainer",
                "distribution_version": "1.0",
            }
        )

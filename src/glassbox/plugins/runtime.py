"""Runtime adapter used by generated training for the selected approved plugin."""

from __future__ import annotations

from typing import Any

from glassbox.plugins.registry import (
    load_plugin,
    plugin_identity,
    validate_plugin_dependencies,
    validate_structured_config,
)


def build_estimator(binding: dict[str, Any]) -> Any:
    """Load the exact installed trainer bound into the approved model config."""
    plugin, _ = validate_binding(binding)
    config = binding.get("plugin_config")
    if not isinstance(config, dict):
        raise ValueError("approved plugin config is missing or invalid")
    estimator = plugin.build_estimator(validate_structured_config(plugin, config))
    if not callable(getattr(estimator, "fit", None)) or not callable(
        getattr(estimator, "predict", None)
    ):
        raise ValueError("plugin estimator must implement fit and predict")
    return estimator


def validate_binding(binding: dict[str, Any]) -> tuple[Any, Any]:
    """Check the selected entry point still matches its approved identity."""
    plugin_id = binding.get("plugin_id")
    if not isinstance(plugin_id, str):
        raise ValueError("approved plugin identity is missing plugin_id")
    plugin, entry, metadata = load_plugin(plugin_id, kind="trainer")
    current = plugin_identity(entry, metadata)
    approved_identity = {
        key: value for key, value in binding.items() if key != "plugin_config"
    }
    if current != approved_identity:
        raise ValueError(
            "installed trainer plugin identity differs from the approved plan"
        )
    missing = validate_plugin_dependencies(metadata)
    if missing:
        raise ValueError(f"approved plugin dependencies are unavailable: {missing}")
    return plugin, metadata

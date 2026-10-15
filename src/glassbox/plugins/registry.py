"""Metadata-first plugin discovery and explicit selected-plugin loading."""

from __future__ import annotations

import importlib.metadata
import json
import re
from dataclasses import dataclass, replace
from typing import Any, cast

from glassbox.plugins.api import PLUGIN_API_VERSION, PluginMetadata

TRAINER_GROUP = "glassbox.trainers"
ANALYZER_GROUP = "glassbox.analyzers"
_DISTRIBUTION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_BUILTINS = {
    "trainer": {
        "dummy",
        "logistic",
        "lightgbm",
        "random_forest",
        "hist_gradient_boosting",
        "sgd_classifier",
        "sgd_regressor",
        "xgboost",
    },
    "analyzer": {
        "numerical",
        "categorical",
        "datetime",
        "target",
        "quality",
        "correlation",
        "leakage",
    },
}


@dataclass(frozen=True)
class PluginEntry:
    plugin_id: str
    kind: str
    entry_point: str
    distribution: str | None
    distribution_version: str | None
    status: str
    error: str | None = None


def discover_plugins() -> list[PluginEntry]:
    """Read installed entry-point metadata without importing plugin code."""
    entries: list[PluginEntry] = []
    points = importlib.metadata.entry_points()
    for group, kind in ((TRAINER_GROUP, "trainer"), (ANALYZER_GROUP, "analyzer")):
        selected = points.select(group=group)
        for point in selected:
            dist = getattr(point, "dist", None)
            dist_name = getattr(dist, "name", None)
            dist_version = getattr(dist, "version", None)
            error = None
            if not _DISTRIBUTION.fullmatch(point.name):
                error = "entry-point name is not a valid plugin identifier"
            elif point.name in _BUILTINS[kind]:
                error = "plugin identifier conflicts with a built-in name"
            entries.append(
                PluginEntry(
                    plugin_id=point.name,
                    kind=kind,
                    entry_point=point.value,
                    distribution=dist_name,
                    distribution_version=dist_version,
                    status="conflict"
                    if error and "conflicts" in error
                    else "invalid_metadata"
                    if error
                    else "discoverable",
                    error=error,
                )
            )
    entries.sort(
        key=lambda item: (
            item.plugin_id.casefold(),
            item.kind,
            item.entry_point,
            item.distribution or "",
        )
    )
    counts: dict[str, int] = {}
    for item in entries:
        key = item.plugin_id.casefold()
        counts[key] = counts.get(key, 0) + 1
    return [
        replace(item, status="conflict", error="duplicate plugin identifier")
        if counts[item.plugin_id.casefold()] > 1
        else item
        for item in entries
    ]


def metadata_for(
    entry: PluginEntry, *, expected_kind: str | None = None
) -> PluginMetadata:
    """Import and validate only the explicitly selected plugin entry point."""
    if entry.status != "discoverable":
        raise ValueError(entry.error or f"plugin status is {entry.status}")
    if expected_kind is not None and entry.kind != expected_kind:
        raise ValueError(
            f"plugin {entry.plugin_id!r} is a {entry.kind}, not {expected_kind}"
        )
    instance, metadata = _load_and_validate(entry)
    del instance
    return metadata


def load_plugin(
    plugin_id: str, *, kind: str
) -> tuple[Any, PluginEntry, PluginMetadata]:
    """Load one plugin after validating unique identity and distribution."""
    matches = [entry for entry in discover_plugins() if entry.plugin_id == plugin_id]
    if len(matches) != 1:
        raise ValueError(f"plugin {plugin_id!r} is missing or ambiguous")
    entry = matches[0]
    if entry.kind != kind:
        raise ValueError(f"plugin {plugin_id!r} is registered as {entry.kind}")
    instance, metadata = _load_and_validate(entry)
    return instance, entry, metadata


def plugin_identity(entry: PluginEntry, metadata: PluginMetadata) -> dict[str, Any]:
    """Return canonical JSON-safe identity suitable for approval binding."""
    return {
        "plugin_id": metadata.plugin_id,
        "kind": metadata.kind,
        "api_version": metadata.api_version,
        "implementation_version": metadata.implementation_version,
        "distribution": entry.distribution,
        "distribution_version": entry.distribution_version,
        "entry_point": entry.entry_point,
        "capabilities": metadata.capabilities.model_dump(mode="json"),
        "required_dependencies": list(metadata.required_dependencies),
        "configuration_schema": metadata.configuration_schema,
    }


def validate_plugin_dependencies(metadata: PluginMetadata) -> list[str]:
    """Return missing required distributions without attempting installation."""
    missing: list[str] = []
    for requirement in metadata.required_dependencies:
        name = re.split(r"[<>=!~;\[]", requirement, maxsplit=1)[0].strip()
        if not name:
            missing.append(requirement)
            continue
        try:
            importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            missing.append(requirement)
    return missing


def validate_structured_config(plugin: Any, config: dict[str, Any]) -> dict[str, Any]:
    """Validate JSON-only config through plugin's explicit schema hook."""
    try:
        json.dumps(config, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("plugin configuration must be JSON serializable") from exc
    validator = getattr(plugin, "validate_config", None)
    if not callable(validator):
        raise ValueError("plugin must implement validate_config(config)")
    result = validator(dict(config))
    if not isinstance(result, dict):
        raise ValueError("plugin validate_config must return a dictionary")
    try:
        json.dumps(result, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "validated plugin configuration must be JSON serializable"
        ) from exc
    return cast(dict[str, Any], result)


def _find_entry_point(entry: PluginEntry) -> importlib.metadata.EntryPoint:
    points = importlib.metadata.entry_points()
    selected = points.select(
        group=TRAINER_GROUP if entry.kind == "trainer" else ANALYZER_GROUP
    )
    for point in selected:
        if point.name == entry.plugin_id and point.value == entry.entry_point:
            return point
    raise ValueError("plugin entry point disappeared after discovery")


def _load_and_validate(entry: PluginEntry) -> tuple[Any, PluginMetadata]:
    loaded = _find_entry_point(entry).load()
    instance = loaded() if isinstance(loaded, type) else loaded
    raw = getattr(instance, "metadata", None)
    metadata = (
        raw if isinstance(raw, PluginMetadata) else PluginMetadata.model_validate(raw)
    )
    if metadata.plugin_id != entry.plugin_id or metadata.kind != entry.kind:
        raise ValueError("plugin metadata identity does not match its entry point")
    if metadata.api_version != PLUGIN_API_VERSION:
        raise ValueError(f"unsupported plugin API version {metadata.api_version}")
    from packaging.specifiers import InvalidSpecifier, SpecifierSet
    from packaging.version import Version

    from glassbox import __version__

    try:
        compatible = metadata.glassbox_requirement == "*" or Version(
            __version__
        ) in SpecifierSet(metadata.glassbox_requirement)
    except InvalidSpecifier as exc:
        raise ValueError("plugin has an invalid Glassbox compatibility range") from exc
    if not compatible:
        raise ValueError("plugin does not support this Glassbox version")
    dist_name = entry.distribution
    dist_version = entry.distribution_version
    if not dist_name or not dist_version:
        raise ValueError("entry point is missing installed distribution metadata")
    installed = importlib.metadata.distribution(dist_name)
    if installed.version != dist_version:
        raise ValueError("entry-point distribution metadata changed during discovery")
    return instance, metadata

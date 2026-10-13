"""Versioned, strictly validated reusable EDA configurations."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field
from yaml.nodes import MappingNode  # type: ignore[import-untyped]

from glassbox.core.budget import ResourceBudget

PRESET_SCHEMA_VERSION = 1
MAX_PRESET_BYTES = 64 * 1024
ANALYZERS = {
    "numerical",
    "categorical",
    "datetime",
    "target",
    "quality",
    "correlation",
    "leakage",
}


class AnalysisPreset(BaseModel):
    """Validated EDA selection, resource limits and analyzer caps."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(ge=1, le=PRESET_SCHEMA_VERSION)
    analyzers: list[str] = Field(min_length=1)
    memory_gb: float = Field(default=2.0, ge=2.0, allow_inf_nan=False)
    threads: int = Field(default=1, ge=1)
    time_minutes: float = Field(default=10.0, gt=0, allow_inf_nan=False)
    seed: int = 42
    sample_rows: int = Field(default=20_000, ge=1, le=200_000)
    correlation_max_columns: int = Field(default=30, ge=2, le=100)
    correlation_max_pairs: int = Field(default=100, ge=1, le=1000)
    correlation_max_categories: int = Field(default=20, ge=2, le=100)
    correlation_min_group_size: int = Field(default=2, ge=1)
    leakage_patterns: list[str] = Field(default_factory=list)
    leakage_mi_threshold: float = Field(default=0.8, ge=0, le=1, allow_inf_nan=False)
    leakage_probe_lift: float = Field(default=0.15, ge=0, allow_inf_nan=False)
    quality_max_columns: int = Field(default=40, ge=1, le=200)
    quality_max_missingness_pairs: int = Field(default=100, ge=1, le=100)
    quality_high_missingness_pct: float = Field(
        default=0.5, ge=0, le=1, allow_inf_nan=False
    )
    quality_missingness_overlap_min: float = Field(
        default=0.8, ge=0, le=1, allow_inf_nan=False
    )
    min_class_rows: int = Field(default=10, ge=2)
    leakage_max_features: int = Field(default=30, ge=1, le=30)
    leakage_max_probes: int = Field(default=20, ge=1, le=20)
    sentinel_values: dict[str, list[str | int | float | bool | None]] = Field(
        default_factory=dict
    )

    @classmethod
    def from_yaml(cls, path: Path) -> AnalysisPreset:
        with path.open("rb") as source:
            raw = source.read(MAX_PRESET_BYTES + 1)
        if len(raw) > MAX_PRESET_BYTES:
            raise ValueError(f"preset exceeds {MAX_PRESET_BYTES} bytes")
        for event in yaml.parse(raw):
            if isinstance(event, yaml.events.AliasEvent):
                raise ValueError("YAML aliases are not supported in EDA presets")
        node = yaml.compose(raw, Loader=yaml.SafeLoader)
        if node is None:
            raise ValueError("preset YAML is empty")
        _reject_duplicate_keys(node)
        value = yaml.safe_load(raw)
        if not isinstance(value, dict):
            raise ValueError("preset must be a YAML mapping")
        preset = cls.model_validate(value)
        if len(preset.analyzers) != len(set(preset.analyzers)):
            raise ValueError("preset analyzer names must be unique")
        unknown = set(preset.analyzers) - ANALYZERS - {"all"}
        if unknown:
            raise ValueError(f"unknown preset analyzers: {', '.join(sorted(unknown))}")
        return preset

    @property
    def identity(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    def budget(
        self,
        memory_gb: float | None,
        threads: int | None,
        time_minutes: float | None,
    ) -> ResourceBudget:
        return ResourceBudget(
            memory_gb=memory_gb if memory_gb is not None else self.memory_gb,
            threads=threads if threads is not None else self.threads,
            time_minutes=time_minutes
            if time_minutes is not None
            else self.time_minutes,
        )


def resolve_preset(value: str | None) -> tuple[AnalysisPreset, str | None]:
    """Resolve built-in quick/thorough or a user YAML file."""
    if value is None:
        return AnalysisPreset(
            schema_version=1,
            analyzers=["numerical", "categorical"],
            memory_gb=2,
            threads=1,
            time_minutes=10,
        ), None
    if value in {"quick", "thorough"}:
        return _builtin(value), value
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError("preset must be quick, thorough, or a readable YAML file")
    return AnalysisPreset.from_yaml(path), str(path.resolve())


def _builtin(name: str) -> AnalysisPreset:
    if name == "quick":
        return AnalysisPreset(
            schema_version=1,
            analyzers=["numerical", "categorical", "quality"],
            sample_rows=5_000,
            correlation_max_columns=12,
            correlation_max_pairs=40,
            memory_gb=2,
            threads=1,
            time_minutes=5,
        )
    return AnalysisPreset(
        schema_version=1,
        analyzers=["all"],
        sample_rows=100_000,
        correlation_max_columns=50,
        correlation_max_pairs=500,
        memory_gb=3,
        threads=2,
        time_minutes=30,
        leakage_patterns=["*payment*", "*settlement*", "*recovery*"],
    )


def _reject_duplicate_keys(node: yaml.Node) -> None:
    if isinstance(node, MappingNode):
        keys: set[str] = set()
        for key_node, value_node in node.value:
            key = str(key_node.value)
            if key in keys:
                raise ValueError(f"duplicate YAML key: {key}")
            keys.add(key)
            _reject_duplicate_keys(value_node)
    elif isinstance(node, yaml.SequenceNode):
        for child in node.value:
            _reject_duplicate_keys(child)

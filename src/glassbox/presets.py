"""Declarative, versioned experiment preset resolution."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Literal

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from yaml.nodes import MappingNode  # type: ignore[import-untyped]

from glassbox.modeling.preprocessing.spec import ModelFamily, PreprocessingConfig

PRESET_SCHEMA_VERSION = 1
MAX_PRESET_BYTES = 64 * 1024
_PRESET_ID = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_METRICS = {
    "binary_classification": {"roc_auc", "average_precision", "log_loss"},
    "regression": {"rmse", "mae", "r2"},
}


class PresetResources(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    memory_gb: float = Field(default=2.0, ge=2.0, allow_inf_nan=False)
    threads: int = Field(default=1, ge=1, le=64)
    time_minutes: float = Field(default=10.0, gt=0, le=1440, allow_inf_nan=False)


class PresetSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    max_candidates: int = Field(default=4, ge=1, le=4)
    max_rounds: int = Field(default=3, ge=1, le=8)
    initial_fraction: float = Field(default=0.05, gt=0, le=1)
    reduction_factor: int = Field(default=4, ge=2, le=16)


class PresetPreprocessing(BaseModel):
    """Strict mirror of supported preprocessing planner choices."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    low_cardinality_max: int = Field(default=30, ge=2)
    rare_level_min_frequency: int = Field(default=10, ge=1)
    frequency_smoothing: float = Field(default=1.0, ge=0)
    gbdt_category_max_levels: int = Field(default=5000, ge=2)
    missing_indicator_null_share: float = Field(default=0.05, ge=0, le=1)
    quantile_abs_skew_threshold: float = Field(default=2.0, ge=0)
    quantile_kurtosis_threshold: float = Field(default=10.0, ge=0)
    sparse_onehot_min_features: int = Field(default=1000, ge=1)
    quantile_fit_rows: int = Field(default=100_000, ge=1)
    quantile_n_quantiles: int = Field(default=1000, ge=1)
    transform_batch_rows: int = Field(default=100_000, ge=1)
    numeric_impute_strategy: Literal["median", "mean"] = "median"
    scale_numeric: bool = True
    log_transform_numeric: bool = False
    suspect_names: tuple[str, ...] = ()

    def to_config(self) -> PreprocessingConfig:
        return PreprocessingConfig.model_validate(self.model_dump())


class ExperimentPreset(BaseModel):
    """Strict configuration input; it never contains dataset or approval IDs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    preset_id: str
    kind: Literal["experiment"] = "experiment"
    description: str = Field(min_length=1, max_length=500)
    model: str | None = None
    family: ModelFamily = "linear"
    training_mode: Literal["auto", "in_memory", "out_of_core"] = "auto"
    seed: int = 42
    resources: PresetResources = Field(default_factory=PresetResources)
    preprocessing: PresetPreprocessing = Field(default_factory=PresetPreprocessing)
    primary_metric: str | None = None
    search: PresetSearch | None = None
    plugin_config: dict[str, Any] = Field(default_factory=dict)

    def validate_semantics(self) -> ExperimentPreset:
        if not _PRESET_ID.fullmatch(self.preset_id):
            raise ValueError("preset_id must be a stable lowercase identifier")
        try:
            json.dumps(self.plugin_config, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("plugin_config must contain JSON-safe values") from exc
        if _contains_environment_expression(self.plugin_config):
            raise ValueError("environment-variable interpolation is not supported")
        if self.training_mode == "out_of_core" and self.model not in {
            "sgd_classifier",
            "sgd_regressor",
            "lightgbm",
            "xgboost",
        }:
            raise ValueError(
                "out_of_core preset mode requires an explicit supported OOC model"
            )
        if self.search is not None and self.training_mode != "out_of_core":
            raise ValueError("preset search is currently supported only out of core")
        if self.search is not None and self.model not in {
            "sgd_classifier",
            "sgd_regressor",
            "lightgbm",
            "xgboost",
        }:
            raise ValueError("preset search requires an explicit supported model")
        if self.primary_metric is not None and self.primary_metric not in {
            metric for metrics in _METRICS.values() for metric in metrics
        }:
            raise ValueError("preset primary_metric is not supported")
        return self

    @property
    def content_sha256(self) -> str:
        canonical = json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    def provenance(self, *, overrides: dict[str, Any]) -> dict[str, Any]:
        resolved = self.model_dump(mode="json")
        resolved.pop("description", None)
        for dotted_key, value in overrides.items():
            segments = dotted_key.split(".")
            target = resolved
            for segment in segments[:-1]:
                child = target.get(segment)
                if not isinstance(child, dict):
                    child = {}
                    target[segment] = child
                target = child
            target[segments[-1]] = value
        return {
            "preset_id": self.preset_id,
            "schema_version": self.schema_version,
            "content_sha256": self.content_sha256,
            "resolved_values": resolved,
            "explicit_overrides": overrides,
        }


def builtin_experiment_presets() -> dict[str, ExperimentPreset]:
    """Return a small stable set of useful built-in experiment presets."""
    values = [
        ExperimentPreset(
            schema_version=1,
            preset_id="fast-classification",
            description=(
                "Linear binary-classification baseline for small and medium data."
            ),
            family="linear",
            primary_metric="roc_auc",
            resources=PresetResources(memory_gb=2, threads=1, time_minutes=10),
        ),
        ExperimentPreset(
            schema_version=1,
            preset_id="fast-regression",
            description="Linear regression baseline with bounded local resources.",
            family="linear",
            primary_metric="rmse",
            resources=PresetResources(memory_gb=2, threads=1, time_minutes=10),
        ),
        ExperimentPreset(
            schema_version=1,
            preset_id="ooc-sgd-classification",
            description="Binary SGD training over verified shards, one thread.",
            model="sgd_classifier",
            family="linear",
            training_mode="out_of_core",
            primary_metric="roc_auc",
            resources=PresetResources(memory_gb=2, threads=1, time_minutes=30),
            preprocessing=PresetPreprocessing(numeric_impute_strategy="mean"),
        ),
        ExperimentPreset(
            schema_version=1,
            preset_id="ooc-sgd-regression",
            description="SGD regression over verified shards, one thread.",
            model="sgd_regressor",
            family="linear",
            training_mode="out_of_core",
            primary_metric="rmse",
            resources=PresetResources(memory_gb=2, threads=1, time_minutes=30),
            preprocessing=PresetPreprocessing(numeric_impute_strategy="mean"),
        ),
        ExperimentPreset(
            schema_version=1,
            preset_id="ooc-sgd-bounded-search",
            description="Small bounded successive-halving search over OOC SGD.",
            model="sgd_classifier",
            family="linear",
            training_mode="out_of_core",
            primary_metric="roc_auc",
            resources=PresetResources(memory_gb=2, threads=1, time_minutes=45),
            preprocessing=PresetPreprocessing(numeric_impute_strategy="mean"),
            search=PresetSearch(max_candidates=4, max_rounds=3),
        ),
    ]
    return {preset.preset_id: preset for preset in values}


def load_experiment_preset(path: str | Path) -> ExperimentPreset:
    """Load a bounded YAML preset with safe parsing and duplicate rejection."""
    source = Path(path).expanduser()
    raw = source.read_bytes()
    if len(raw) > MAX_PRESET_BYTES:
        raise ValueError(f"preset exceeds {MAX_PRESET_BYTES} bytes")
    for event in yaml.parse(raw):
        if isinstance(event, yaml.events.AliasEvent):
            raise ValueError("YAML aliases are not supported in experiment presets")
    node = yaml.compose(raw, Loader=yaml.SafeLoader)
    if node is None:
        raise ValueError("preset YAML is empty")
    _reject_duplicate_keys(node)
    value = yaml.safe_load(raw)
    if not isinstance(value, dict):
        raise ValueError("preset must be a YAML mapping")
    try:
        return ExperimentPreset.model_validate(value).validate_semantics()
    except ValidationError as exc:
        raise ValueError(f"invalid experiment preset: {exc}") from exc


def resolve_experiment_preset(value: str) -> tuple[ExperimentPreset, str | None]:
    """Resolve a built-in experiment preset or a custom YAML file."""
    builtins = builtin_experiment_presets()
    if value in builtins:
        return builtins[value], None
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(f"unknown experiment preset {value!r}")
    return load_experiment_preset(path), str(path.resolve())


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


def _contains_environment_expression(value: Any) -> bool:
    if isinstance(value, str):
        return "${" in value
    if isinstance(value, dict):
        return any(
            _contains_environment_expression(key)
            or _contains_environment_expression(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_environment_expression(item) for item in value)
    return False

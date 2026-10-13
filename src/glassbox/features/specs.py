"""Strict, versioned specifications for explicit feature transformations."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

OperationType = Literal[
    "log1p",
    "signed_log1p",
    "standard_scale",
    "robust_scale",
    "minmax_scale",
    "clip",
    "quantile_clip",
    "fixed_bins",
    "quantile_bins",
    "one_hot",
    "frequency",
    "rare_group",
    "ordinal",
    "hashing",
    "datetime_parts",
    "missing_indicator",
]

_PARAMS: dict[str, set[str]] = {
    "log1p": set(),
    "signed_log1p": set(),
    "standard_scale": set(),
    "robust_scale": set(),
    "minmax_scale": set(),
    "clip": {"lower", "upper"},
    "quantile_clip": {"lower_quantile", "upper_quantile"},
    "fixed_bins": {"edges", "out_of_range"},
    "quantile_bins": {"n_bins", "out_of_range"},
    "one_hot": {"handle_unknown", "max_categories", "sparse"},
    "frequency": {"unknown_value", "missing_value"},
    "rare_group": {"min_frequency", "token", "handle_unknown"},
    "ordinal": {"categories", "unknown_value", "missing_value"},
    "hashing": {"n_features", "seed", "alternate_sign"},
    "datetime_parts": {"parts", "format", "timezone", "invalid_policy"},
    "missing_indicator": {"output_name"},
}


class TransformOperation(BaseModel):
    """One narrowly specified transformation; parameters are type-checked by family."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    operation_id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
    type: OperationType
    sources: list[str] = Field(min_length=1, max_length=1)
    output: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    recommendation_id: str | None = None

    @field_validator("sources")
    @classmethod
    def unique_source(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("operation source columns must be unique")
        return value

    @model_validator(mode="after")
    def validate_parameters(self) -> TransformOperation:
        unknown = set(self.params) - _PARAMS[self.type]
        if unknown:
            raise ValueError(f"unknown parameters for {self.type}: {sorted(unknown)}")
        p = self.params

        def validate_json(value: Any) -> None:
            if value is None or isinstance(value, (str, bool, int)):
                return
            if isinstance(value, float):
                if not math.isfinite(value):
                    raise ValueError("transformation parameters must be finite")
                return
            if isinstance(value, list):
                for item in value:
                    validate_json(item)
                return
            if isinstance(value, dict):
                for item in value.values():
                    validate_json(item)
                return
            raise ValueError("transformation parameters must contain JSON values")

        validate_json(p)
        if "out_of_range" in p and p["out_of_range"] not in {
            "clip",
            "extend",
            "error",
        }:
            raise ValueError("out_of_range must be clip, extend, or error")
        if self.type == "clip":
            low, high = p.get("lower"), p.get("upper")
            if low is None and high is None:
                raise ValueError("clip requires lower and/or upper")
            if low is not None and high is not None and low > high:
                raise ValueError("clip lower must not exceed upper")
        if self.type == "quantile_clip":
            low, high = p.get("lower_quantile", 0.01), p.get("upper_quantile", 0.99)
            if not (0 <= low < high <= 1):
                raise ValueError("clip quantiles must satisfy 0 <= lower < upper <= 1")
        if self.type == "fixed_bins":
            edges = p.get("edges")
            if (
                not isinstance(edges, list)
                or len(edges) < 2
                or any(a >= b for a, b in zip(edges, edges[1:], strict=False))
            ):
                raise ValueError(
                    "fixed_bins requires at least two strictly increasing edges"
                )
        if self.type == "quantile_bins" and not 2 <= p.get("n_bins", 0) <= 1000:
            raise ValueError("quantile_bins n_bins must be between 2 and 1000")
        if self.type == "one_hot" and not 1 <= p.get("max_categories", 100) <= 10000:
            raise ValueError("one_hot max_categories must be between 1 and 10000")
        if self.type == "one_hot" and p.get("handle_unknown", "ignore") not in {
            "ignore",
            "error",
        }:
            raise ValueError("one_hot handle_unknown must be ignore or error")
        if self.type == "rare_group" and p.get("min_frequency", 2) < 1:
            raise ValueError("rare_group min_frequency must be positive")
        if self.type == "ordinal":
            cats = p.get("categories")
            if (
                not isinstance(cats, list)
                or not cats
                or len(cats) != len(set(map(str, cats)))
            ):
                raise ValueError("ordinal requires an explicit unique categories list")
        if self.type == "hashing" and not 1 <= p.get("n_features", 0) <= 10000:
            raise ValueError("hashing n_features must be between 1 and 10000")
        if self.type == "datetime_parts":
            allowed = {
                "year",
                "month",
                "day",
                "day_of_week",
                "hour",
                "weekend",
                "month_sin",
                "month_cos",
                "hour_sin",
                "hour_cos",
            }
            parts = p.get("parts", [])
            if not parts or set(parts) - allowed:
                raise ValueError("datetime_parts requires supported, non-empty parts")
            if p.get("timezone", "preserve") not in {"preserve", "utc", "naive"}:
                raise ValueError("datetime timezone must be preserve, utc, or naive")
            if p.get("invalid_policy", "coerce") not in {"coerce", "raise"}:
                raise ValueError("datetime invalid_policy must be coerce or raise")
        return self


class TransformSpec(BaseModel):
    """Immutable execution plan, independent of advisory discovery records."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    operations: list[TransformOperation] = Field(max_length=1000)
    target: str | None = None
    excluded_columns: list[str] = Field(default_factory=list)
    known_leakage: dict[str, list[str]] = Field(default_factory=dict)
    dataset_fingerprint: str | None = None
    schema_fingerprint: str | None = None
    split_identity: str | None = None
    max_output_features: int = Field(default=5000, ge=1, le=100000)
    max_categories: int = Field(default=10000, ge=1, le=100000)
    max_state_bytes: int = Field(
        default=16 * 1024 * 1024, ge=1024, le=256 * 1024 * 1024
    )

    @model_validator(mode="after")
    def unique_ids_outputs(self) -> TransformSpec:
        ids = [op.operation_id for op in self.operations]
        outputs = [op.output for op in self.operations if op.output is not None]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate operation_id")
        if len(outputs) != len(set(outputs)):
            raise ValueError("duplicate output name")
        if len(self.excluded_columns) != len(set(self.excluded_columns)):
            raise ValueError("duplicate excluded column")
        return self

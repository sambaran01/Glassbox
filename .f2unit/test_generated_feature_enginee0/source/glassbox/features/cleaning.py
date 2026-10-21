"""Strict train-fitted, row-preserving cleaning policies."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ColumnCleaningPolicy(BaseModel):
    """Explicit cleaning policy for one predictor column."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    column: str = Field(min_length=1, max_length=512)
    kind: Literal["numeric", "categorical", "datetime"]
    imputation: Literal[
        "none",
        "numeric_constant",
        "numeric_mean",
        "numeric_median",
        "categorical_constant",
        "categorical_most_frequent",
    ] = "none"
    value: Any = None
    invalid: Literal["reject", "as_missing", "constant"] = "reject"
    infinity: Literal["reject", "as_missing", "constant"] = "reject"
    lower: float | None = None
    upper: float | None = None
    out_of_bounds: Literal["reject", "as_missing", "constant", "clip"] = "reject"
    nullable: bool = True
    datetime_format: str | None = Field(default=None, max_length=128)

    @field_validator("value")
    @classmethod
    def json_value(cls, value: Any) -> Any:
        try:
            json.dumps(value, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("cleaning value must be finite JSON data") from exc
        return value

    @model_validator(mode="after")
    def valid_policy(self) -> ColumnCleaningPolicy:
        if self.lower is not None and not math.isfinite(self.lower):
            raise ValueError("lower bound must be finite")
        if self.upper is not None and not math.isfinite(self.upper):
            raise ValueError("upper bound must be finite")
        if (
            self.lower is not None
            and self.upper is not None
            and self.lower > self.upper
        ):
            raise ValueError("lower bound must not exceed upper bound")
        if self.kind != "numeric" and any(
            value is not None for value in (self.lower, self.upper)
        ):
            raise ValueError("numeric bounds require kind=numeric")
        numeric_imputations = {
            "numeric_constant",
            "numeric_mean",
            "numeric_median",
        }
        categorical_imputations = {
            "categorical_constant",
            "categorical_most_frequent",
        }
        if self.imputation in numeric_imputations and self.kind != "numeric":
            raise ValueError("numeric imputation requires kind=numeric")
        if self.imputation in categorical_imputations and self.kind != "categorical":
            raise ValueError("categorical imputation requires kind=categorical")
        if self.imputation in {"numeric_constant", "categorical_constant"}:
            if self.value is None:
                raise ValueError("constant imputation requires an explicit value")
        elif self.value is not None and self.invalid != "constant":
            raise ValueError("value is only valid for constant replacement policies")
        if (
            self.invalid == "constant"
            or self.infinity == "constant"
            or self.out_of_bounds == "constant"
        ):
            if self.value is None:
                raise ValueError("constant replacement requires an explicit value")
        if self.kind == "numeric" and self.value is not None:
            try:
                if not math.isfinite(float(self.value)):
                    raise ValueError("numeric cleaning values must be finite")
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "numeric cleaning values must be finite numbers"
                ) from exc
        if self.kind == "datetime" and self.imputation != "none":
            raise ValueError(
                "datetime imputation is not supported; use nullable policy"
            )
        if self.out_of_bounds != "reject" and self.lower is None and self.upper is None:
            raise ValueError("out_of_bounds policy requires at least one bound")
        return self


class CleaningConfig(BaseModel):
    """Versioned, explicit cleaning specification; no row-changing operations."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    columns: list[ColumnCleaningPolicy] = Field(min_length=1, max_length=1000)
    max_state_bytes: int = Field(default=4 * 1024 * 1024, ge=1024, le=64 * 1024**2)

    @model_validator(mode="after")
    def unique_columns(self) -> CleaningConfig:
        names = [policy.column for policy in self.columns]
        if len(names) != len(set(names)):
            raise ValueError("cleaning column policies must be unique")
        return self

    @property
    def identity(self) -> str:
        return hashlib.sha256(_canonical(self.model_dump(mode="json"))).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def validate_cleaning_config(
    value: object,
    *,
    columns: list[str],
    target: str,
    excluded_columns: list[str],
) -> CleaningConfig:
    """Validate predictor-only policies against a frozen input schema."""
    config = CleaningConfig.model_validate(value)
    sources = {policy.column for policy in config.columns}
    unknown = sorted(sources - set(columns))
    if unknown:
        raise ValueError(f"cleaning refers to unknown columns: {unknown}")
    if target in sources:
        raise ValueError(
            "target cleaning must be configured separately from predictors"
        )
    excluded = sorted(sources & set(excluded_columns))
    if excluded:
        raise ValueError(f"cleaning refers to excluded columns: {excluded}")
    return config


class CleaningPipeline:
    """Learn approved imputation statistics on train and freeze transform state.

    This implementation preserves all rows and their order. Duplicate removal,
    parsing by guessing, and implicit type conversion are deliberately absent.
    """

    def __init__(
        self, config: CleaningConfig, *, max_working_bytes: int | None = None
    ) -> None:
        self._config_json = _canonical(config.model_dump(mode="json")).decode()
        self._state: dict[str, Any] | None = None
        self.max_working_bytes = max_working_bytes

    @property
    def config(self) -> CleaningConfig:
        return CleaningConfig.model_validate(json.loads(self._config_json))

    @property
    def fitted(self) -> bool:
        return self._state is not None

    @property
    def state_identity(self) -> str:
        self._require_fitted()
        return hashlib.sha256(
            _canonical({"config": json.loads(self._config_json), "state": self._state})
        ).hexdigest()

    def fit(self, train: pd.DataFrame) -> CleaningPipeline:
        if self.fitted:
            raise RuntimeError("cleaning pipeline is already fitted")
        if train.empty:
            raise ValueError("cannot fit cleaning on an empty training partition")
        self._validate_columns(train)
        self._guard_frame(train)
        state: dict[str, Any] = {"schema_version": 1, "columns": {}}
        for policy in self.config.columns:
            series = train[policy.column]
            learned: Any = None
            if (
                policy.imputation == "numeric_mean"
                or policy.imputation == "numeric_median"
            ):
                values = self._numeric(series, policy)
                finite = values[np.isfinite(values)]
                if finite.size == 0:
                    raise ValueError(
                        f"{policy.column}: all-null training data needs "
                        "constant imputation"
                    )
                learned = (
                    float(np.mean(finite, dtype=np.float64))
                    if policy.imputation == "numeric_mean"
                    else float(np.median(finite))
                )
            elif policy.imputation == "numeric_constant":
                learned = float(policy.value)
                if not math.isfinite(learned):
                    raise ValueError(
                        f"{policy.column}: imputation value must be finite"
                    )
            elif policy.imputation == "categorical_constant":
                learned = str(policy.value)
            elif policy.imputation == "categorical_most_frequent":
                category_values = series.dropna().astype(str)
                if category_values.empty:
                    raise ValueError(
                        f"{policy.column}: all-null training data needs "
                        "constant imputation"
                    )
                counts = category_values.value_counts(dropna=False)
                maximum = int(counts.max())
                learned = sorted(str(item) for item in counts[counts == maximum].index)[
                    0
                ]
            state["columns"][policy.column] = {"imputation_value": learned}
        serialized = _canonical(state)
        if len(serialized) > self.config.max_state_bytes:
            raise ValueError("fitted cleaning state exceeds max_state_bytes")
        self._state = state
        return self

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        self._require_fitted()
        self._validate_columns(frame)
        self._guard_frame(frame)
        output = frame.copy(deep=False)
        for policy in self.config.columns:
            source = frame[policy.column]
            if policy.kind == "numeric":
                values = self._numeric(source, policy)
                if policy.lower is not None or policy.upper is not None:
                    outside = np.zeros(values.shape, dtype=bool)
                    if policy.lower is not None:
                        outside |= values < policy.lower
                    if policy.upper is not None:
                        outside |= values > policy.upper
                    if outside.any():
                        if policy.out_of_bounds == "reject":
                            raise ValueError(
                                f"{policy.column}: values exceed approved bounds"
                            )
                        if policy.out_of_bounds == "as_missing":
                            values[outside] = np.nan
                        elif policy.out_of_bounds == "constant":
                            values[outside] = float(policy.value)
                        else:
                            values = np.clip(
                                values,
                                policy.lower if policy.lower is not None else -np.inf,
                                policy.upper if policy.upper is not None else np.inf,
                            )
                values = self._fill_missing(values, policy)
                output[policy.column] = values
            elif policy.kind == "categorical":
                category_values = source.astype("string")
                invalid = category_values.isna()
                if (
                    invalid.any()
                    and not policy.nullable
                    and policy.imputation == "none"
                ):
                    raise ValueError(f"{policy.column}: unexpected null values")
                replacement = self._imputation_value(policy)
                if replacement is not None:
                    category_values = category_values.fillna(str(replacement))
                output[policy.column] = category_values
            else:
                if (
                    not pd.api.types.is_datetime64_any_dtype(source.dtype)
                    and policy.datetime_format is None
                ):
                    raise ValueError(
                        f"{policy.column}: string datetime cleaning requires an "
                        "explicit datetime_format"
                    )
                parsed = pd.to_datetime(
                    source,
                    format=policy.datetime_format,
                    errors="coerce" if policy.invalid == "as_missing" else "raise",
                    # An explicit %z format declares that source values carry
                    # offsets. Normalize those instants to UTC so mixed offsets
                    # across DST transitions remain one stable datetime dtype.
                    # Formats without %z remain naive; no local timezone is
                    # inferred or applied.
                    utc=(
                        policy.datetime_format is not None
                        and "%z" in policy.datetime_format
                    ),
                )
                invalid = source.notna() & parsed.isna()
                if invalid.any() and policy.invalid == "reject":
                    raise ValueError(f"{policy.column}: invalid datetime values")
                if parsed.isna().any() and not policy.nullable:
                    raise ValueError(
                        f"{policy.column}: unexpected null datetime values"
                    )
                output[policy.column] = parsed
        return output

    def state_document(self) -> dict[str, Any]:
        self._require_fitted()
        assert self._state is not None
        payload = {
            "schema_version": 1,
            "config": json.loads(self._config_json),
            "state": self._state,
            "state_identity": self.state_identity,
        }
        payload["integrity_sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
        if len(_canonical(payload)) > self.config.max_state_bytes:
            raise ValueError("fitted cleaning document exceeds max_state_bytes")
        return payload

    @classmethod
    def from_state_document(cls, document: dict[str, Any]) -> CleaningPipeline:
        if document.get("schema_version") != 1:
            raise ValueError("unsupported cleaning state schema")
        payload = dict(document)
        integrity = payload.pop("integrity_sha256", None)
        if (
            not isinstance(integrity, str)
            or hashlib.sha256(_canonical(payload)).hexdigest() != integrity
        ):
            raise ValueError("cleaning state integrity check failed")
        config = CleaningConfig.model_validate(document["config"])
        pipeline = cls(config)
        state = document.get("state")
        if not isinstance(state, dict) or state.get("schema_version") != 1:
            raise ValueError("invalid fitted cleaning state")
        expected_names = {policy.column for policy in config.columns}
        if set(state.get("columns", {})) != expected_names:
            raise ValueError("fitted cleaning state columns differ from config")
        pipeline._state = state
        if pipeline.state_identity != document.get("state_identity"):
            raise ValueError("fitted cleaning state identity mismatch")
        return pipeline

    def _numeric(
        self, series: pd.Series, policy: ColumnCleaningPolicy
    ) -> np.ndarray[Any, Any]:
        converted = pd.to_numeric(series, errors="coerce")
        invalid = series.notna() & converted.isna()
        values = converted.to_numpy(dtype=np.float64, na_value=np.nan, copy=True)
        if invalid.any():
            if policy.invalid == "reject":
                raise ValueError(f"{policy.column}: invalid numeric values")
            if policy.invalid == "constant":
                values[invalid.to_numpy()] = float(policy.value)
        infinite = np.isinf(values)
        if infinite.any():
            if policy.infinity == "reject":
                raise ValueError(f"{policy.column}: infinite numeric values")
            if policy.infinity == "as_missing":
                values[infinite] = np.nan
            else:
                values[infinite] = float(policy.value)
        if (
            np.isnan(values).any()
            and not policy.nullable
            and policy.imputation == "none"
        ):
            raise ValueError(f"{policy.column}: unexpected null values")
        return values

    def _fill_missing(
        self, values: np.ndarray[Any, Any], policy: ColumnCleaningPolicy
    ) -> np.ndarray[Any, Any]:
        if not np.isnan(values).any():
            return values
        if not policy.nullable and policy.imputation == "none":
            raise ValueError(f"{policy.column}: unexpected null values")
        replacement = self._imputation_value(policy)
        if replacement is not None:
            values[np.isnan(values)] = float(replacement)
        return values

    def _imputation_value(self, policy: ColumnCleaningPolicy) -> Any:
        if policy.imputation == "none":
            return None
        if policy.imputation in {"numeric_constant", "categorical_constant"}:
            return policy.value if policy.kind == "categorical" else float(policy.value)
        assert self._state is not None
        return self._state["columns"][policy.column]["imputation_value"]

    def _validate_columns(self, frame: pd.DataFrame) -> None:
        required = {policy.column for policy in self.config.columns}
        missing = sorted(required - set(frame.columns))
        if missing:
            raise ValueError(f"cleaning input is missing columns: {missing}")

    def _guard_frame(self, frame: pd.DataFrame) -> None:
        if self.max_working_bytes is None:
            return
        input_bytes = int(frame.memory_usage(index=True, deep=True).sum())
        estimated_output = (
            input_bytes + len(frame) * max(1, len(self.config.columns)) * 8
        )
        if estimated_output > self.max_working_bytes:
            raise MemoryError(
                f"cleaning estimate {estimated_output} bytes exceeds configured "
                f"working limit {self.max_working_bytes} bytes"
            )

    def _require_fitted(self) -> None:
        if self._state is None:
            raise RuntimeError("CleaningPipeline.fit(train) must precede transform")

"""Deterministic, ordered column-role classification rules."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from glassbox.core.errors import InvalidColumnError, InvalidConfigError
from glassbox.engine.protocol import DataEngine
from glassbox.engine.types import DatasetRef
from glassbox.profiling.models import (
    ColumnClassification,
    ColumnProfile,
    ColumnRole,
    DatasetProfile,
)

IDENTIFIER_TOKENS = ("id", "_id", "uuid", "guid", "key", "index", "pk")
CODE_TOKENS = ("code", "_code", "category_code")
BOOLEAN_PAIRS = (
    {"0", "1"},
    {"true", "false"},
    {"yes", "no"},
    {"y", "n"},
    {"t", "f"},
)


class ClassifierConfig(BaseModel):
    """Frozen thresholds used by the column classifier."""

    model_config = ConfigDict(frozen=True)

    identifier_unique_ratio: float = Field(default=0.99, ge=0, le=1)
    near_constant_share: float = Field(default=0.995, ge=0, le=1)
    near_constant_sample_share: float = Field(default=0.99, ge=0, le=1)
    high_cardinality_min_distinct: int = Field(default=1000, ge=1)
    text_average_length: float = Field(default=30.0, gt=0)
    low_integer_distinct: int = Field(default=20, ge=1)
    date_parse_ratio: float = Field(default=0.95, ge=0, le=1)
    review_confidence: float = Field(default=0.7, ge=0, le=1)
    date_sample_values: int = Field(default=10_000, ge=1, le=10_000)
    large_dataset_rows: int = Field(default=200_000, ge=1)
    large_dataset_sample_rows: int = Field(default=200_000, ge=1)


def _is_numeric(dtype: str) -> bool:
    return dtype.upper().startswith(
        (
            "TINYINT",
            "SMALLINT",
            "INTEGER",
            "BIGINT",
            "HUGEINT",
            "UTINYINT",
            "USMALLINT",
            "UINTEGER",
            "UBIGINT",
            "FLOAT",
            "DOUBLE",
            "REAL",
            "DECIMAL",
        )
    )


def _is_integer(dtype: str) -> bool:
    return dtype.upper().startswith(
        (
            "TINYINT",
            "SMALLINT",
            "INTEGER",
            "BIGINT",
            "HUGEINT",
            "UTINYINT",
            "USMALLINT",
            "UINTEGER",
            "UBIGINT",
        )
    )


def _is_string(dtype: str) -> bool:
    return dtype.upper().startswith(("VARCHAR", "CHAR", "TEXT", "STRING"))


def _is_datetime(dtype: str) -> bool:
    upper = dtype.upper()
    return upper == "DATE" or upper.startswith(("TIMESTAMP", "TIME"))


def _name_matches(name: str, tokens: tuple[str, ...]) -> bool:
    lower = name.lower()
    parts = re.split(r"[^a-z0-9]+", lower)
    normalized_tokens = {token.strip("_") for token in tokens}
    return any(token in parts for token in normalized_tokens)


def _string_value(value: object) -> str:
    return str(value).lower().strip()


def _known_boolean_pair(values: set[str]) -> bool:
    return len(values) == 2 and any(values == pair for pair in BOOLEAN_PAIRS)


def _parse_date_ratio(values: list[str], maximum: int) -> tuple[int, float]:
    selected = values[:maximum]
    if not selected:
        return 0, 0.0
    parsed = 0
    for value in selected:
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            parsed += 1
        except ValueError:
            try:
                date.fromisoformat(value[:10])
                parsed += 1
            except ValueError:
                continue
    return len(selected), parsed / len(selected)


def _sample_share(values: list[object]) -> float:
    non_null = [value for value in values if value is not None]
    if not non_null:
        return 0.0
    return Counter(non_null).most_common(1)[0][1] / len(non_null)


def _classify_one(
    item: ColumnProfile,
    dataset: DatasetProfile,
    config: ClassifierConfig,
    target: str | None,
    sampled_values: list[object],
    engine: DataEngine | None,
    dataset_ref: DatasetRef | None,
) -> ColumnClassification:
    name, dtype = item.name, item.dtype
    upper = dtype.upper()
    reasons: list[str] = []
    evidence: dict[str, Any] = {
        "dtype": dtype,
        "distinct_count": item.distinct_count,
        "distinct_is_exact": item.distinct_is_exact,
        "unique_ratio": item.unique_ratio,
    }
    candidates: list[tuple[ColumnRole, float, str, bool]] = []

    all_null = dataset.rows > 0 and item.null_count == dataset.rows
    numeric_constant = (
        _is_numeric(dtype) and item.min is not None and item.min == item.max
    )
    exactly_one = item.distinct_count == 1
    if all_null or exactly_one or numeric_constant:
        candidates.append(
            (
                ColumnRole.CONSTANT,
                1.0,
                "All values are null or one distinct value remains",
                True,
            )
        )

    if target == name:
        candidates.append(
            (ColumnRole.TARGET, 0.99, "Explicitly selected target column", False)
        )

    observed = {_string_value(value) for value in sampled_values if value is not None}
    if upper == "BOOLEAN" or _known_boolean_pair(observed):
        candidates.append(
            (
                ColumnRole.BOOLEAN,
                0.98,
                "Boolean dtype or known two-value boolean pair",
                False,
            )
        )

    sampled_share = _sample_share(sampled_values)
    exact_share: float | None = None
    non_null_rows = dataset.rows - (item.null_count or 0)
    profile_top_share = (
        item.top_values[0].count / non_null_rows
        if item.top_values and non_null_rows
        else None
    )
    if not sampled_values and profile_top_share is not None:
        sampled_share = profile_top_share
    near_candidate = sampled_share >= config.near_constant_sample_share
    if near_candidate:
        if profile_top_share is not None:
            exact_share = profile_top_share
        elif engine is not None and dataset_ref is not None:
            exact_share = engine.top_value_share(dataset_ref, name)
        else:
            exact_share = sampled_share
        if exact_share >= config.near_constant_share:
            candidates.append(
                (
                    ColumnRole.NEAR_CONSTANT,
                    0.99,
                    "Most common value reaches the near-constant threshold",
                    True,
                )
            )
    evidence["top_value_share_sample"] = sampled_share
    evidence["top_value_share_exact"] = exact_share
    if near_candidate:
        evidence["top_value_sample_rows"] = len(sampled_values)

    parsed_count = 0
    parse_ratio = 0.0
    if _is_datetime(dtype):
        candidates.append(
            (ColumnRole.DATETIME, 0.98, "Native date or timestamp logical type", False)
        )
    elif _is_string(dtype):
        sample_text = [str(value) for value in sampled_values if value is not None]
        parsed_count, parse_ratio = _parse_date_ratio(
            sample_text, config.date_sample_values
        )
        evidence["date_parse_sample_size"] = parsed_count
        evidence["date_parse_ratio"] = parse_ratio
        if parsed_count and parse_ratio >= config.date_parse_ratio:
            candidates.append(
                (
                    ColumnRole.DATETIME,
                    0.95,
                    "At least the configured fraction of sampled strings "
                    "parse as dates",
                    False,
                )
            )

    if _is_integer(dtype) or _is_string(dtype):
        unique_ratio = item.unique_ratio or 0.0
        name_signal = _name_matches(name, IDENTIFIER_TOKENS)
        sequential = False
        if _is_integer(dtype) and item.min is not None and item.max is not None:
            try:
                cardinality = max(int(item.distinct_count or 0), 1)
                width = int(item.max) - int(item.min) + 1
                sequential = abs(width - cardinality) / cardinality <= 0.01
            except (TypeError, ValueError, OverflowError):
                sequential = False
        if unique_ratio >= config.identifier_unique_ratio and (
            _is_string(dtype) or name_signal or sequential
        ):
            candidates.append(
                (
                    ColumnRole.IDENTIFIER,
                    0.99,
                    "Exact uniqueness ratio and identifier evidence",
                    True,
                )
            )
            evidence.update(
                {"name_pattern": name_signal, "sequential_values": sequential}
            )

    if _is_string(dtype):
        text_sample = [str(value) for value in sampled_values if value is not None]
        whitespace_share = (
            sum(any(char.isspace() for char in value) for value in text_sample)
            / len(text_sample)
            if text_sample
            else 0.0
        )
        evidence["whitespace_share"] = whitespace_share
        if (
            (item.avg_length or 0) > config.text_average_length
            or whitespace_share > 0.5
        ) and (item.unique_ratio or 0) > 0.5:
            candidates.append(
                (
                    ColumnRole.TEXT,
                    0.9,
                    "Text-like strings are not supported as model features yet",
                    True,
                )
            )

    distinct = item.distinct_count or 0
    code_signal = _name_matches(name, CODE_TOKENS)
    if distinct > config.high_cardinality_min_distinct and (
        _is_string(dtype)
        or (
            _is_integer(dtype)
            and (_name_matches(name, IDENTIFIER_TOKENS) or code_signal)
        )
    ):
        candidates.append(
            (
                ColumnRole.HIGH_CARDINALITY,
                0.85,
                "Categorical column has more than the configured distinct-value limit",
                False,
            )
        )
        evidence["code_name_pattern"] = code_signal

    if _is_string(dtype) and distinct <= config.high_cardinality_min_distinct:
        candidates.append(
            (
                ColumnRole.CATEGORICAL,
                0.9,
                "String column is within the low-cardinality limit",
                False,
            )
        )
    if _is_numeric(dtype):
        low_integer = _is_integer(dtype) and distinct < config.low_integer_distinct
        candidates.append(
            (
                ColumnRole.NUMERICAL,
                0.6 if low_integer else 0.9,
                "Integer has few distinct values; categorical use may be appropriate"
                if low_integer
                else "Numeric logical type",
                False,
            )
        )
        if low_integer:
            # Preserve NUMERICAL as the default type but explicitly surface the
            # categorical alternative to the reviewer.
            evidence["low_integer_cardinality"] = True

    if not candidates:
        candidates.append(
            (ColumnRole.UNKNOWN, 0.4, "Unsupported or unrecognized logical type", True)
        )
    role, confidence, reason, exclude = candidates[0]
    alternatives = [candidate[0].value for candidate in candidates[1:2]]
    if _is_integer(dtype) and distinct < config.low_integer_distinct:
        alternatives = [ColumnRole.CATEGORICAL.value]
    reasons.append(reason)
    warnings: list[str] = []
    if role == ColumnRole.TARGET and (item.null_pct or 0) > 0.05:
        warnings.append("Target has more than 5% null values")
        reasons.append(warnings[0])
    return ColumnClassification(
        name=name,
        role=role,
        confidence=confidence,
        reasons=reasons,
        evidence=evidence,
        alternatives=alternatives,
        recommend_exclude=exclude,
        needs_review=confidence < config.review_confidence,
        warnings=warnings,
    )


def classify_columns(
    profile: DatasetProfile,
    config: ClassifierConfig,
    target: str | None = None,
    overrides: dict[str, str] | None = None,
    engine: DataEngine | None = None,
    dataset_ref: DatasetRef | None = None,
) -> list[ColumnClassification]:
    """Classify columns using ordered, evidence-producing rules."""
    items = {item.name: item for item in profile.column_profiles}
    if target is not None and target not in items:
        raise InvalidColumnError(f"Unknown target column: {target}")
    requested = overrides or {}
    unknown = set(requested) - set(items)
    if unknown:
        raise InvalidColumnError(f"Unknown override column: {sorted(unknown)[0]}")
    roles: dict[str, ColumnRole] = {}
    for name, raw_role in requested.items():
        try:
            roles[name] = ColumnRole(raw_role.upper())
        except ValueError as exc:
            raise InvalidConfigError(
                f"Invalid override role for {name}: {raw_role}"
            ) from exc

    sampled: dict[str, list[object]] = {
        item.name: list(item.sample_values) for item in profile.column_profiles
    }
    if engine is not None and dataset_ref is not None and profile.rows:
        if profile.rows > config.large_dataset_rows:
            fraction = min(1.0, config.large_dataset_sample_rows / profile.rows)
        else:
            fraction = 1.0
        sample = engine.sample(dataset_ref, fraction, seed=42)
        sampled = {
            name: sample.column(name).to_pylist() for name in sample.column_names
        }

    classifications: list[ColumnClassification] = []
    for item in profile.column_profiles:
        result = _classify_one(
            item,
            profile,
            config,
            target,
            sampled.get(item.name, []),
            engine,
            dataset_ref,
        )
        if item.name in roles:
            selected = roles[item.name]
            result = result.model_copy(
                update={
                    "role": selected,
                    "confidence": 1.0,
                    "reasons": [f"User override selected role {selected.value}"],
                    "alternatives": [result.role.value],
                    "recommend_exclude": selected
                    in {
                        ColumnRole.IDENTIFIER,
                        ColumnRole.CONSTANT,
                        ColumnRole.NEAR_CONSTANT,
                        ColumnRole.TEXT,
                    },
                    "needs_review": False,
                    "overridden": True,
                    "override_reason": (
                        "Role supplied through the user override mapping"
                    ),
                    "previous_role": result.role.value,
                    "previous_reasons": result.reasons,
                    "previous_confidence": result.confidence,
                    "evidence": {
                        **result.evidence,
                        "overridden_from": result.role.value,
                    },
                }
            )
        classifications.append(result)
    return classifications

"""Deterministic, ordered column-role classification rules."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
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
from glassbox.profiling.timing import StageTiming, measure_stage
from glassbox.storage.protocol import DatasetStorage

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


DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%SZ",
    "%b-%Y",
    "%B-%Y",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%Y%m%d",
    "%b %d, %Y",
)


def _detect_date_format(
    values: list[str], maximum: int, minimum_coverage: float = 0.95
) -> dict[str, Any]:
    selected = values[:maximum]
    if not selected:
        return {
            "date_parse_sample_size": 0,
            "date_parse_ratio": 0.0,
            "datetime_format": None,
            "date_format_ambiguous": False,
        }
    coverage: dict[str, float] = {}
    for date_format in DATE_FORMATS:
        parsed = 0
        for value in selected:
            try:
                datetime.strptime(value.strip(), date_format)
                parsed += 1
            except ValueError:
                continue
        coverage[date_format] = parsed / len(selected)
    passing = [fmt for fmt in DATE_FORMATS if coverage[fmt] >= minimum_coverage]
    ambiguous = False
    chosen: str | None = None
    month_day = {"%m/%d/%Y", "%d/%m/%Y"}
    passing_ambiguous = [fmt for fmt in passing if fmt in month_day]
    if len(passing_ambiguous) == 2:
        disambiguates = any(_one_slash_format(value) is not None for value in selected)
        if not disambiguates:
            ambiguous = True
        else:
            chosen = max(
                passing_ambiguous,
                key=lambda fmt: (coverage[fmt], -DATE_FORMATS.index(fmt)),
            )
    elif passing:
        chosen = max(passing, key=lambda fmt: (coverage[fmt], -DATE_FORMATS.index(fmt)))
    return {
        "date_parse_sample_size": len(selected),
        "date_parse_ratio": (
            coverage[chosen] if chosen is not None else max(coverage.values())
        ),
        "datetime_format": chosen,
        "date_format_ambiguous": ambiguous,
        "date_format_coverage": coverage,
    }


def _one_slash_format(value: str) -> str | None:
    try:
        datetime.strptime(value.strip(), "%m/%d/%Y")
        month_day = True
    except ValueError:
        month_day = False
    try:
        datetime.strptime(value.strip(), "%d/%m/%Y")
        day_month = True
    except ValueError:
        day_month = False
    if month_day != day_month:
        return "%m/%d/%Y" if month_day else "%d/%m/%Y"
    return None


def _sample_share(values: list[object]) -> float:
    non_null = [value for value in values if value is not None]
    if not non_null:
        return 0.0
    return Counter(non_null).most_common(1)[0][1] / len(non_null)


def _arrow_sample_share(column: pa.Array | pa.ChunkedArray) -> float:
    """Compute an exact sample mode share without Python per-row objects."""
    non_null = pc.drop_null(column)
    if len(non_null) == 0:
        return 0.0
    try:
        counts = pc.value_counts(non_null).field("counts")
        return float(pc.max(counts).as_py()) / len(non_null)
    except (pa.ArrowInvalid, pa.ArrowNotImplementedError, TypeError):
        try:
            return _sample_share(non_null.to_pylist())
        except TypeError:
            return 0.0


def _classify_one(
    item: ColumnProfile,
    dataset: DatasetProfile,
    config: ClassifierConfig,
    target: str | None,
    sampled_values: list[object],
    engine: DataEngine | None,
    dataset_ref: DatasetRef | None,
    sampled_share: float | None = None,
    sampled_row_count: int = 0,
    date_parse_evidence: dict[str, Any] | None = None,
    whitespace_share_evidence: float | None = None,
    exact_top_share: float | None = None,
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

    boolean_values = (
        [value.value for value in item.top_values]
        if item.top_values
        else sampled_values
    )
    if not boolean_values and item.distinct_is_exact and item.distinct_count == 2:
        boolean_values = [item.min, item.max]
    observed = {_string_value(value) for value in boolean_values if value is not None}
    if upper == "BOOLEAN" or _known_boolean_pair(observed):
        candidates.append(
            (
                ColumnRole.BOOLEAN,
                0.98,
                "Boolean dtype or known two-value boolean pair",
                False,
            )
        )

    share = (
        sampled_share if sampled_share is not None else _sample_share(sampled_values)
    )
    exact_share: float | None = None
    non_null_rows = dataset.rows - (item.null_count or 0)
    profile_top_share = (
        item.top_values[0].count / non_null_rows
        if item.top_values and non_null_rows
        else None
    )
    if sampled_share is None and not sampled_values and profile_top_share is not None:
        share = profile_top_share
    near_candidate = share >= config.near_constant_sample_share
    if near_candidate:
        if exact_top_share is not None:
            exact_share = exact_top_share
        elif profile_top_share is not None:
            exact_share = profile_top_share
        elif engine is not None and dataset_ref is not None:
            exact_share = engine.top_value_share(dataset_ref, name)
        else:
            exact_share = share
        if exact_share >= config.near_constant_share:
            candidates.append(
                (
                    ColumnRole.NEAR_CONSTANT,
                    0.99,
                    "Most common value reaches the near-constant threshold",
                    True,
                )
            )
    evidence["top_value_share_sample"] = share
    evidence["top_value_share_exact"] = exact_share
    if near_candidate:
        evidence["top_value_sample_rows"] = (
            sampled_row_count if sampled_share is not None else len(sampled_values)
        )

    parsed_count = 0
    parse_ratio = 0.0
    date_format_ambiguous = False
    if _is_datetime(dtype):
        candidates.append(
            (ColumnRole.DATETIME, 0.98, "Native date or timestamp logical type", False)
        )
    elif _is_string(dtype):
        sample_text = [str(value) for value in sampled_values if value is not None]
        date_info = date_parse_evidence or _detect_date_format(
            sample_text, config.date_sample_values, config.date_parse_ratio
        )
        parsed_count = int(date_info["date_parse_sample_size"])
        parse_ratio = float(date_info["date_parse_ratio"])
        date_format_ambiguous = bool(date_info["date_format_ambiguous"])
        is_date_candidate = (
            parse_ratio >= config.date_parse_ratio and parsed_count > 0
        ) or date_format_ambiguous
        evidence["date_parse_sample_size"] = parsed_count
        evidence["date_parse_ratio"] = parse_ratio
        if is_date_candidate:
            evidence["datetime_format"] = date_info["datetime_format"]
            evidence["date_format_ambiguous"] = date_format_ambiguous
            if date_info.get("date_format_coverage"):
                evidence["date_format_coverage"] = date_info["date_format_coverage"]
            if date_format_ambiguous:
                evidence["date_format_alternatives"] = [
                    "%m/%d/%Y",
                    "%d/%m/%Y",
                ]
        if (
            parsed_count
            and parse_ratio >= config.date_parse_ratio
            and not date_info["date_format_ambiguous"]
        ):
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
        whitespace_share = whitespace_share_evidence
        if whitespace_share is None:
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

    if date_format_ambiguous:
        candidates.append(
            (
                ColumnRole.DATETIME,
                0.69,
                "Date values match both day/month formats without a "
                "disambiguating sample",
                False,
            )
        )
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
        needs_review=confidence < config.review_confidence
        or bool(evidence.get("date_format_ambiguous")),
        warnings=warnings,
    )


def classify_columns(
    profile: DatasetProfile,
    config: ClassifierConfig,
    target: str | None = None,
    overrides: dict[str, str] | None = None,
    engine: DataEngine | None = None,
    dataset_ref: DatasetRef | None = None,
    *,
    storage: DatasetStorage | None = None,
    timings: dict[str, StageTiming] | None = None,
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

    result_profiler_hash = hashlib.sha256(b"classifier-results-v1").hexdigest()
    result_signature = json.dumps(
        {
            "classifier": config.model_dump(mode="json"),
            "profiler_version": profile.profiler_version,
            "schema_hash": profile.schema_hash,
            "column_profiles": [
                item.model_dump(mode="json") for item in profile.column_profiles
            ],
            "target": target,
            "overrides": sorted(requested.items()),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    result_config_hash = hashlib.sha256(result_signature.encode()).hexdigest()
    cache_timings = timings if timings is not None else {}
    with measure_stage(cache_timings, "classification_result_cache_read"):
        cached_result = (
            storage.get_profile_cache(
                profile.dataset_hash, result_profiler_hash, result_config_hash
            )
            if storage is not None and profile.rows > 20_000
            else None
        )
    if cached_result is not None:
        return [
            ColumnClassification.model_validate(item)
            for item in json.loads(cached_result)
        ]

    sampled: dict[str, list[object]] = {
        item.name: list(item.sample_values) for item in profile.column_profiles
    }
    sampled_shares: dict[str, float] = {}
    sampled_rows = 0
    string_evidence: dict[str, dict[str, Any]] = {}
    # v1 sampling entries predate date_format_ambiguous and cannot be read by
    # the current classifier evidence path.
    cache_profiler_hash = hashlib.sha256(b"classifier-sampling-v2").hexdigest()
    cache_config = json.dumps(
        {
            "classifier": config.model_dump(mode="json"),
            "columns": [(item.name, item.dtype) for item in profile.column_profiles],
            "profiler_version": profile.profiler_version,
            "schema_hash": profile.schema_hash,
            "target": target,
            "overrides": sorted(requested.items()),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    cache_config_hash = hashlib.sha256(cache_config.encode()).hexdigest()
    sampler_timings = timings if timings is not None else {}
    with measure_stage(sampler_timings, "classifier_cache_read"):
        cached_sampling = (
            storage.get_profile_cache(
                profile.dataset_hash, cache_profiler_hash, cache_config_hash
            )
            if storage is not None and profile.rows > 20_000
            else None
        )
    cached_data: dict[str, Any] = (
        json.loads(cached_sampling) if cached_sampling is not None else {}
    )
    exact_shares: dict[str, float] = {
        str(name): float(value)
        for name, value in cached_data.get("exact_shares", {}).items()
    }
    if engine is not None and dataset_ref is not None and profile.rows:
        if profile.rows > config.large_dataset_rows:
            fraction = min(1.0, config.large_dataset_sample_rows / profile.rows)
        else:
            fraction = 1.0
        if profile.rows <= 20_000:
            sample = engine.sample(dataset_ref, fraction, seed=42)
            sampled = {
                name: sample.column(name).to_pylist() for name in sample.column_names
            }
            sampled_rows = sample.num_rows
        elif cached_sampling is not None:
            sampled_rows = int(cached_data["sampled_rows"])
            sampled_shares = {
                str(name): float(value)
                for name, value in cached_data["sampled_shares"].items()
            }
            string_evidence = cached_data["string_evidence"]
        else:
            with measure_stage(sampler_timings, "classifier_sample_mode_shares"):
                sample = engine.sample(dataset_ref, fraction, seed=42)
                sampled_rows = sample.num_rows
                sampled_shares = {
                    item.name: _arrow_sample_share(sample.column(item.name))
                    for item in profile.column_profiles
                }
            string_columns = [
                item.name for item in profile.column_profiles if _is_string(item.dtype)
            ]
            if string_columns:
                with measure_stage(sampler_timings, "datetime_parsing_and_text_scan"):
                    for name in string_columns:
                        values = sample.column(name).to_pylist()
                        non_null = [str(value) for value in values if value is not None]
                        parsed_date_info = _detect_date_format(
                            non_null, config.date_sample_values, config.date_parse_ratio
                        )
                        whitespace_share = (
                            sum(
                                any(char.isspace() for char in value)
                                for value in non_null
                            )
                            / len(non_null)
                            if non_null
                            else 0.0
                        )
                        string_evidence[name] = {
                            **parsed_date_info,
                            "whitespace_share": whitespace_share,
                        }
                        del values, non_null
            del sample

    classifications: list[ColumnClassification] = []
    for item in profile.column_profiles:
        sampled_values = sampled.get(item.name, [])
        date_info: dict[str, Any] | None = None
        whitespace_info: float | None = None
        if item.name in string_evidence:
            evidence = string_evidence[item.name]
            date_info = evidence
            whitespace_info = float(evidence["whitespace_share"])
        result = _classify_one(
            item,
            profile,
            config,
            target,
            sampled_values,
            engine,
            dataset_ref,
            sampled_shares.get(item.name),
            sampled_rows,
            date_info,
            whitespace_info,
            exact_shares.get(item.name),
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
        del sampled_values
    if storage is not None and profile.rows > 20_000 and cached_sampling is None:
        exact_shares = {
            item.name: float(item.evidence["top_value_share_exact"])
            for item in classifications
            if item.evidence.get("top_value_share_exact") is not None
        }
        with measure_stage(sampler_timings, "classifier_cache_write"):
            storage.put_profile_cache(
                profile.dataset_hash,
                cache_profiler_hash,
                cache_config_hash,
                json.dumps(
                    {
                        "sampled_rows": sampled_rows,
                        "sampled_shares": sampled_shares,
                        "string_evidence": string_evidence,
                        "exact_shares": exact_shares,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            )
    if storage is not None and profile.rows > 20_000:
        with measure_stage(cache_timings, "classification_result_cache_write"):
            storage.put_profile_cache(
                profile.dataset_hash,
                result_profiler_hash,
                result_config_hash,
                json.dumps(
                    [item.model_dump(mode="json") for item in classifications],
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            )
    return classifications

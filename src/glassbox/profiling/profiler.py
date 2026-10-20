"""Batched, failure-isolated dataset profiling on the DataEngine interface."""

from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import GlassboxError
from glassbox.engine.protocol import DataEngine
from glassbox.engine.types import AggSpec, DatasetRef, DuplicateCount
from glassbox.ledger.ledger import Ledger, LedgerDraft
from glassbox.profiling.models import (
    AnalysisStatus,
    ColumnProfile,
    DatasetProfile,
    DuplicateSummary,
    MissingnessSummary,
    ValueCount,
)
from glassbox.profiling.timing import StageTiming, measure_stage
from glassbox.storage.protocol import DatasetStorage

QUANTILES = (0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99)
SKEWNESS_DECIMAL_PLACES = 14
NUMERIC_PREFIXES = (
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
STRING_PREFIXES = ("VARCHAR", "CHAR", "TEXT", "STRING")
INTEGER_PREFIXES = (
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


class ProfilerConfig(BaseModel):
    """Profiler settings; aggregate batches default to twenty columns."""

    model_config = ConfigDict(frozen=True)

    batch_columns: int = Field(default=20, ge=1, le=100)
    sample_rows: int = Field(default=1000, ge=1, le=100_000)
    sample_seed: int = 42
    profiler_version: str = "3"


def _logical_group(dtype: str) -> str:
    upper = dtype.upper()
    if upper.startswith(NUMERIC_PREFIXES):
        return "numeric"
    if upper.startswith(STRING_PREFIXES):
        return "string"
    if upper in {"BOOLEAN", "DATE"} or upper.startswith(("TIMESTAMP", "TIME")):
        return "simple"
    return "other"


def _finite_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        result = float(str(value))
    except ValueError:
        return None
    return result if math.isfinite(result) else None


def _canonical_skewness(value: object) -> float | None:
    """Normalize DuckDB's platform-sensitive last-bit skewness variation."""
    result = _finite_float(value)
    if result is None:
        return None
    return round(result, SKEWNESS_DECIMAL_PLACES)


def _integer(value: object) -> int:
    try:
        return int(str(value)) if value is not None else 0
    except ValueError:
        return 0


def _table_rows(table: Any) -> list[dict[str, object]]:
    return cast(list[dict[str, object]], table.to_pylist())


def _column_values(table: Any, name: str) -> list[object]:
    return cast(list[object], table.column(name).to_pylist())


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _hash_schema(schema: list[tuple[str, str]]) -> str:
    payload = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _identity_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _memory_width(dtype: str, avg_length: float | None) -> float:
    upper = dtype.upper()
    if upper.startswith("BOOLEAN"):
        return 1
    if upper.startswith(("TINYINT", "UTINYINT")):
        return 1
    if upper.startswith(("SMALLINT", "USMALLINT")):
        return 2
    if upper.startswith(("INTEGER", "UINTEGER", "FLOAT", "REAL", "DATE")):
        return 4
    if upper.startswith(("DECIMAL", "HUGEINT", "UHUGEINT")):
        return 16
    if upper.startswith(STRING_PREFIXES):
        return (avg_length or 0.0) + 8.0
    return 8


def _batch_specs(
    column: str, dtype: str, index: int
) -> tuple[list[AggSpec], dict[str, str]]:
    group = _logical_group(dtype)
    metrics = ["nulls", "distinct", "count"]
    if group in {"numeric", "simple", "string"}:
        metrics.extend(["min", "max"])
    if group == "numeric":
        metrics.extend(["mean", "std", "skew", "kurt", "zeros", "negatives"])
        metrics.extend(f"q{q:g}" for q in QUANTILES)
    if group == "string":
        metrics.extend(["min_length", "max_length", "avg_length"])
    aliases = {metric: f"c{index}_{metric.replace('.', '_')}" for metric in metrics}
    distinct_func = (
        "approx_count_distinct"
        if dtype.upper().startswith(("FLOAT", "DOUBLE", "REAL", "DECIMAL"))
        else "count_distinct"
    )
    specs = [
        AggSpec(func="count_nulls", column=column, alias=aliases["nulls"]),
        AggSpec(func=distinct_func, column=column, alias=aliases["distinct"]),
        AggSpec(func="count", column=column, alias=aliases["count"]),
    ]
    for metric, func in (("min", "min"), ("max", "max")):
        if metric in aliases:
            specs.append(AggSpec(func=func, column=column, alias=aliases[metric]))
    if group == "numeric":
        specs.extend(
            [
                AggSpec(func="mean", column=column, alias=aliases["mean"]),
                AggSpec(func="stddev", column=column, alias=aliases["std"]),
                AggSpec(func="skewness", column=column, alias=aliases["skew"]),
                AggSpec(func="kurtosis", column=column, alias=aliases["kurt"]),
                AggSpec(func="count_zeros", column=column, alias=aliases["zeros"]),
                AggSpec(
                    func="count_negatives", column=column, alias=aliases["negatives"]
                ),
                *[
                    AggSpec(
                        func="approx_quantile",
                        column=column,
                        alias=aliases[f"q{q:g}"],
                        params={"q": q},
                    )
                    for q in QUANTILES
                ],
            ]
        )
    if group == "string":
        specs.extend(
            AggSpec(func=func, column=column, alias=aliases[metric])
            for metric, func in (
                ("min_length", "min_length"),
                ("max_length", "max_length"),
                ("avg_length", "avg_length"),
            )
        )
    return specs, aliases


def _profile_from_row(
    name: str,
    dtype: str,
    row: dict[str, object],
    aliases: dict[str, str],
    total_rows: int,
    sample_values: list[str],
    timings: dict[str, StageTiming] | None = None,
) -> ColumnProfile:
    def value(metric: str) -> object:
        return row.get(aliases[metric])

    if timings is None:
        null_count = _integer(value("nulls"))
        non_null = _integer(value("count"))
        distinct_count = min(_integer(value("distinct")), non_null)
        null_pct = null_count / total_rows if total_rows else 0.0
    else:
        with measure_stage(timings, "distinct_counts"):
            null_count = _integer(value("nulls"))
            non_null = _integer(value("count"))
            # Approximate sketches can overshoot the number of observations.
            distinct_count = min(_integer(value("distinct")), non_null)
            null_pct = null_count / total_rows if total_rows else 0.0
    metrics: dict[str, object] = {
        "name": name,
        "dtype": dtype,
        "null_count": null_count,
        "null_pct": null_pct,
        "distinct_count": distinct_count,
        "distinct_is_exact": not dtype.upper().startswith(
            ("FLOAT", "DOUBLE", "REAL", "DECIMAL")
        ),
        "unique_ratio": distinct_count / non_null if non_null else 0.0,
        "min": value("min") if "min" in aliases else None,
        "max": value("max") if "max" in aliases else None,
        "sample_values": sample_values,
    }
    if "mean" in aliases:
        metrics.update(
            {
                "mean": _finite_float(value("mean")),
                "std": _finite_float(value("std")),
                "skewness": _canonical_skewness(value("skew")),
                "kurtosis": _finite_float(value("kurt")),
                "zeros_pct": _integer(value("zeros")) / non_null if non_null else 0.0,
                "negatives_pct": _integer(value("negatives")) / non_null
                if non_null
                else 0.0,
            }
        )
        if timings is None:
            metrics["quantiles"] = {
                f"{q:g}": _finite_float(value(f"q{q:g}")) for q in QUANTILES
            }
        else:
            with measure_stage(timings, "quantiles"):
                metrics["quantiles"] = {
                    f"{q:g}": _finite_float(value(f"q{q:g}")) for q in QUANTILES
                }
    if "avg_length" in aliases:
        metrics.update(
            {
                "min_length": _integer(value("min_length")),
                "max_length": _integer(value("max_length")),
                "avg_length": _finite_float(value("avg_length")),
            }
        )
    return TypeAdapter(ColumnProfile).validate_python(metrics)


def _sample_text(values: list[object]) -> list[str]:
    output: list[str] = []
    for value in values:
        if value is None:
            continue
        text = str(value)
        output.append(text[:100])
        if len(output) == 5:
            break
    return output


def _record_findings(ledger: Ledger, profile: DatasetProfile) -> None:
    drafts: list[LedgerDraft] = [
        {
            "stage": "profiling",
            "subject": "full_row_duplicates",
            "decision": f"duplicate_rows={profile.duplicates.full_row_duplicates}",
            "reasons": ["Exact duplicate row count across all columns"],
            "evidence": {
                "duplicate_rows": profile.duplicates.full_row_duplicates,
                "rows": profile.rows,
            },
        }
    ]
    failed_columns = [
        item.name
        for item in profile.column_profiles
        if item.status == AnalysisStatus.FAILED
    ]
    if failed_columns:
        drafts.append(
            {
                "stage": "profiling",
                "subject": "failed_columns",
                "decision": "columns_failed",
                "reasons": ["One or more columns failed after isolated retries"],
                "evidence": {"columns": failed_columns},
                "confidence": 1.0,
            }
        )
    high_missing = [
        item.name for item in profile.column_profiles if (item.null_pct or 0) > 0.5
    ]
    if high_missing:
        drafts.append(
            {
                "stage": "profiling",
                "subject": "high_missingness",
                "decision": "columns_over_50_percent_null",
                "reasons": ["More than half of observed rows are null"],
                "evidence": {"columns": high_missing},
            }
        )
    ledger.record_many(drafts)


def profile_dataset(
    engine: DataEngine,
    dataset_ref: DatasetRef,
    ledger: Ledger,
    config: ProfilerConfig,
    budget: ResourceBudget,
    *,
    storage: DatasetStorage | None = None,
    dataset_hash: str | None = None,
    schema_hash: str | None = None,
    force: bool = False,
) -> DatasetProfile:
    """Profile a Parquet file in bounded batches, optionally using cached stats."""
    del budget  # limits are enforced by the explicitly configured engine.
    started = time.perf_counter()
    timings: dict[str, StageTiming] = {}
    identity = dataset_hash or _hash_file(dataset_ref.path)
    profiler_hash = _identity_hash(config.profiler_version)
    config_json = config.model_dump_json()
    config_hash = hashlib.sha256(config_json.encode()).hexdigest()
    with measure_stage(timings, "cache_read"):
        cached = (
            storage.get_profile_cache(identity, profiler_hash, config_hash)
            if storage is not None and not force
            else None
        )
    if cached is not None:
        profile = DatasetProfile.model_validate_json(cached)
        result = profile.model_copy(
            update={
                "seconds": time.perf_counter() - started,
                "timings": timings,
                "analysis_status": {
                    **profile.analysis_status,
                    "aggregates": AnalysisStatus.SKIPPED,
                    "cache": AnalysisStatus.SUCCESS,
                },
            }
        )
        with measure_stage(timings, "ledger_writing"):
            _record_findings(ledger, result)
        result = result.model_copy(update={"timings": timings})
        return result

    with measure_stage(timings, "schema"):
        schema = engine.schema(dataset_ref)
    schema_identity = schema_hash or _hash_schema(schema)
    with measure_stage(timings, "row_count"):
        rows = engine.row_count(dataset_ref)
    sample_fraction = min(1.0, config.sample_rows / max(rows, 1))
    with measure_stage(timings, "sample"):
        sample = engine.sample(dataset_ref, sample_fraction, config.sample_seed)
        samples = {
            name: _sample_text(_column_values(sample, name)) for name, _ in schema
        }
    columns_by_group: dict[str, list[tuple[str, str]]] = {}
    for name, dtype in schema:
        columns_by_group.setdefault(_logical_group(dtype), []).append((name, dtype))

    profiles: dict[str, ColumnProfile] = {}
    failed_columns: list[str] = []
    aggregation_status = AnalysisStatus.SUCCESS
    for group_name, grouped in columns_by_group.items():
        for start in range(0, len(grouped), config.batch_columns):
            batch_number = start // config.batch_columns + 1
            batch = grouped[start : start + config.batch_columns]
            specs: list[AggSpec] = []
            aliases: dict[str, dict[str, str]] = {}
            for index, (name, dtype) in enumerate(batch):
                column_specs, column_aliases = _batch_specs(name, dtype, index)
                specs.extend(column_specs)
                aliases[name] = column_aliases
            try:
                with measure_stage(
                    timings, f"aggregate_batch_{group_name}_{batch_number}"
                ):
                    row = _table_rows(engine.aggregate(dataset_ref, specs))[0]
                for name, dtype in batch:
                    profiles[name] = _profile_from_row(
                        name,
                        dtype,
                        row,
                        aliases[name],
                        rows,
                        samples[name],
                        timings,
                    )
            except GlassboxError as batch_error:
                aggregation_status = AnalysisStatus.WARNING
                for name, dtype in batch:
                    single_specs, single_aliases = _batch_specs(name, dtype, 0)
                    try:
                        with measure_stage(timings, f"aggregate_fallback_{name}"):
                            single_row = _table_rows(
                                engine.aggregate(dataset_ref, single_specs)
                            )[0]
                        profiles[name] = _profile_from_row(
                            name,
                            dtype,
                            single_row,
                            single_aliases,
                            rows,
                            samples[name],
                            timings,
                        )
                    except GlassboxError as column_error:
                        failed_columns.append(name)
                        profiles[name] = ColumnProfile(
                            name=name,
                            dtype=dtype,
                            status=AnalysisStatus.FAILED,
                            failure_reason=str(column_error) or str(batch_error),
                            sample_values=samples[name],
                        )

    for name, _dtype in schema:
        column_profile = profiles[name]
        if column_profile.status == AnalysisStatus.FAILED:
            continue
        if (
            column_profile.distinct_count is not None
            and column_profile.distinct_count <= 1000
        ):
            try:
                with measure_stage(timings, "top_values"):
                    top = engine.top_values(dataset_ref, name, 10)
                    profiles[name] = column_profile.model_copy(
                        update={
                            "top_values": TypeAdapter(list[ValueCount]).validate_python(
                                _table_rows(top)
                            )
                        }
                    )
            except GlassboxError as error:
                aggregation_status = AnalysisStatus.WARNING
                profiles[name] = column_profile.model_copy(
                    update={
                        "status": AnalysisStatus.WARNING,
                        "failure_reason": f"top_values failed: {error}",
                    }
                )

    with measure_stage(timings, "duplicates"):
        has_unique_complete_column = any(
            item.status != AnalysisStatus.FAILED
            and item.distinct_is_exact
            and item.null_count == 0
            and item.distinct_count == rows
            for item in profiles.values()
        )
        duplicate_count = (
            DuplicateCount(total_rows=rows, distinct_rows=rows, duplicate_rows=0)
            if has_unique_complete_column
            else engine.duplicate_row_count(dataset_ref)
        )
    column_profiles = [profiles[name] for name, _ in schema]
    with_nulls = [item for item in column_profiles if (item.null_count or 0) > 0]
    worst = sorted(with_nulls, key=lambda item: item.null_pct or 0, reverse=True)[:10]
    memory_bytes = int(
        rows
        * sum(_memory_width(dtype, profiles[name].avg_length) for name, dtype in schema)
    )
    profile = DatasetProfile(
        profiler_version=config.profiler_version,
        dataset_hash=identity,
        schema_hash=schema_identity,
        rows=rows,
        columns=len(schema),
        file_size_bytes=dataset_ref.path.stat().st_size,
        estimated_memory_bytes=memory_bytes,
        missingness=MissingnessSummary(
            columns_with_nulls=len(with_nulls),
            worst_columns=[item.name for item in worst],
            total_null_cells=sum(item.null_count or 0 for item in column_profiles),
        ),
        duplicates=DuplicateSummary(
            full_row_duplicates=duplicate_count.duplicate_rows,
            full_row_duplicate_fraction=duplicate_count.duplicate_rows / max(rows, 1),
        ),
        column_profiles=column_profiles,
        seconds=time.perf_counter() - started,
        timings=timings,
        analysis_status={
            "profile": AnalysisStatus.WARNING if rows == 0 else AnalysisStatus.SUCCESS,
            "aggregates": aggregation_status,
            "duplicates": AnalysisStatus.SUCCESS,
            "cache": AnalysisStatus.SKIPPED,
        },
    )
    with measure_stage(timings, "ledger_writing"):
        _record_findings(ledger, profile)
    profile = profile.model_copy(update={"timings": timings})
    if storage is not None:
        with measure_stage(timings, "cache_write"):
            storage.put_profile_cache(
                identity, profiler_hash, config_hash, profile.model_dump_json(indent=2)
            )
        profile = profile.model_copy(update={"timings": timings})
    return profile

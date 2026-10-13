"""Bounded datetime summaries using classifier-recorded parse formats."""

import time
from datetime import UTC, date, datetime
from typing import Any

from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.models import (
    AnalysisResult,
    AnalysisStatus,
    Finding,
    Severity,
)
from glassbox.eda.planner import AnalyzerPlan
from glassbox.profiling.models import ColumnRole


class DatetimeAnalyzer:
    name = "datetime"
    version = "2"
    requires = ("profile", "classification")
    roles = (ColumnRole.DATETIME.value,)

    def estimate(self, context: AnalysisContext) -> Estimate:
        columns = sum(
            item.role == ColumnRole.DATETIME for item in context.classification
        )
        sample_rows = min(
            context.profile.rows,
            int(context.config.get("datetime_sample_rows", 200_000)),
        )
        sampled = sample_rows * max(columns, 1)
        mode = "EXACT" if context.profile.rows <= sample_rows else "SAMPLED"
        # The 2026-10-13 advanced EDA matrix measured 2.628s at 100K rows
        # and 5.301s at 2M rows (1-3 datetime columns). The old 0.5s fixed
        # overhead plus 0.5s/M sampled cells materially under-estimated the
        # DuckDB sample read and Python timestamp aggregation. Saturate after
        # 1M rows because the sample itself is capped at 200K rows.
        rows_millions = min(context.profile.rows, 1_000_000) / 1_000_000
        calibrated_seconds = 2.5 + 2.9 * rows_millions
        return Estimate(
            mode,
            max(calibrated_seconds, 0.5 + sampled / 2_000_000),
            384 * 1024**2 + sampled * 48,
            columns,
            "deterministic sample; full row set when it fits the sample ceiling",
        )

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        started = time.perf_counter()
        profiles = {item.name: item for item in context.profile.column_profiles}
        classifications = {item.name: item for item in context.classification}
        result: dict[str, dict[str, Any]] = {}
        findings: list[Finding] = []
        skipped = dict(plan.skipped)
        names = list(plan.columns)
        if names:
            sample_rows = min(
                200_000,
                max(1, int(context.config.get("datetime_sample_rows", 200_000))),
            )
            fraction = min(1.0, sample_rows / max(context.profile.rows, 1))
            table = context.engine.sample_columns(
                context.dataset_ref,
                fraction,
                int(context.config.get("analysis_seed", 42)),
                names,
                context.target,
            )
            for name in names:
                if time.monotonic() >= context.deadline:
                    skipped.update(
                        {
                            column: "analysis deadline reached"
                            for column in names
                            if column not in result
                        }
                    )
                    break
                profile = profiles[name]
                values = table.column(name).to_pylist()
                evidence = classifications[name].evidence
                formats = (
                    []
                    if evidence.get("date_format_ambiguous")
                    else sorted((evidence.get("date_format_coverage") or {}).keys())
                )
                parsed, invalid = [], 0
                for value in values:
                    if value is None:
                        continue
                    try:
                        parsed.append(_parse(value, formats))
                    except (TypeError, ValueError, OverflowError):
                        invalid += 1
                non_null = len(parsed) + invalid
                normalized = [_utc(value) for value in parsed]
                years: dict[str, int] = {}
                months: dict[str, int] = {}
                weekdays: dict[str, int] = {}
                buckets: dict[str, int] = {}
                for value in normalized:
                    years[str(value.year)] = years.get(str(value.year), 0) + 1
                    months[f"{value.month:02d}"] = (
                        months.get(f"{value.month:02d}", 0) + 1
                    )
                    weekdays[value.strftime("%A")] = (
                        weekdays.get(value.strftime("%A"), 0) + 1
                    )
                    key = value.strftime("%Y-%m")
                    buckets[key] = buckets.get(key, 0) + 1
                bucket_granularity = "month"
                if len(buckets) > 120:
                    buckets = {}
                    bucket_granularity = "year"
                    for value in normalized:
                        key = value.strftime("%Y")
                        buckets[key] = buckets.get(key, 0) + 1
                if len(buckets) > 120:
                    ranked_buckets = sorted(
                        buckets.items(), key=lambda pair: (-pair[1], pair[0])
                    )
                    omitted = sum(count for _, count in ranked_buckets[120:])
                    buckets = dict(ranked_buckets[:120])
                    if omitted:
                        buckets["OTHER"] = omitted
                    buckets = dict(sorted(buckets.items()))
                ordered = sorted(normalized)
                sample_n = len(values)
                native_datetime = profile.dtype.upper().startswith(
                    ("DATE", "TIMESTAMP", "TIME")
                )
                valid_count = (
                    max(context.profile.rows - (profile.null_count or 0), 0)
                    if native_datetime
                    else len(parsed)
                )
                min_value = ordered[0].isoformat() if ordered else None
                max_value = ordered[-1].isoformat() if ordered else None
                span_seconds = (
                    (ordered[-1] - ordered[0]).total_seconds()
                    if len(ordered) > 1
                    else 0.0
                    if ordered
                    else None
                )
                if (
                    native_datetime
                    and profile.min is not None
                    and profile.max is not None
                ):
                    try:
                        exact_min = _utc(_parse(profile.min, []))
                        exact_max = _utc(_parse(profile.max, []))
                        min_value = exact_min.isoformat()
                        max_value = exact_max.isoformat()
                        span_seconds = (exact_max - exact_min).total_seconds()
                    except (TypeError, ValueError, OverflowError):
                        pass
                result[name] = {
                    "dtype": profile.dtype,
                    "sample_rows": sample_n,
                    "null_count_sample": sample_n - non_null,
                    "null_count": profile.null_count,
                    "null_pct": profile.null_pct,
                    "null_pct_sample": (sample_n - non_null) / max(sample_n, 1),
                    "valid_count": valid_count,
                    "valid_count_sample": len(parsed),
                    "invalid_count_sample": invalid,
                    "invalid_count_is_approximate": (
                        not native_datetime and context.profile.rows > sample_n
                    ),
                    "validity_is_approximate": (
                        not native_datetime and context.profile.rows > sample_n
                    ),
                    "min": min_value,
                    "max": max_value,
                    "span_seconds": span_seconds,
                    "year_distribution": _sorted_dict(years),
                    "month_distribution": _sorted_dict(months),
                    "weekday_distribution": _sorted_dict(weekdays),
                    "monthly_buckets": _sorted_dict(buckets),
                    "time_bucket_granularity": bucket_granularity,
                    "duplicate_timestamp_frequency_sample": len(normalized)
                    - len(set(normalized)),
                    "constant": bool(profile.distinct_count == 1),
                    "timezone_policy": (
                        "aware timestamps normalized to UTC; naive timestamps "
                        "remain timezone-naive"
                    ),
                    "parse_formats": formats,
                    "ambiguous_format": bool(
                        evidence.get("date_format_ambiguous", False)
                    ),
                }
                if evidence.get("date_format_ambiguous"):
                    findings.append(
                        Finding(
                            severity=Severity.WARNING,
                            code="ambiguous_datetime_format",
                            message=(
                                f"{name} matches multiple date formats; values "
                                "were not parsed without unambiguous evidence."
                            ),
                            columns=[name],
                            evidence={
                                "formats": formats,
                                "sample_rows": sample_n,
                                "confidence": classifications[name].confidence,
                                "requires_user_approval": True,
                            },
                            recommendation=(
                                "Review the source format and explicitly resolve "
                                "ambiguity before conversion."
                            ),
                        )
                    )
                if invalid and not formats:
                    skipped[name] = (
                        "no unambiguous recorded date format; string parsing "
                        "unsupported"
                    )
                future_after = context.config.get("datetime_future_after")
                old_before = context.config.get("datetime_old_before")
                if future_after or old_before:
                    future_boundary = _configured_datetime(future_after)
                    old_boundary = _configured_datetime(old_before)
                    invalid_boundary = (future_after and future_boundary is None) or (
                        old_before and old_boundary is None
                    )
                    if invalid_boundary:
                        skipped[name] = (
                            "configured datetime boundary is not ISO date/time"
                        )
                        findings.append(
                            Finding(
                                severity=Severity.WARNING,
                                code="invalid_datetime_boundary_config",
                                message=(
                                    f"A configured reference boundary for {name} "
                                    "could not be parsed."
                                ),
                                columns=[name],
                                evidence={
                                    "future_after": str(future_after),
                                    "old_before": str(old_before),
                                    "confidence": 1.0,
                                    "requires_user_approval": True,
                                },
                                recommendation=(
                                    "Provide a valid ISO 8601 date or timestamp "
                                    "boundary."
                                ),
                            )
                        )
                    comparable_future = [
                        value
                        for value in normalized
                        if future_boundary is not None
                        and (value.tzinfo is None) == (future_boundary.tzinfo is None)
                    ]
                    comparable_old = [
                        value
                        for value in normalized
                        if old_boundary is not None
                        and (value.tzinfo is None) == (old_boundary.tzinfo is None)
                    ]
                    future_count = (
                        sum(value > future_boundary for value in comparable_future)
                        if future_boundary
                        else 0
                    )
                    old_count = (
                        sum(value < old_boundary for value in comparable_old)
                        if old_boundary
                        else 0
                    )
                    incomparable = max(
                        len(normalized) - len(comparable_future)
                        if future_boundary
                        else 0,
                        len(normalized) - len(comparable_old) if old_boundary else 0,
                    )
                    result[name]["future_date_count_sample"] = future_count
                    result[name]["implausibly_old_date_count_sample"] = old_count
                    result[name]["date_boundary_sample_rows"] = len(normalized)
                    result[name]["timezone_incomparable_boundary_count"] = incomparable
                    if future_count or old_count:
                        findings.append(
                            Finding(
                                severity=Severity.WARNING,
                                code="suspicious_datetime_boundaries",
                                message=(
                                    f"{name} contains values outside configured "
                                    "reference boundaries."
                                ),
                                columns=[name],
                                evidence={
                                    "future_count_sample": future_count,
                                    "old_count_sample": old_count,
                                    "future_after": str(future_after),
                                    "old_before": str(old_before),
                                    "sample_rows": len(normalized),
                                    "confidence": classifications[name].confidence,
                                    "requires_user_approval": True,
                                },
                                recommendation=(
                                    "Review the configured reference period and "
                                    "source semantics; no values were changed."
                                ),
                            )
                        )
        return AnalysisResult(
            analyzer=self.name,
            version=self.version,
            status=AnalysisStatus.WARNING
            if skipped or findings
            else AnalysisStatus.SUCCESS,
            mode=plan.mode,
            columns=result,
            findings=findings,
            timings={"wall_seconds": time.perf_counter() - started},
            columns_analyzed=len(result),
            columns_skipped=skipped,
        )


def _parse(value: Any, formats: list[str]) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if formats:
        error: ValueError | None = None
        for fmt in formats:
            try:
                return datetime.strptime(str(value).strip(), fmt)
            except ValueError as exc:
                error = exc
        raise error or ValueError("no recorded parse format")
    raise ValueError("string dates require recorded parse-format evidence")


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.tzinfo is not None else value


def _sorted_dict(values: dict[str, int]) -> dict[str, int]:
    return dict(sorted(values.items()))


def _configured_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _utc(value)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return _utc(parsed)

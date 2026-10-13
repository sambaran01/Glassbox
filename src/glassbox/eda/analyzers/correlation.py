"""Bounded, deterministic pairwise association summaries."""

import itertools
import math
import time
from typing import Any

import numpy as np

from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.models import (
    AnalysisResult,
    AnalysisStatus,
    Finding,
    Severity,
)
from glassbox.eda.planner import AnalyzerPlan
from glassbox.profiling.models import ColumnRole


class CorrelationAnalyzer:
    name = "correlation"
    version = "2"
    requires = ("profile", "classification")
    roles: tuple[str, ...] = ()

    def estimate(self, context: AnalysisContext) -> Estimate:
        profiles = {item.name: item for item in context.profile.column_profiles}
        max_categories = max(
            2,
            min(
                100,
                int(context.config.get("correlation_max_categories", 20)),
            ),
        )
        eligible = [
            item
            for item in context.classification
            if item.role
            in {ColumnRole.NUMERICAL, ColumnRole.CATEGORICAL, ColumnRole.BOOLEAN}
            or (
                item.role == ColumnRole.HIGH_CARDINALITY
                and _within_cardinality(
                    profiles[item.name].distinct_count, max_categories
                )
            )
        ]
        max_columns = max(
            2, min(100, int(context.config.get("correlation_max_columns", 30)))
        )
        rows = min(
            context.profile.rows,
            max(
                1,
                min(
                    200_000,
                    int(context.config.get("correlation_sample_rows", 20_000)),
                ),
            ),
        )
        selected = min(len(eligible), max_columns)
        pairs = min(
            selected * (selected - 1) // 2,
            max(1, min(1_000, int(context.config.get("correlation_max_pairs", 100)))),
        )
        cells = rows * max(selected, 1)
        mode = (
            "SKIP"
            if len(eligible) < 2
            else "EXACT"
            if context.profile.rows <= rows
            else "SAMPLED"
        )
        notes = (
            "fewer than two supported association columns"
            if len(eligible) < 2
            else (
                f"deterministic sample; {selected} selected of "
                f"{len(eligible)} eligible columns"
            )
        )
        return Estimate(
            mode,
            0.5 + rows * max(pairs, 1) / 500_000,
            384 * 1024**2 + cells * 32,
            pairs,
            notes,
        )

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        started = time.perf_counter()
        configured = context.config
        max_columns = max(
            2, min(100, int(configured.get("correlation_max_columns", 30)))
        )
        max_pairs = max(
            1, min(1_000, int(configured.get("correlation_max_pairs", 100)))
        )
        max_levels = max(
            2, min(100, int(configured.get("correlation_max_categories", 20)))
        )
        min_group = int(configured.get("correlation_min_group_size", 2))
        profiles = {item.name: item for item in context.profile.column_profiles}
        eligible = [
            item.name
            for item in context.classification
            if item.role
            in {ColumnRole.NUMERICAL, ColumnRole.CATEGORICAL, ColumnRole.BOOLEAN}
            or item.role == ColumnRole.HIGH_CARDINALITY
        ]
        eligible = sorted(eligible)
        # High-cardinality columns are included only when exact profile evidence
        # proves they fall below the configured cardinality cap.
        selected = [
            name
            for name in eligible
            if next(item.role for item in context.classification if item.name == name)
            != ColumnRole.HIGH_CARDINALITY
            or _within_cardinality(profiles[name].distinct_count, max_levels)
        ][:max_columns]
        excluded = {}
        for name in eligible:
            if name in selected:
                continue
            profile = profiles[name]
            if profile.distinct_count is None:
                excluded[name] = "exact cardinality evidence unavailable"
            elif profile.distinct_count > max_levels:
                excluded[name] = "high cardinality exceeds association limit"
            else:
                excluded[name] = "correlation column cap exceeded"
        max_rows = max(
            1, min(200_000, int(configured.get("correlation_sample_rows", 20_000)))
        )
        fraction = min(1.0, max_rows / max(context.profile.rows, 1))
        sampled = context.engine.sample_columns(
            context.dataset_ref,
            fraction,
            int(configured.get("analysis_seed", 42)),
            selected,
            context.target,
        )
        values = {name: sampled.column(name).to_pylist() for name in selected}
        roles = {item.name: item.role for item in context.classification}
        pairs = list(itertools.islice(itertools.combinations(selected, 2), max_pairs))
        associations: list[dict[str, Any]] = []
        skipped_pairs = max(0, len(selected) * (len(selected) - 1) // 2 - len(pairs))
        processed = 0
        for left, right in pairs:
            if time.monotonic() >= context.deadline:
                break
            processed += 1
            result = _associate(
                values[left],
                values[right],
                roles[left],
                roles[right],
                max_levels,
                min_group,
            )
            for metric, value, n, reason in result:
                associations.append(
                    {
                        "left": left,
                        "right": right,
                        "measure": metric,
                        "value": value,
                        "pairwise_rows": n,
                        "mode": "EXACT"
                        if sampled.num_rows == context.profile.rows
                        else "SAMPLED",
                        "note": reason,
                    }
                )
        skipped_pairs += len(pairs) - processed
        associations.sort(
            key=lambda item: (
                -abs(item["value"]) if item["value"] is not None else math.inf,
                item["left"],
                item["right"],
            )
        )
        findings: list[Finding] = []
        if skipped_pairs or excluded:
            findings.append(
                Finding(
                    severity=Severity.INFO,
                    code="association_search_bounded",
                    message=(
                        "Association analysis was limited by configured column, "
                        "pair, or category caps."
                    ),
                    columns=sorted(excluded),
                    evidence={
                        "eligible_columns": len(eligible),
                        "selected_columns": len(selected),
                        "evaluated_pairs": processed,
                        "skipped_pairs": skipped_pairs,
                        "excluded_columns": excluded,
                        "pair_cap": max_pairs,
                        "sample_rows": sampled.num_rows,
                        "confidence": 1.0,
                        "requires_user_approval": True,
                    },
                    recommendation=(
                        "Increase caps only after reviewing the cost estimate "
                        "and memory budget."
                    ),
                )
            )
        return AnalysisResult(
            analyzer=self.name,
            version=self.version,
            status=AnalysisStatus.WARNING
            if excluded or skipped_pairs
            else AnalysisStatus.SUCCESS,
            mode=plan.mode,
            columns={
                "associations": {
                    "items": associations,
                    "evaluated_pairs": processed,
                    "sample_rows": sampled.num_rows,
                    "eligible_columns": len(eligible),
                    "selected_columns": selected,
                    "skipped_pairs": skipped_pairs,
                }
            },
            findings=findings,
            timings={"wall_seconds": time.perf_counter() - started},
            columns_analyzed=len(selected),
            columns_skipped=excluded,
        )


def _associate(
    left: list[Any],
    right: list[Any],
    left_role: ColumnRole,
    right_role: ColumnRole,
    max_levels: int,
    min_group: int,
) -> list[tuple[str, float | None, int, str]]:
    is_left_num = left_role == ColumnRole.NUMERICAL
    is_right_num = right_role == ColumnRole.NUMERICAL
    pairs = [
        (a, b)
        for a, b in zip(left, right, strict=True)
        if a is not None
        and b is not None
        and (not is_left_num or _finite(a))
        and (not is_right_num or _finite(b))
    ]
    n = len(pairs)
    if n < 3:
        return [("undefined", None, n, "fewer than three pairwise observations")]
    a_values, b_values = zip(*pairs, strict=True)
    if is_left_num and is_right_num:
        a = np.asarray(a_values, dtype=np.float64)
        b = np.asarray(b_values, dtype=np.float64)
        if np.ptp(a) == 0 or np.ptp(b) == 0:
            return [
                ("pearson", None, n, "constant input; correlation undefined"),
                ("spearman", None, n, "constant input; rank correlation undefined"),
            ]
        pearson = float(np.clip(np.corrcoef(a, b)[0, 1], -1.0, 1.0))
        spearman = float(
            np.clip(np.corrcoef(_rank_average(a), _rank_average(b))[0, 1], -1.0, 1.0)
        )
        return [
            ("pearson", pearson, n, "pairwise non-null observations"),
            ("spearman", spearman, n, "average ranks used for ties"),
        ]
    if is_left_num != is_right_num:
        numeric = np.asarray(a_values if is_left_num else b_values, dtype=np.float64)
        category_values = b_values if is_left_num else a_values
        groups: dict[str, list[float]] = {}
        for label, value in zip(category_values, numeric, strict=True):
            groups.setdefault(str(label), []).append(float(value))
        if len(groups) > max_levels:
            return [
                (
                    "correlation_ratio_eta",
                    None,
                    n,
                    "category cardinality exceeds configured cap",
                )
            ]
        if any(len(group) < min_group for group in groups.values()):
            return [
                (
                    "correlation_ratio_eta",
                    None,
                    n,
                    "one or more groups are below the minimum size",
                )
            ]
        value = _eta(groups)
        return [
            (
                "correlation_ratio_eta",
                value,
                n,
                "categorical groups compared without numeric encoding",
            )
        ]
    categories_a = {str(item) for item in a_values}
    categories_b = {str(item) for item in b_values}
    if len(categories_a) > max_levels or len(categories_b) > max_levels:
        return [("cramers_v", None, n, "category cardinality exceeds configured cap")]
    return [
        (
            "cramers_v",
            _cramers_v(
                [str(item) for item in a_values], [str(item) for item in b_values]
            ),
            n,
            "bias-corrected Cramer's V",
        )
    ]


def _rank_average(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(len(values), dtype=np.float64)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and values[order[end]] == values[order[start]]:
            end += 1
        ranks[order[start:end]] = (start + 1 + end) / 2
        start = end
    return ranks


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _within_cardinality(distinct_count: int | None, cap: int) -> bool:
    return distinct_count is not None and distinct_count <= cap


def _cramers_v(left: list[str], right: list[str]) -> float | None:
    rows, cols = sorted(set(left)), sorted(set(right))
    if len(rows) < 2 or len(cols) < 2:
        return None
    row_index, col_index = (
        {value: index for index, value in enumerate(rows)},
        {value: index for index, value in enumerate(cols)},
    )
    table = np.zeros((len(rows), len(cols)), dtype=np.float64)
    for a, b in zip(left, right, strict=True):
        table[row_index[a], col_index[b]] += 1
    n = table.sum()
    expected = np.outer(table.sum(axis=1), table.sum(axis=0)) / n
    chi2 = float(np.sum((table - expected) ** 2 / expected))
    phi2 = chi2 / n
    rows_n, cols_n = table.shape
    corrected = max(0.0, phi2 - ((cols_n - 1) * (rows_n - 1)) / (n - 1))
    corrected_rows = rows_n - (rows_n - 1) ** 2 / (n - 1)
    corrected_cols = cols_n - (cols_n - 1) ** 2 / (n - 1)
    denominator = min(corrected_rows - 1, corrected_cols - 1)
    return min(1.0, math.sqrt(corrected / denominator)) if denominator > 0 else None


def _eta(groups: dict[str, list[float]]) -> float | None:
    values = [value for group in groups.values() for value in group]
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    total = sum((value - mean) ** 2 for value in values)
    if total == 0:
        return None
    between = sum(
        len(group) * (sum(group) / len(group) - mean) ** 2 for group in groups.values()
    )
    return math.sqrt(max(0.0, min(1.0, between / total)))

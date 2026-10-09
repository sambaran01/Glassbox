"""Exact/sampled numerical distribution and outlier analysis."""

import time
from typing import Any

import numpy as np

from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.cost_model import CostModel
from glassbox.eda.models import (
    AnalysisMode,
    AnalysisResult,
    AnalysisStatus,
    Finding,
    Severity,
)
from glassbox.eda.planner import AnalyzerPlan
from glassbox.profiling.models import ColumnRole


class NumericalAnalyzer:
    name = "numerical"
    version = "1"
    requires = ("profile", "classification")
    roles = (ColumnRole.NUMERICAL.value,)

    def estimate(self, context: AnalysisContext) -> Estimate:
        configured = context.config.get("cost_model")
        cost = configured if isinstance(configured, CostModel) else CostModel()
        columns = sum(
            item.role == ColumnRole.NUMERICAL for item in context.classification
        )
        batches = max(1, (columns + 19) // 20)
        cells = context.profile.rows * max(columns, 1)
        exact = (
            cost.numerical_exact_fixed_seconds
            + cells / 1_000_000 * cost.numerical_exact_seconds_per_million_cells
        )
        memory = (
            cost.process_baseline_bytes
            + batches * cost.exact_memory_per_batch_bytes
            + cells * cost.bytes_per_row_column
        )
        return Estimate(
            "STREAMING",
            exact,
            memory,
            batches * 4,
            "exact streaming stats",
        )

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        started = time.perf_counter()
        profiles = {item.name: item for item in context.profile.column_profiles}
        columns: dict[str, dict[str, Any]] = {}
        findings: list[Finding] = []
        skipped = dict(plan.skipped)
        mode = plan.mode
        fraction = min(1.0, 200_000 / max(context.profile.rows, 1))
        sampled = (
            context.engine.sample(context.dataset_ref, fraction, 42, context.target)
            if mode == AnalysisMode.SAMPLED and plan.columns
            else None
        )
        for name in plan.columns:
            if time.monotonic() >= context.deadline:
                skipped.update(
                    {
                        column: "analysis deadline reached"
                        for column in plan.columns
                        if column not in columns
                    }
                )
                break
            profile = profiles[name]
            q = profile.quantiles
            q005 = q.get("0.01")
            q25 = q.get("0.25")
            median = q.get("0.5")
            q75 = q.get("0.75")
            q995 = q.get("0.99")
            if q25 is None or q75 is None or median is None:
                skipped[name] = "required quartiles are unavailable"
                continue
            lo = q005 if q005 is not None else profile.min
            hi = q995 if q995 is not None else profile.max
            histogram = None
            sampled_values: np.ndarray | None = None
            if sampled is not None:
                sampled_column = sampled.column(name).drop_null()
                sampled_values = np.asarray(
                    sampled_column.to_numpy(zero_copy_only=False), dtype=np.float64
                )
                sampled_values = sampled_values[np.isfinite(sampled_values)]
            if lo is not None and hi is not None and float(hi) > float(lo):
                if sampled_values is not None:
                    counts, edges = np.histogram(
                        sampled_values, bins=50, range=(float(lo), float(hi))
                    )
                    histogram = {
                        "counts": counts.astype(int).tolist(),
                        "edges": edges.tolist(),
                        "underflow": int(np.count_nonzero(sampled_values < float(lo))),
                        "overflow": int(np.count_nonzero(sampled_values > float(hi))),
                        "sample_rows": int(sampled_values.size),
                    }
                else:
                    table = context.engine.histogram(
                        context.dataset_ref, name, 50, float(lo), float(hi)
                    )
                    histogram = {
                        "counts": [
                            int(value) for value in table.column("count").to_pylist()
                        ],
                        "underflow": int(table.column("underflow")[0].as_py() or 0),
                        "overflow": int(table.column("overflow")[0].as_py() or 0),
                    }
            iqr = float(q75) - float(q25)
            bounds = [
                (float(q25) - factor * iqr, float(q75) + factor * iqr)
                for factor in (1.5, 3.0)
            ]
            if sampled_values is not None:
                n = max(int(sampled_values.size), 1)
                if sampled_values.size:
                    sample_median = float(np.median(sampled_values))
                    mad = float(np.median(np.abs(sampled_values - sample_median)))
                    bounds.append(
                        (
                            sample_median - 3.5 * 1.4826 * mad,
                            sample_median + 3.5 * 1.4826 * mad,
                        )
                    )
                    below = [
                        int(np.count_nonzero(sampled_values < lower))
                        for lower, _ in bounds
                    ]
                    above = [
                        int(np.count_nonzero(sampled_values > upper))
                        for _, upper in bounds
                    ]
                else:
                    mad = None
                    below = [0, 0, 0]
                    above = [0, 0, 0]
            else:
                mad = context.engine.mad(context.dataset_ref, name, float(median))
                bounds.append(
                    (
                        float(median) - 3.5 * 1.4826 * mad,
                        float(median) + 3.5 * 1.4826 * mad,
                    )
                    if mad is not None
                    else bounds[0]
                )
                outliers = context.engine.outlier_counts(
                    context.dataset_ref, name, bounds
                )
                n = max(context.profile.rows - (profile.null_count or 0), 1)
                below = [int(value) for value in outliers.column("below").to_pylist()]
                above = [int(value) for value in outliers.column("above").to_pylist()]
            outlier_share = (below[0] + above[0]) / n
            robust_count = (below[2] + above[2]) if mad and mad > 0 else 0
            skew = abs(profile.skewness or 0.0)
            skew_class = (
                "symmetric" if skew < 0.5 else "moderate" if skew < 2 else "high"
            )
            zero_share = profile.zeros_pct or 0.0
            result = {
                "dtype": profile.dtype,
                "null_pct": profile.null_pct,
                "quantiles": q,
                "quantiles_approximate": profile.quantiles_approximate,
                "mean": profile.mean,
                "std": profile.std,
                "skewness": profile.skewness,
                "kurtosis": profile.kurtosis,
                "zero_share": zero_share,
                "negative_share": profile.negatives_pct or 0.0,
                "histogram": histogram,
                "histogram_range_quantiles": [0.01, 0.99],
                "outliers_1_5_iqr": {
                    "below": below[0],
                    "above": above[0],
                    "share": outlier_share,
                },
                "outliers_3_iqr": {
                    "below": below[1],
                    "above": above[1],
                    "share": sum((below[1], above[1])) / n,
                },
                "mad": mad,
                "robust_z_score_threshold": 3.5,
                "skew_class": skew_class,
                "robust_outlier_count": robust_count,
                "sample_rows": int(sampled_values.size)
                if sampled_values is not None
                else None,
            }
            columns[name] = result
            if skew > 2:
                findings.append(
                    Finding(
                        severity=Severity.WARNING,
                        code="heavy_skew",
                        message=(
                            f"{name} has absolute skew {skew:.3g}; log or power "
                            "transform candidate."
                        ),
                        columns=[name],
                        evidence={"skewness": profile.skewness},
                        recommendation=(
                            "Investigate a log or power transform; source values "
                            "are unchanged."
                        ),
                    )
                )
            if outlier_share > 0.01:
                findings.append(
                    Finding(
                        severity=Severity.WARNING,
                        code="potential_outliers",
                        message=(
                            f"Potential outliers: {outlier_share:.2%}; investigate "
                            "before removal."
                        ),
                        columns=[name],
                        evidence={"share": outlier_share},
                        recommendation=(
                            "Review observations and domain context before "
                            "considering any treatment."
                        ),
                    )
                )
            if zero_share > 0.5:
                findings.append(
                    Finding(
                        severity=Severity.INFO,
                        code="zero_inflated",
                        message=(
                            f"More than half of non-null values in {name} are zero."
                        ),
                        columns=[name],
                        evidence={"zero_share": zero_share},
                        recommendation=(
                            "Consider whether a zero-inflated feature representation "
                            "is appropriate."
                        ),
                    )
                )
            if profile.kurtosis is not None and profile.kurtosis > 10:
                findings.append(
                    Finding(
                        severity=Severity.WARNING,
                        code="large_kurtosis",
                        message=f"{name} has large excess kurtosis.",
                        columns=[name],
                        evidence={"kurtosis": profile.kurtosis},
                        recommendation="Inspect tail behavior and robust summaries.",
                    )
                )
            if (
                profile.dtype.upper().startswith(
                    ("TINYINT", "SMALLINT", "INTEGER", "BIGINT")
                )
                and (profile.negatives_pct or 0) > 0
            ):
                findings.append(
                    Finding(
                        severity=Severity.WARNING,
                        code="negative_count_values",
                        message=f"Count-like integer {name} has negative values.",
                        columns=[name],
                        evidence={"negative_share": profile.negatives_pct},
                        recommendation=(
                            "Check whether negative values are valid for this measure."
                        ),
                    )
                )
        return AnalysisResult(
            analyzer=self.name,
            version=self.version,
            status=AnalysisStatus.WARNING if skipped else AnalysisStatus.SUCCESS,
            mode=mode,
            columns=columns,
            findings=findings,
            timings={"wall_seconds": time.perf_counter() - started},
            columns_analyzed=len(columns),
            columns_skipped=skipped,
        )

"""Descriptive target analysis; this analyzer never fits a predictive model."""

import math
import time
from typing import Any

from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.models import (
    AnalysisMode,
    AnalysisResult,
    AnalysisStatus,
    Finding,
    Severity,
)
from glassbox.eda.planner import AnalyzerPlan
from glassbox.engine.types import AggSpec
from glassbox.profiling.models import ColumnRole


class TargetAnalyzer:
    name = "target"
    version = "2"
    requires = ("profile", "classification")
    roles = (ColumnRole.TARGET.value,)

    def estimate(self, context: AnalysisContext) -> Estimate:
        return Estimate(
            "STREAMING",
            0.5 + context.profile.rows / 2_000_000,
            384 * 1024**2,
            2,
            "exact target aggregation",
        )

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        started = time.perf_counter()
        if context.target is None:
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.SKIPPED,
                mode=AnalysisMode.SKIP,
                failure_reason="Target analysis requires --target.",
            )
        target = context.target
        problem = context.config.get("target_problem")
        problem_error = context.config.get("target_problem_error")
        if problem_error:
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.SKIPPED,
                mode=AnalysisMode.SKIP,
                failure_reason=str(problem_error),
            )
        if not isinstance(problem, dict) or "task" not in problem:
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.SKIPPED,
                mode=AnalysisMode.SKIP,
                failure_reason=(
                    "Existing target problem detection did not provide a task; "
                    "target statistics were not guessed."
                ),
            )
        profile = next(
            (item for item in context.profile.column_profiles if item.name == target),
            None,
        )
        classification = next(
            (item for item in context.classification if item.name == target), None
        )
        if profile is None or classification is None:
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.SKIPPED,
                mode=AnalysisMode.SKIP,
                failure_reason=(
                    f"Target column {target!r} is not present in the profile."
                ),
            )
        findings: list[Finding] = []
        columns: dict[str, dict[str, Any]] = {}
        task = problem["task"]
        if task == "regression":
            columns[target] = _regression(context, target, profile)
            if columns[target].get("constant") or columns[target].get("near_constant"):
                findings.append(
                    Finding(
                        severity=Severity.WARNING,
                        code="degenerate_regression_target",
                        message=(
                            f"Regression target {target} is constant or near-constant."
                        ),
                        columns=[target],
                        evidence={
                            "distinct_count": profile.distinct_count,
                            "std": profile.std,
                            "confidence": classification.confidence,
                            "requires_user_approval": True,
                        },
                        recommendation=(
                            "Check target definition and value range before modeling."
                        ),
                    )
                )
        else:
            if profile.distinct_count is not None and profile.distinct_count > 100:
                return AnalysisResult(
                    analyzer=self.name,
                    version=self.version,
                    status=AnalysisStatus.WARNING,
                    mode=plan.mode,
                    columns_skipped={
                        target: (
                            f"classification cardinality {profile.distinct_count} "
                            "exceeds maximum 100"
                        )
                    },
                    failure_reason=(
                        "High-cardinality target summary is unsupported; no class "
                        "map was materialized."
                    ),
                )
            grouped = context.engine.aggregate(
                context.dataset_ref,
                [AggSpec(func="count", column=target, alias="count")],
                [target],
            )
            counts = {
                row[target]: int(row["count"])
                for row in grouped.to_pylist()
                if row[target] is not None
            }
            # Empty and whitespace-only labels are null-equivalent; original
            # non-empty label values and their scalar types remain unchanged.
            counts = {
                label: count for label, count in counts.items() if str(label).strip()
            }
            total = sum(counts.values())
            prevalence = (
                {
                    str(label): count / total
                    for label, count in sorted(
                        counts.items(),
                        key=lambda item: (type(item[0]).__name__, str(item[0])),
                    )
                }
                if total
                else {}
            )
            ordered = sorted(counts.values())
            majority = max(ordered, default=0)
            minority = min(ordered, default=0)
            entropy = -sum(
                value * math.log(value) for value in prevalence.values() if value > 0
            )
            split_min = int(context.config.get("min_class_rows", 2))
            feasible = bool(counts) and minority >= split_min
            ratio = majority / minority if minority else None
            columns[target] = {
                "task": task or "classification",
                "non_null_target_rows": total,
                "missing_target_count": context.profile.rows - total,
                "missing_target_pct": (context.profile.rows - total)
                / max(context.profile.rows, 1),
                "class_counts": {str(label): count for label, count in counts.items()},
                "class_distribution": [
                    {
                        "label": label,
                        "count": count,
                        "prevalence": count / total if total else 0.0,
                    }
                    for label, count in sorted(
                        counts.items(),
                        key=lambda item: (type(item[0]).__name__, str(item[0])),
                    )
                ],
                "class_prevalence": prevalence,
                "class_count": len(counts),
                "majority_minority_ratio": ratio,
                "imbalance_severity": "severe"
                if ratio is not None and ratio >= 100
                else "high"
                if ratio is not None and ratio >= 10
                else "moderate"
                if ratio is not None and ratio >= 3
                else "low",
                "entropy_nats": entropy,
                "stratified_split_feasible": feasible,
                "minimum_class_rows_required": split_min,
                "class_order": [
                    label
                    for label, _ in sorted(
                        counts.items(),
                        key=lambda item: (type(item[0]).__name__, str(item[0])),
                    )
                ],
            }
            if ratio is not None and ratio >= 10:
                findings.append(
                    Finding(
                        severity=Severity.WARNING,
                        code="imbalanced_target",
                        message=(
                            f"Target {target} has a majority/minority ratio of "
                            f"{ratio:.2f}."
                        ),
                        columns=[target],
                        evidence={
                            "counts": {
                                str(label): count for label, count in counts.items()
                            },
                            "ratio": ratio,
                            "prevalence": prevalence,
                            "confidence": 1.0,
                            "requires_user_approval": True,
                        },
                        recommendation=(
                            "Review stratification and suitable metrics; do not "
                            "infer predictive performance from this distribution."
                        ),
                    )
                )
            if not feasible:
                findings.append(
                    Finding(
                        severity=Severity.WARNING,
                        code="stratified_split_infeasible",
                        message=(
                            "At least one class is below the configured minimum "
                            "for a stratified split."
                        ),
                        columns=[target],
                        evidence={
                            "counts": {
                                str(label): count for label, count in counts.items()
                            },
                            "minimum": split_min,
                            "confidence": 1.0,
                            "requires_user_approval": True,
                        },
                        recommendation=(
                            "Review the target or split constraints before modeling."
                        ),
                    )
                )
        return AnalysisResult(
            analyzer=self.name,
            version=self.version,
            status=AnalysisStatus.WARNING if findings else AnalysisStatus.SUCCESS,
            mode=plan.mode,
            columns=columns,
            findings=findings,
            timings={"wall_seconds": time.perf_counter() - started},
            columns_analyzed=len(columns),
        )


def _regression(context: AnalysisContext, target: str, profile: Any) -> dict[str, Any]:
    fields = [
        AggSpec(func="count", column=target, alias="n"),
        AggSpec(func="min", column=target, alias="min"),
        AggSpec(func="max", column=target, alias="max"),
        AggSpec(func="mean", column=target, alias="mean"),
        AggSpec(func="stddev", column=target, alias="std"),
        AggSpec(func="skewness", column=target, alias="skewness"),
        AggSpec(func="count_zeros", column=target, alias="zeros"),
        AggSpec(func="quantile", column=target, alias="q25", params={"q": 0.25}),
        AggSpec(func="quantile", column=target, alias="median", params={"q": 0.5}),
        AggSpec(func="quantile", column=target, alias="q75", params={"q": 0.75}),
    ]
    row = context.engine.aggregate(context.dataset_ref, fields).to_pylist()[0]
    n = int(row["n"] or 0)
    q25 = row["q25"]
    q75 = row["q75"]
    outlier_prevalence = None
    if q25 is not None and q75 is not None and n:
        spread = float(q75) - float(q25)
        counts = context.engine.outlier_counts(
            context.dataset_ref,
            target,
            [(float(q25) - 1.5 * spread, float(q75) + 1.5 * spread)],
        )
        outlier_prevalence = (
            sum(int(counts.column(name)[0].as_py() or 0) for name in ("below", "above"))
            / n
        )
    distinct = profile.distinct_count
    return {
        "task": "regression",
        "valid_target_rows": n,
        "missing_target_count": context.profile.rows - n,
        "missing_target_pct": (context.profile.rows - n) / max(context.profile.rows, 1),
        "min": row["min"],
        "max": row["max"],
        "mean": row["mean"],
        "std": row["std"],
        "skewness": row["skewness"],
        "quantiles": {"0.25": row["q25"], "0.5": row["median"], "0.75": row["q75"]},
        "zero_count": int(row["zeros"] or 0),
        "zero_prevalence": int(row["zeros"] or 0) / max(n, 1),
        "constant": distinct == 1,
        "near_constant": bool(
            distinct != 1
            and profile.top_values
            and profile.top_values[0].count / max(n, 1) >= 0.995
        ),
        "outlier_prevalence": outlier_prevalence,
        "outlier_method": "Tukey 1.5 IQR outside quartiles",
    }

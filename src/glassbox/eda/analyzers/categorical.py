"""Exact and deterministic sampled categorical summaries."""

import math
import time
from typing import Any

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


def _integer(value: object) -> int:
    return int(value) if isinstance(value, (int, float)) else 0


class CategoricalAnalyzer:
    name = "categorical"
    version = "1"
    requires = ("profile", "classification")
    roles = (
        ColumnRole.CATEGORICAL.value,
        ColumnRole.BOOLEAN.value,
        ColumnRole.HIGH_CARDINALITY.value,
    )

    def estimate(self, context: AnalysisContext) -> Estimate:
        configured = context.config.get("cost_model")
        cost = configured if isinstance(configured, CostModel) else CostModel()
        columns = sum(item.role in self.roles for item in context.classification)
        batches = max(columns, 1)
        cells = context.profile.rows * batches
        seconds = (
            cost.categorical_exact_fixed_seconds
            + cells / 1_000_000 * cost.categorical_exact_seconds_per_million_cells
        )
        memory = (
            cost.process_baseline_bytes
            + cost.exact_memory_per_batch_bytes
            + cells * cost.bytes_per_row_column
        )
        return Estimate(
            "EXACT", seconds, memory, batches, "one grouped scan per column"
        )

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        started = time.perf_counter()
        profiles = {item.name: item for item in context.profile.column_profiles}
        columns: dict[str, dict[str, Any]] = {}
        findings: list[Finding] = []
        skipped = dict(plan.skipped)
        sample_fraction = min(1.0, 200_000 / max(context.profile.rows, 1))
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
            rare_threshold = max(5, int(context.profile.rows * 0.001))
            if plan.mode == AnalysisMode.SAMPLED:
                stats = context.engine.category_stats_sample(
                    context.dataset_ref,
                    name,
                    20,
                    rare_threshold,
                    sample_fraction,
                    42,
                    context.target,
                )
            else:
                stats = context.engine.category_stats(
                    context.dataset_ref, name, 20, rare_threshold
                )
            row = stats.to_pylist()[0]
            top_values = row.get("top_values") or []
            top_list = [
                {
                    "value": str(item.get("value"))[:100],
                    "count": int(item.get("count", 0)),
                }
                for item in top_values
            ]
            non_null = int(row.get("non_null_rows") or 0)
            top_rows = int(row.get("top_k_rows") or 0)
            distinct = int(row.get("distinct_levels") or 0)
            entropy = float(row.get("entropy") or 0.0)
            if plan.mode == AnalysisMode.SAMPLED and non_null:
                # Miller-Madow correction reduces finite-sample bias in the
                # plug-in Shannon entropy estimate: (k - 1) / (2n).
                entropy += max(distinct - 1, 0) / (2.0 * non_null)
            covered_share = top_rows / non_null if non_null else 0.0
            rare_levels = int(row.get("rare_levels") or 0)
            rare_rows = int(row.get("rare_rows") or 0)
            normalized_entropy = entropy / math.log(distinct) if distinct > 1 else 0.0
            columns[name] = {
                "dtype": profile.dtype,
                "distinct_count": profile.distinct_count,
                "distinct_is_exact": profile.distinct_is_exact,
                "null_pct": profile.null_pct,
                "top_values": top_list,
                "top_k_share": covered_share,
                "rare_level_count": rare_levels,
                "rare_rows": rare_rows,
                "rare_row_share": rare_rows / non_null if non_null else 0.0,
                "entropy_nats": entropy,
                "entropy_is_approximate": plan.mode == AnalysisMode.SAMPLED,
                "normalized_entropy": normalized_entropy,
                "sample_rows": non_null if plan.mode == AnalysisMode.SAMPLED else None,
            }
            dominant_share = (
                _integer(top_list[0]["count"]) / max(non_null, 1) if top_list else 0.0
            )
            if dominant_share > 0.95:
                findings.append(
                    Finding(
                        severity=Severity.WARNING,
                        code="dominant_category",
                        message=f"A category dominates {name}.",
                        columns=[name],
                        evidence={"share": dominant_share},
                        recommendation=(
                            "Check whether the category imbalance is expected."
                        ),
                    )
                )
            if rare_levels:
                findings.append(
                    Finding(
                        severity=Severity.INFO,
                        code="rare_categories",
                        message=f"{rare_levels} low-frequency levels occur in {name}.",
                        columns=[name],
                        evidence={"rare_levels": rare_levels, "rare_rows": rare_rows},
                        recommendation=(
                            "Review long-tail levels before choosing an encoding."
                        ),
                    )
                )
            if profile.distinct_count and profile.distinct_count > 1000:
                findings.append(
                    Finding(
                        severity=Severity.WARNING,
                        code="high_cardinality",
                        message=f"{name} has high cardinality; avoid one-hot encoding.",
                        columns=[name],
                        evidence={"distinct_count": profile.distinct_count},
                        recommendation=(
                            "Consider frequency or target encoding with "
                            "train-only fitting."
                        ),
                    )
                )
        return AnalysisResult(
            analyzer=self.name,
            version=self.version,
            status=AnalysisStatus.WARNING if skipped else AnalysisStatus.SUCCESS,
            mode=plan.mode,
            columns=columns,
            findings=findings,
            timings={"wall_seconds": time.perf_counter() - started},
            columns_analyzed=len(columns),
            columns_skipped=skipped,
        )

"""Budget-aware analysis planning with ledgered mode and cap decisions."""

import time
from dataclasses import dataclass, field

from glassbox.eda.analyzer import AnalysisContext, Analyzer, Estimate
from glassbox.eda.cost_model import CostModel
from glassbox.eda.models import AnalysisMode
from glassbox.ledger.ledger import LedgerDraft


@dataclass(frozen=True)
class AnalyzerPlan:
    analyzer: str
    mode: AnalysisMode
    estimate: Estimate
    columns: tuple[str, ...]
    skipped: dict[str, str]
    reason: str
    implementation: Analyzer | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class AnalysisPlan:
    items: tuple[AnalyzerPlan, ...]
    config_hash: str


def plan_analyses(
    analyzers: list[Analyzer],
    context: AnalysisContext,
    cost_model: CostModel | None = None,
    *,
    time_budget_seconds: float = 600.0,
    column_cap: int = 200,
) -> AnalysisPlan:
    model = cost_model or CostModel()
    remaining = min(time_budget_seconds, max(0.0, context.deadline - time.monotonic()))
    memory_limit = int(context.budget.memory_gb * 1024**3 * 0.6)
    roles = {item.name: item.role.value for item in context.classification}
    priority = {"NUMERICAL": 0, "CATEGORICAL": 1, "BOOLEAN": 2, "HIGH_CARDINALITY": 3}
    drafts: list[LedgerDraft] = []
    plans: list[AnalyzerPlan] = []
    for analyzer in analyzers:
        missing_columns = sorted(
            set(getattr(analyzer, "required_columns", ()))
            - {item.name for item in context.profile.column_profiles}
        )
        if missing_columns:
            raise ValueError(
                f"analyzer {analyzer.name!r} requires missing columns: "
                f"{missing_columns}"
            )
        estimate = analyzer.estimate(context)
        eligible_roles = set(getattr(analyzer, "roles", ()))
        target_access = bool(getattr(analyzer, "requires_target", True))
        candidates = [
            column
            for column in context.profile.column_profiles
            if not eligible_roles or roles.get(column.name) in eligible_roles
            if target_access or column.name != context.target
        ]
        candidates.sort(
            key=lambda item: (
                priority.get(roles.get(item.name, ""), 99),
                -(item.null_pct or 0.0),
                item.name,
            )
        )
        selected = candidates[:column_cap]
        skipped = {
            item.name: (
                "target access is not declared by this analyzer"
                if not target_access and item.name == context.target
                else f"role {roles.get(item.name, 'UNKNOWN')} is outside this analyzer"
            )
            for item in context.profile.column_profiles
            if item not in candidates
        }
        skipped.update(
            {item.name: "column cap exceeded" for item in candidates[column_cap:]}
        )
        mode = AnalysisMode(estimate.mode)
        reason = (
            estimate.notes
            if mode == AnalysisMode.SKIP and estimate.notes
            else "most exact estimated mode fits remaining time and memory"
        )
        if estimate.est_peak_bytes > memory_limit or estimate.est_seconds > remaining:
            if mode == AnalysisMode.SAMPLED or analyzer.name in {
                "datetime",
                "quality",
                "correlation",
            }:
                mode = AnalysisMode.SKIP
                reason = "sampled estimate exceeds remaining time or memory budget"
                estimate = Estimate(
                    "SKIP",
                    estimate.est_seconds,
                    estimate.est_peak_bytes,
                    estimate.queries,
                    reason,
                )
                plans.append(
                    AnalyzerPlan(
                        analyzer.name,
                        mode,
                        estimate,
                        tuple(item.name for item in selected),
                        skipped,
                        reason,
                        analyzer,
                    )
                )
                drafts.append(
                    {
                        "stage": "analysis_planning",
                        "subject": analyzer.name,
                        "decision": "mode=SKIP",
                        "reasons": [reason],
                        "evidence": {
                            "est_seconds": estimate.est_seconds,
                            "est_peak_bytes": estimate.est_peak_bytes,
                            "queries": estimate.queries,
                            "columns": len(selected),
                            "columns_skipped": skipped,
                            "remaining_time_seconds": remaining,
                            "memory_limit_bytes": memory_limit,
                        },
                    }
                )
                continue
            sampled_coefficient = (
                model.categorical_sampled_seconds_per_million_cells
                if analyzer.name == "categorical"
                else model.numerical_sampled_seconds_per_million_cells
            )
            sample_seconds = max(
                0.001,
                min(context.profile.rows, 200_000)
                * max(len(selected), 1)
                / 1_000_000
                * sampled_coefficient,
            )
            sample_cells = min(context.profile.rows, 200_000) * max(len(selected), 1)
            sample_memory = (
                model.process_baseline_bytes
                + model.sampled_memory_per_batch_bytes
                + sample_cells * model.bytes_per_row_column
            )
            if sample_memory <= memory_limit and sample_seconds <= remaining:
                mode = AnalysisMode.SAMPLED
                estimate = Estimate(
                    "SAMPLED",
                    sample_seconds,
                    sample_memory,
                    estimate.queries,
                    "deterministic 200,000-row sample",
                )
                reason = "EXACT exceeded time or memory; sampled mode fits"
            else:
                mode = AnalysisMode.SKIP
                reason = "estimated time or memory exceeds the analysis budget"
        plans.append(
            AnalyzerPlan(
                analyzer.name,
                mode,
                estimate,
                tuple(item.name for item in selected),
                skipped,
                reason,
                analyzer,
            )
        )
        time_before = remaining
        remaining = max(0.0, remaining - estimate.est_seconds)
        drafts.append(
            {
                "stage": "analysis_planning",
                "subject": analyzer.name,
                "decision": f"mode={mode.value}",
                "reasons": [reason],
                "evidence": {
                    "est_seconds": estimate.est_seconds,
                    "est_peak_bytes": estimate.est_peak_bytes,
                    "queries": estimate.queries,
                    "columns": len(selected),
                    "columns_skipped": skipped,
                    "remaining_time_seconds": time_before,
                    "memory_limit_bytes": memory_limit,
                    "plugin_identity": getattr(analyzer, "plugin_binding", None),
                },
            }
        )
    context.ledger.record_many(drafts)
    return AnalysisPlan(tuple(plans), context.config.get("config_hash", ""))

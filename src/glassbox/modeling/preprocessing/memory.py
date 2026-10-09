"""Estimate preprocessing peak RSS and select an explicit training mode."""

from __future__ import annotations

import json

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import ResourceEstimateError
from glassbox.ledger.ledger import Ledger
from glassbox.modeling.preprocessing.planner import (
    estimate_memory_breakdown,
    estimate_memory_bytes,
)
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.profiling.models import DatasetProfile

MIN_SAMPLED_ROWS = 50_000


def choose_training_mode(
    spec: PreprocessingSpec,
    profile: DatasetProfile,
    train_rows: int,
    budget: ResourceBudget,
    *,
    ledger: Ledger | None = None,
) -> tuple[PreprocessingSpec, int, int]:
    """Choose the largest estimated-fitting prefix, with a 50K minimum."""
    allowed = int(budget.memory_gb * 1024**3 * 0.7)
    requested_estimate = estimate_memory_bytes(spec, train_rows, profile)
    if requested_estimate <= allowed:
        mode = "IN_MEMORY"
        used = train_rows
        selected_estimate = requested_estimate
        reason = "The complete training split fits the estimated peak-RSS limit"
    else:
        low, high = 0, train_rows
        while low < high:
            middle = (low + high + 1) // 2
            if estimate_memory_bytes(spec, middle, profile) <= allowed:
                low = middle
            else:
                high = middle - 1
        used = min(low, train_rows)
        minimum = min(MIN_SAMPLED_ROWS, train_rows)
        if used < minimum:
            minimum_estimate = estimate_memory_bytes(spec, minimum, profile)
            breakdown = estimate_memory_breakdown(spec, minimum, profile)
            breakdown["allowed_bytes_at_70_percent"] = allowed
            raise ResourceEstimateError(
                f"Estimated peak RSS for the minimum {minimum:,}-row sample is "
                f"{minimum_estimate:,} bytes; allowed 70% of {budget.memory_gb:g} "
                f"GB is {allowed:,} bytes. Exclude columns or derive a smaller "
                "dataset, raise memory, or lower the one-hot threshold. "
                "Out-of-core training arrives in M4. Breakdown: "
                + json.dumps(breakdown, ensure_ascii=True)
            )
        mode = "SAMPLED"
        selected_estimate = estimate_memory_bytes(spec, used, profile)
        reason = (
            "The complete training split exceeds the estimate; selected the "
            "largest fitting deterministic sample"
        )
    selected = spec.model_copy(update={"training_mode": mode})
    if ledger is not None:
        ledger.record(
            stage="training_mode",
            subject="training_rows",
            decision=f"mode={mode}",
            reasons=[reason],
            evidence={
                "estimated_requested_peak_bytes": requested_estimate,
                "estimated_selected_peak_bytes": selected_estimate,
                "allowed_peak_bytes": allowed,
                "rows_requested": train_rows,
                "rows_used": used,
                "sampling_method": "nested_stratified" if mode == "SAMPLED" else "none",
            },
            confidence=1.0,
            overridable=False,
        )
    return selected, used, selected_estimate

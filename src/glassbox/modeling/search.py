"""Deterministic successive-halving configuration and promotion rules."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field


class SearchSpec(BaseModel):
    """JSON-safe choices for a bounded successive-halving search."""

    model_config = ConfigDict(frozen=True)

    strategy: Literal["existing", "successive_halving"] = "existing"
    initial_fraction: float = Field(default=0.05, gt=0, le=1)
    reduction_factor: int = Field(default=4, ge=2)
    max_rounds: int = Field(default=3, ge=1, le=8)
    max_candidates: int = Field(default=4, ge=1, le=32)
    bootstrap_repetitions: int = Field(default=0, ge=0, le=10_000)
    confidence_level: float = Field(default=0.95, gt=0, lt=1)
    seed: int = 42


def training_fractions(spec: SearchSpec) -> list[float]:
    """Return monotonically increasing fractions capped at the full train set."""
    if spec.max_rounds == 1:
        return [1.0]
    fractions = [
        min(1.0, spec.initial_fraction * spec.reduction_factor**index)
        for index in range(spec.max_rounds - 1)
    ]
    fractions.append(1.0)
    return list(dict.fromkeys(fractions))


def nested_training_order(rows: int, seed: int) -> list[int]:
    """Create one stable row order whose prefixes define nested train subsets."""
    if rows < 0:
        raise ValueError("rows must be non-negative")
    import numpy as np

    return cast(list[int], np.random.default_rng(seed).permutation(rows).tolist())


def rank_candidates(
    metrics: Mapping[str, Mapping[str, Any]],
    *,
    metric: str,
    direction: Literal["maximize", "minimize"],
) -> list[str]:
    """Order successful candidates; metric ties use stable model-name order."""

    def key(item: tuple[str, Mapping[str, Any]]) -> tuple[bool, float, str]:
        name, values = item
        value = values.get(metric)
        if isinstance(value, (int, float)):
            score = float(value)
            valid = math.isfinite(score)
        else:
            score = 0.0
            valid = False
        return (not valid, -score if direction == "maximize" else score, name)

    return [name for name, _ in sorted(metrics.items(), key=key)]


def promoted_candidates(
    metrics: Mapping[str, Mapping[str, Any]],
    *,
    metric: str,
    direction: Literal["maximize", "minimize"],
    reduction_factor: int,
) -> tuple[list[str], dict[str, str]]:
    """Promote ceil(n/factor), while explicitly rejecting undefined results."""
    ranked = rank_candidates(metrics, metric=metric, direction=direction)
    valid: list[str] = []
    for name in ranked:
        value = metrics[name].get(metric)
        if isinstance(value, (int, float)) and math.isfinite(value):
            valid.append(name)
    keep_count = max(1, math.ceil(len(valid) / reduction_factor)) if valid else 0
    promoted = valid[:keep_count]
    reasons = {name: "promoted=validation_rank" for name in promoted}
    for name in metrics:
        if name not in promoted:
            reasons[name] = (
                f"eliminated=undefined_{metric}"
                if name not in valid
                else f"eliminated=outside_top_{keep_count}"
            )
    return promoted, reasons

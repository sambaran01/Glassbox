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
    # A named, reviewed parameter space keeps OOC plans portable and prevents
    # arbitrary Python search expressions from entering an approved plan.
    out_of_core_parameter_space: (
        Literal["sgd_v1", "lightgbm_v1", "xgboost_v1"] | None
    ) = None
    tie_break_policy: Literal["candidate_id_lexicographic"] | None = None


_OOC_GRIDS: dict[str, tuple[dict[str, Any], ...]] = {
    "sgd_classifier": (
        {"alpha": 0.0001, "penalty": "l2", "learning_rate": "constant", "eta0": 0.01},
        {"alpha": 0.001, "penalty": "l2", "learning_rate": "optimal", "eta0": 0.01},
        {
            "alpha": 0.0001,
            "penalty": "elasticnet",
            "learning_rate": "constant",
            "eta0": 0.005,
        },
        {"alpha": 0.001, "penalty": "l1", "learning_rate": "optimal", "eta0": 0.01},
    ),
    "sgd_regressor": (
        {"alpha": 0.0001, "penalty": "l2", "learning_rate": "constant", "eta0": 0.01},
        {"alpha": 0.001, "penalty": "l2", "learning_rate": "optimal", "eta0": 0.01},
        {
            "alpha": 0.0001,
            "penalty": "elasticnet",
            "learning_rate": "constant",
            "eta0": 0.005,
        },
        {"alpha": 0.001, "penalty": "l1", "learning_rate": "optimal", "eta0": 0.01},
    ),
    "lightgbm": (
        {"num_leaves": 15, "learning_rate": 0.05, "min_child_samples": 20},
        {"num_leaves": 31, "learning_rate": 0.05, "min_child_samples": 20},
        {"num_leaves": 15, "learning_rate": 0.1, "min_child_samples": 40},
        {"num_leaves": 31, "learning_rate": 0.1, "min_child_samples": 40},
    ),
    "xgboost": (
        {"max_depth": 3, "eta": 0.05, "min_child_weight": 1.0},
        {"max_depth": 5, "eta": 0.05, "min_child_weight": 1.0},
        {"max_depth": 3, "eta": 0.1, "min_child_weight": 5.0},
        {"max_depth": 5, "eta": 0.1, "min_child_weight": 5.0},
    ),
}


def out_of_core_parameter_candidates(
    model_name: str, *, maximum: int, seed: int
) -> list[dict[str, Any]]:
    """Return a deterministic bounded prefix of the reviewed backend grid."""
    if model_name not in _OOC_GRIDS:
        raise ValueError(f"unsupported out-of-core search model {model_name!r}")
    if type(maximum) is not int or not 1 <= maximum <= 32:
        raise ValueError("maximum candidates must be an integer in [1, 32]")
    if type(seed) is not int:
        raise ValueError("search seed must be an integer")
    # Seeded rotation changes which reviewed candidates are considered first
    # without making ordering dependent on hash randomization.
    grid = _OOC_GRIDS[model_name]
    offset = seed % len(grid)
    ordered = grid[offset:] + grid[:offset]
    count = min(maximum, len(ordered))
    return [dict(ordered[index]) for index in range(count)]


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

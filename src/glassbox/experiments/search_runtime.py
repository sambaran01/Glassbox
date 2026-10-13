"""Shared deterministic successive-halving coordinator kernel.

This module intentionally depends only on the standard library so generated
search packages can embed the same implementation used by Glassbox.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal


class SearchExecutionError(RuntimeError):
    """Structured terminal failure retaining all candidate and round evidence."""

    def __init__(self, message: str, result: dict[str, Any]) -> None:
        super().__init__(message)
        self.result = result


class CandidateOutputError(ValueError):
    """Candidate completed but returned an invalid structured result."""


def _rank(
    metrics: Mapping[str, Mapping[str, Any]],
    metric: str,
    direction: Literal["maximize", "minimize"],
) -> list[str]:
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


def _promote(
    metrics: Mapping[str, Mapping[str, Any]],
    metric: str,
    direction: Literal["maximize", "minimize"],
    reduction_factor: int,
) -> tuple[list[str], dict[str, str]]:
    ranked = _rank(metrics, metric, direction)
    valid: list[str] = []
    for name in ranked:
        value = metrics[name].get(metric)
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            valid.append(name)
    keep = max(1, math.ceil(len(valid) / reduction_factor)) if valid else 0
    promoted = valid[:keep]
    decisions = {name: "promoted=validation_rank" for name in promoted}
    for name in metrics:
        if name not in promoted:
            decisions[name] = (
                f"eliminated=undefined_{metric}"
                if name not in valid
                else f"eliminated=outside_top_{keep}"
            )
    return promoted, decisions


def _failure_category(error: BaseException) -> str:
    if isinstance(error, CandidateOutputError):
        return "CORRUPT_OUTPUT"
    reason = getattr(error, "reason", None)
    value = getattr(reason, "value", None)
    if value == "TIMEOUT":
        return "TIMED_OUT"
    if value == "MEMORY_LIMIT":
        return "SKIPPED_RESOURCE"
    return "FAILED"


def _failure_status(category: str) -> str:
    if category in {"TIMEOUT", "TIMED_OUT"}:
        return "TIMED_OUT"
    if category in {"MEMORY_LIMIT", "SKIPPED_RESOURCE"}:
        return "SKIPPED_RESOURCE"
    return "FAILED"


def run_search_rounds(
    candidates: Sequence[str],
    fractions: Sequence[float],
    *,
    reduction_factor: int,
    metric: str,
    direction: Literal["maximize", "minimize"],
    execute: Callable[[str, int, float, float | None], Mapping[str, Any]],
    time_budget_seconds: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    reference_candidate: str = "dummy",
    promote_after_last: bool = False,
) -> dict[str, Any]:
    """Run candidates round by round, isolating failures and recording decisions.

    `execute` returns a mapping with `status` and, when successful,
    `validation_metrics`. It receives seconds remaining or `None`. A fixed
    candidate ordering, metric tie-break and fraction list make the coordinator
    replay deterministic; the callback owns data access, fitting and resource
    monitoring.
    """
    if not candidates or not fractions:
        raise ValueError("search requires candidates and at least one fraction")
    if reduction_factor < 2:
        raise ValueError("reduction_factor must be at least 2")
    if any(not 0 < value <= 1 for value in fractions):
        raise ValueError("training fractions must be in (0, 1]")
    if list(fractions) != sorted(set(fractions)):
        raise ValueError("training fractions must be strictly increasing")
    started = clock()
    ordered_candidates = list(dict.fromkeys(candidates))
    active = ordered_candidates
    rounds: list[dict[str, Any]] = []
    last_successes: dict[str, dict[str, Any]] = {}
    for round_index, fraction in enumerate(fractions):
        round_results: dict[str, dict[str, Any]] = {}
        round_metrics: dict[str, Mapping[str, Any]] = {}
        cancellation_requested = False
        for name in active:
            if cancellation_requested:
                round_results[name] = {
                    "status": "CANCELLED",
                    "failure_category": "CANCELLED",
                    "error": "search was cancelled by an earlier candidate",
                    "recovery_action": "candidate not scheduled",
                }
                continue
            remaining = (
                None
                if time_budget_seconds is None
                else time_budget_seconds - (clock() - started)
            )
            if remaining is not None and remaining <= 0:
                round_results[name] = {
                    "status": "TIMED_OUT",
                    "failure_category": "TIMEOUT",
                    "error": (
                        "overall search time budget exhausted before candidate start"
                    ),
                    "recovery_action": "candidate not scheduled",
                }
                continue
            try:
                raw = dict(execute(name, round_index, fraction, remaining))
                status = str(raw.get("status", "succeeded")).lower()
                metrics = raw.get("validation_metrics")
                if status not in {"succeeded", "success"}:
                    status_code = status.upper()
                    category = str(raw.get("failure_category", status_code))
                    state = (
                        status_code
                        if status_code
                        in {"FAILED", "TIMED_OUT", "SKIPPED_RESOURCE", "CANCELLED"}
                        else _failure_status(category)
                    )
                    round_results[name] = {
                        **raw,
                        "status": state,
                        "failure_category": category,
                        "recovery_action": "candidate excluded from promotion",
                    }
                    cancellation_requested = state == "CANCELLED"
                    continue
                if not isinstance(metrics, Mapping):
                    raise CandidateOutputError(
                        "candidate output has no validation_metrics object"
                    )
                value = metrics.get(metric)
                if not isinstance(value, (int, float)) or not math.isfinite(
                    float(value)
                ):
                    raise CandidateOutputError(
                        f"candidate validation metric {metric!r} is non-finite "
                        "or missing"
                    )
                normalized = {**raw, "status": "succeeded"}
                round_results[name] = normalized
                round_metrics[name] = metrics
            except Exception as exc:
                category = _failure_category(exc)
                round_results[name] = {
                    "status": _failure_status(category),
                    "failure_category": category,
                    "error": f"{type(exc).__name__}: {exc}",
                    "recovery_action": (
                        "candidate excluded; continue eligible candidates"
                    ),
                }
        if cancellation_requested:
            rounds.append(
                {
                    "round": round_index,
                    "training_fraction": fraction,
                    "candidates": round_results,
                    "promoted": [],
                    "decisions": {
                        name: "cancelled=search_interrupted" for name in round_results
                    },
                }
            )
            return {
                "status": "CANCELLED",
                "rounds": rounds,
                "selected_candidate": None,
                "candidate_order": ordered_candidates,
            }
        if not round_metrics:
            rounds.append(
                {
                    "round": round_index,
                    "training_fraction": fraction,
                    "candidates": round_results,
                    "promoted": [],
                    "decisions": {
                        name: "eliminated=failed_candidate" for name in round_results
                    },
                }
            )
            result = {
                "status": "FAILED",
                "rounds": rounds,
                "selected_candidate": None,
                "candidate_order": ordered_candidates,
            }
            raise SearchExecutionError(
                "Every candidate failed or was ineligible", result
            )
        last_successes = round_results
        if round_index == len(fractions) - 1 and not promote_after_last:
            rounds.append(
                {
                    "round": round_index,
                    "training_fraction": fraction,
                    "candidates": round_results,
                    "promoted": [],
                    "decisions": {},
                }
            )
            break
        promoted, decisions = _promote(
            round_metrics, metric, direction, reduction_factor
        )
        if reference_candidate in round_metrics and reference_candidate not in promoted:
            promoted.append(reference_candidate)
            decisions[reference_candidate] = "promoted=baseline_reference"
        for name in round_results:
            if name not in round_metrics:
                decisions[name] = "eliminated=failed_candidate"
        rounds.append(
            {
                "round": round_index,
                "training_fraction": fraction,
                "candidates": round_results,
                "promoted": promoted,
                "decisions": decisions,
            }
        )
        active = [name for name in active if name in promoted]
    successful_final = [
        name
        for name, result in last_successes.items()
        if result.get("status") == "succeeded"
    ]
    selected = _rank(
        {name: last_successes[name]["validation_metrics"] for name in successful_final},
        metric,
        direction,
    )[0]
    return {
        "status": "succeeded",
        "rounds": rounds,
        "selected_candidate": selected,
        "candidate_order": ordered_candidates,
        "metric": metric,
        "direction": direction,
    }

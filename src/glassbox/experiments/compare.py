"""Validation-only model ranking and ledgered selection."""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict

from glassbox.ledger.ledger import Ledger, LedgerDraft


class RankedRun(BaseModel):
    model_config = ConfigDict(frozen=True)

    model: str
    rank: int
    validation_score: float | None
    secondary_metrics: dict[str, Any]
    reasons: list[str]


class Comparison(BaseModel):
    model_config = ConfigDict(frozen=True)

    ranking: list[RankedRun]
    selected_model: str | None
    warning: str | None = None


def compare_runs(
    runs: list[dict[str, Any]],
    primary_metric: str,
    direction: str,
    *,
    ledger: Ledger | None = None,
    require_dummy_baseline: bool = True,
) -> Comparison:
    """Rank validation metrics only; stable ties favor model name alphabetically."""
    if direction not in {"maximize", "minimize"}:
        raise ValueError("direction must be maximize or minimize")
    if require_dummy_baseline and not any(
        str(run.get("model", "")).lower() == "dummy" for run in runs
    ):
        raise ValueError("comparison requires a dummy baseline run")
    records: list[tuple[str, float | None, dict[str, Any]]] = []
    for run in runs:
        try:
            metrics = run.get("validation_metrics", {})
            if isinstance(metrics, str):
                import json

                metrics = json.loads(metrics)
            score_value = (
                metrics.get(primary_metric) if isinstance(metrics, dict) else None
            )
            score = float(score_value) if score_value is not None else None
            if score is not None and not math.isfinite(score):
                score = None
            secondary = {
                key: value
                for key, value in metrics.items()
                if key != primary_metric and key != "test_metrics"
            }
        except (ValueError, TypeError, AttributeError):
            score, secondary = None, {}
        records.append((str(run.get("model", "unknown")), score, secondary))
    records.sort(
        key=lambda item: (
            item[1] is None,
            (-item[1] if direction == "maximize" else item[1])
            if item[1] is not None
            else 0,
            item[0],
        )
    )
    ranking = [
        RankedRun(
            model=name,
            rank=index + 1,
            validation_score=score,
            secondary_metrics=secondary,
            reasons=[
                f"Ranked by validation {primary_metric}; ties break by model name"
            ],
        )
        for index, (name, score, secondary) in enumerate(records)
    ]
    selected = next((row for row in ranking if row.validation_score is not None), None)
    dummy = next((row for row in ranking if row.model.lower() == "dummy"), None)
    warning = (
        "No dummy baseline was run; ranking covers only the explicitly "
        "approved candidates"
        if dummy is None
        else None
    )
    selected_score = selected.validation_score if selected is not None else None
    dummy_score = dummy.validation_score if dummy is not None else None
    if dummy is not None and selected_score is not None and dummy_score is not None:
        better = (
            selected_score > dummy_score
            if direction == "maximize"
            else selected_score < dummy_score
        )
        if not better:
            warning = (
                "Best model did not beat the dummy baseline on the "
                "validation primary metric"
            )
    if ledger is not None:
        drafts: list[LedgerDraft] = [
            {
                "stage": "model_selection",
                "subject": row.model,
                "decision": f"rank={row.rank}",
                "reasons": row.reasons,
                "evidence": {
                    "metric": primary_metric,
                    "validation_score": row.validation_score,
                    "secondary_metrics": row.secondary_metrics,
                },
            }
            for row in ranking
        ]
        drafts.append(
            {
                "stage": "model_selection",
                "subject": "selected_model",
                "decision": f"selected={selected.model if selected else 'none'}",
                "reasons": [warning or "Selected the best validation score"],
                "evidence": {"metric": primary_metric, "direction": direction},
            }
        )
        ledger.record_many(drafts)
    return Comparison(
        ranking=ranking,
        selected_model=selected.model if selected else None,
        warning=warning,
    )

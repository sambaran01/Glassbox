"""Eligibility explanations for supported and deferred estimators."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from glassbox.core.budget import ResourceBudget
from glassbox.ledger.ledger import Ledger, LedgerDraft
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.registry import TrainerRegistry
from glassbox.profiling.models import DatasetProfile


class ModelEligibility(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    family: str
    eligible: bool
    reasons: list[str]


def explain_model_selection(
    profile: DatasetProfile,
    problem: ProblemSpec,
    budget: ResourceBudget,
    family: str | None,
    *,
    registry: TrainerRegistry,
    ledger: Ledger | None = None,
) -> list[ModelEligibility]:
    """Return and optionally ledger supported and intentionally deferred choices."""
    results: list[ModelEligibility] = []
    drafts: list[LedgerDraft] = []
    for trainer in registry.list_trainers():
        eligibility = trainer.eligible(profile, problem, budget)
        ok = eligibility.ok and (
            family is None or trainer.family in {family, "baseline"}
        )
        reasons = (
            eligibility.reasons
            if ok
            else eligibility.reasons or [f"Family {family} excludes {trainer.family}"]
        )
        result = ModelEligibility(
            name=trainer.name, family=trainer.family, eligible=ok, reasons=reasons
        )
        results.append(result)
    deferred: list[tuple[str, str]] = [
        (
            "kernel_svm",
            "Not suitable for large tabular data due superlinear memory/time",
        ),
        ("knn", "Not suitable for large tabular data due prediction cost"),
        ("random_forest", "Not implemented until M2"),
        ("xgboost", "Plugin/optional trainer deferred until M5"),
    ]
    for name, reason in deferred:
        results.append(
            ModelEligibility(
                name=name, family="deferred", eligible=False, reasons=[reason]
            )
        )
    for result in results:
        drafts.append(
            {
                "stage": "model_selection",
                "subject": result.name,
                "decision": "eligible" if result.eligible else "rejected",
                "reasons": result.reasons,
                "evidence": {
                    "family": result.family,
                    "task": problem.task,
                    "rows": profile.rows,
                },
            }
        )
    if ledger is not None:
        ledger.record_many(drafts)
    return results

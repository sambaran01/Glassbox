"""Planner metadata for the explicit XGBoost external-memory backend."""

from __future__ import annotations

import importlib.util
from typing import Any

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.base import CodeFragment, Eligibility, TrainerFamily
from glassbox.profiling.models import DatasetProfile


class XGBoostExternalMemoryTrainer:
    name = "xgboost"
    tasks = ("binary_classification", "regression")
    family: TrainerFamily = "gbdt"
    supports_in_memory = False
    supports_out_of_core = True
    notes = "Explicit CPU histogram external-memory mode only; no in-memory fallback."

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility:
        if problem.task not in self.tasks:
            return Eligibility(
                ok=False,
                reasons=["XGBoost external memory supports binary/regression only"],
            )
        if importlib.util.find_spec("xgboost") is None:
            return Eligibility(
                ok=False,
                reasons=["Install the optional requirements-extras.txt dependency"],
            )
        return Eligibility(
            ok=True,
            reasons=[
                "XGBoost CPU external-memory mode requires explicit --out-of-core"
            ],
        )

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]:
        return {
            "max_depth": 6,
            "eta": 0.1,
            "n_estimators": 100,
            "min_child_weight": 1.0,
            "subsample": 1.0,
            "colsample_bytree": 1.0,
            "lambda": 1.0,
            "alpha": 0.0,
            "max_bin": 256,
            "tree_method": "hist",
            "nthread": budget.threads,
            "seed": 42,
        }

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int:
        features = max(1, int(spec.params.get("input_features", 50)))
        return int(rows * features * 16 + 512 * 2**20)

    def build_estimator(self, model_spec: ModelSpec) -> Any:
        raise RuntimeError(
            "XGBoost is available only through an approved generated OUT_OF_CORE plan"
        )

    def render_code(self, model_spec: ModelSpec) -> CodeFragment:
        return CodeFragment(imports=[], constructor="None", fit_call="pass")

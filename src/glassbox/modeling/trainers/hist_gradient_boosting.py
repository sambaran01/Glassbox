"""Bounded scikit-learn histogram gradient boosting trainer."""

from __future__ import annotations

from typing import Any

from sklearn.ensemble import (  # type: ignore[import-untyped]
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
)

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.base import CodeFragment, Eligibility, TrainerFamily
from glassbox.profiling.models import DatasetProfile


class HistGradientBoostingTrainer:
    name = "hist_gradient_boosting"
    tasks = ("binary_classification", "multiclass_classification", "regression")
    family: TrainerFamily = "gbdt"
    supports_in_memory = True
    supports_out_of_core = False
    notes = "Histogram boosting with capped iterations and leaf nodes; in-memory only."

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility:
        del problem
        features = max(len(profile.column_profiles) - 1, 1)
        estimate = self.estimate_memory_bytes(
            ModelSpec(
                name=self.name,
                params={"input_features": features, "max_iter": 150},
            ),
            profile.rows,
        )
        allowed = int(budget.memory_gb * 1024**3 * 0.7)
        return Eligibility(
            ok=estimate <= allowed,
            reasons=(
                ["HistGradientBoosting estimate fits the 70% planning limit"]
                if estimate <= allowed
                else [f"Estimated peak {estimate} bytes exceeds {allowed} bytes"]
            ),
        )

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]:
        del profile, budget
        return {
            "max_iter": 150,
            "learning_rate": 0.08,
            "max_leaf_nodes": 15,
            "min_samples_leaf": 20,
            "early_stopping": True,
            "validation_fraction": 0.1,
            "n_iter_no_change": 10,
        }

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int:
        features = max(int(spec.params.get("input_features", 50)), 1)
        iterations = max(int(spec.params.get("max_iter", 150)), 1)
        leaves = max(int(spec.params.get("max_leaf_nodes", 15)), 2)
        # Conservative histogram workspace and retained nodes, not calibrated.
        return int(
            320 * 1024**2 + rows * features * 24 + iterations * leaves * features * 256
        )

    def build_estimator(
        self, model_spec: ModelSpec
    ) -> HistGradientBoostingClassifier | HistGradientBoostingRegressor:
        params = self._params(model_spec)
        params.pop("task", None)
        params.setdefault("random_state", model_spec.seed)
        if model_spec.params.get("task") == "regression":
            return HistGradientBoostingRegressor(**params)
        return HistGradientBoostingClassifier(**params)

    def render_code(self, model_spec: ModelSpec) -> CodeFragment:
        task = str(model_spec.params.get("task", "binary_classification"))
        estimator = (
            "HistGradientBoostingRegressor"
            if task == "regression"
            else "HistGradientBoostingClassifier"
        )
        params = self._params(model_spec)
        params.pop("task", None)
        params.setdefault("random_state", model_spec.seed)
        return CodeFragment(
            imports=[f"from sklearn.ensemble import {estimator}"],
            constructor=f"{estimator}(**{params!r})",
            fit_call="model.fit(X_train, y_train)",
        )

    @staticmethod
    def _params(model_spec: ModelSpec) -> dict[str, Any]:
        params = dict(model_spec.params)
        for name in ("threads", "input_features", "dataset_rows"):
            params.pop(name, None)
        params.setdefault("max_iter", 150)
        params.setdefault("learning_rate", 0.08)
        params.setdefault("max_leaf_nodes", 15)
        params.setdefault("min_samples_leaf", 20)
        params.setdefault("early_stopping", True)
        return params

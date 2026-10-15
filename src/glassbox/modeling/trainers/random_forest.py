"""Resource-bounded Random Forest trainer for local tabular experiments."""

from __future__ import annotations

from typing import Any

from sklearn.ensemble import (  # type: ignore[import-untyped]
    RandomForestClassifier,
    RandomForestRegressor,
)

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.base import CodeFragment, Eligibility, TrainerFamily
from glassbox.profiling.models import DatasetProfile


class RandomForestTrainer:
    name = "random_forest"
    tasks = ("binary_classification", "multiclass_classification", "regression")
    family: TrainerFamily = "linear"
    supports_in_memory = True
    supports_out_of_core = False
    notes = "Bounded depth, leaf size and tree count; in-memory only."

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility:
        del problem
        features = max(len(profile.column_profiles) - 1, 1)
        estimate = self.estimate_memory_bytes(
            ModelSpec(
                name=self.name,
                params={"input_features": features, "n_estimators": 150},
            ),
            profile.rows,
        )
        allowed = int(budget.memory_gb * 1024**3 * 0.7)
        return Eligibility(
            ok=estimate <= allowed,
            reasons=(
                ["Random Forest estimate fits the 70% planning limit"]
                if estimate <= allowed
                else [f"Estimated peak {estimate} bytes exceeds {allowed} bytes"]
            ),
        )

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]:
        del profile
        return {
            "n_estimators": 150,
            "max_depth": 12,
            "min_samples_leaf": 2,
            "n_jobs": budget.threads,
        }

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int:
        features = max(int(spec.params.get("input_features", 50)), 1)
        trees = max(int(spec.params.get("n_estimators", 150)), 1)
        # Linear frame allowance plus a depth-capped worst-case node allowance.
        depth = max(int(spec.params.get("max_depth", 12)), 1)
        nodes_per_tree = min(2 ** (depth + 1) - 1, max(rows * 2 - 1, 1))
        return int(320 * 1024**2 + rows * features * 20 + trees * nodes_per_tree * 32)

    def build_estimator(
        self, model_spec: ModelSpec
    ) -> RandomForestClassifier | RandomForestRegressor:
        params = self._params(model_spec)
        params.pop("task", None)
        if model_spec.params.get("task") == "regression":
            return RandomForestRegressor(**params)
        return RandomForestClassifier(**params)

    def render_code(self, model_spec: ModelSpec) -> CodeFragment:
        task = str(model_spec.params.get("task", "binary_classification"))
        estimator = (
            "RandomForestRegressor"
            if task == "regression"
            else "RandomForestClassifier"
        )
        params = self._params(model_spec)
        params.pop("task", None)
        return CodeFragment(
            imports=[f"from sklearn.ensemble import {estimator}"],
            constructor=f"{estimator}(**{params!r})",
            fit_call="model.fit(X_train, y_train)",
        )

    @staticmethod
    def _params(model_spec: ModelSpec) -> dict[str, Any]:
        params = dict(model_spec.params)
        params.pop("input_features", None)
        params.pop("dataset_rows", None)
        params.setdefault("random_state", model_spec.seed)
        params.setdefault("n_jobs", model_spec.threads)
        params.setdefault("n_estimators", 150)
        params.setdefault("max_depth", 12)
        params.setdefault("min_samples_leaf", 2)
        return params

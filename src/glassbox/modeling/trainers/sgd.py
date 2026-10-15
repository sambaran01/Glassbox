"""Incremental binary-classification and regression trainers."""

from __future__ import annotations

from typing import Any

from sklearn.linear_model import (  # type: ignore[import-untyped]
    SGDClassifier,
    SGDRegressor,
)

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.base import CodeFragment, Eligibility, TrainerFamily
from glassbox.profiling.models import DatasetProfile


class SGDClassifierTrainer:
    name = "sgd_classifier"
    tasks = ("binary_classification",)
    family: TrainerFamily = "incremental"
    supports_in_memory = False
    supports_out_of_core = True
    notes = "Binary SGDClassifier trained with bounded partial_fit batches."

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility:
        del profile, budget
        ok = problem.task == "binary_classification"
        return Eligibility(
            ok=ok,
            reasons=(
                ["Binary classification supports incremental SGD"]
                if ok
                else ["SGDClassifier currently supports binary classification only"]
            ),
        )

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]:
        del profile, budget
        return {"loss": "log_loss"}

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int:
        del rows
        feature_count = int(spec.params.get("input_features", 128))
        batch_rows = int(spec.params.get("batch_rows", 4096))
        return 320 * 1024**2 + batch_rows * feature_count * 12

    def build_estimator(self, model_spec: ModelSpec) -> SGDClassifier:
        params = dict(model_spec.params)
        for key in ("task", "input_features", "dataset_rows", "loss"):
            params.pop(key, None)
        return SGDClassifier(loss="log_loss", random_state=model_spec.seed, **params)

    def render_code(self, model_spec: ModelSpec) -> CodeFragment:
        del model_spec
        return CodeFragment(
            imports=["from sklearn.linear_model import SGDClassifier"],
            constructor="SGDClassifier(loss='log_loss')",
            fit_call="model.partial_fit(X_batch, y_batch, classes=classes)",
        )


class SGDRegressorTrainer:
    name = "sgd_regressor"
    tasks = ("regression",)
    family: TrainerFamily = "incremental"
    supports_in_memory = False
    supports_out_of_core = True
    notes = "Squared-error SGDRegressor trained with bounded partial_fit batches."

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility:
        del profile, budget
        ok = problem.task == "regression"
        return Eligibility(
            ok=ok,
            reasons=(
                ["Regression supports incremental SGD"]
                if ok
                else ["SGDRegressor requires a regression problem"]
            ),
        )

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]:
        del profile, budget
        return {"loss": "squared_error"}

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int:
        del rows
        feature_count = int(spec.params.get("input_features", 128))
        batch_rows = int(spec.params.get("batch_rows", 4096))
        return 320 * 1024**2 + batch_rows * feature_count * 12

    def build_estimator(self, model_spec: ModelSpec) -> SGDRegressor:
        params = dict(model_spec.params)
        for key in ("task", "input_features", "dataset_rows", "loss"):
            params.pop(key, None)
        return SGDRegressor(
            loss="squared_error", random_state=model_spec.seed, **params
        )

    def render_code(self, model_spec: ModelSpec) -> CodeFragment:
        del model_spec
        return CodeFragment(
            imports=["from sklearn.linear_model import SGDRegressor"],
            constructor="SGDRegressor(loss='squared_error')",
            fit_call="model.partial_fit(X_batch, y_batch)",
        )

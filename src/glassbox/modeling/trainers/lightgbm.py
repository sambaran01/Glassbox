"""Deterministic LightGBM trainer with validation callbacks."""

from __future__ import annotations

from typing import Any

from lightgbm import LGBMClassifier, LGBMRegressor

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.base import CodeFragment, Eligibility, TrainerFamily
from glassbox.profiling.models import DatasetProfile


class LightGBMTrainer:
    name = "lightgbm"
    tasks = ("binary_classification", "multiclass_classification", "regression")
    family: TrainerFamily = "gbdt"
    supports_in_memory = True
    supports_out_of_core = True
    notes = (
        "Deterministic row-wise LightGBM; no class weights to preserve "
        "calibrated probabilities. Explicit OUT_OF_CORE plans use Sequence "
        "ingestion but still allocate native Dataset and histogram memory."
    )
    patience = 50

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility:
        return Eligibility(
            ok=True, reasons=["LightGBM in-memory training is supported"]
        )

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]:
        return {
            "n_estimators": 1000,
            "learning_rate": 0.05,
            "num_leaves": 31,
            "verbosity": -1,
            "deterministic": True,
            "force_row_wise": True,
            "num_threads": budget.threads,
            "seed": 42,
            "feature_fraction_seed": 42,
            "bagging_seed": 42,
            "data_random_seed": 42,
            "drop_seed": 42,
            "extra_seed": 42,
            "objective_seed": 42,
        }

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int:
        features = int(spec.params.get("input_features", 50))
        return int(rows * features * 12 + 320 * 1024**2)

    def build_estimator(self, model_spec: ModelSpec) -> LGBMClassifier | LGBMRegressor:
        params = dict(model_spec.params)
        task = str(params.pop("task", "binary_classification"))
        params.pop("input_features", None)
        params.pop("dataset_rows", None)
        params.setdefault("deterministic", True)
        params.setdefault("force_row_wise", True)
        params.setdefault("num_threads", model_spec.threads)
        for key in (
            "seed",
            "feature_fraction_seed",
            "bagging_seed",
            "data_random_seed",
            "drop_seed",
            "extra_seed",
            "objective_seed",
        ):
            params.setdefault(key, model_spec.seed)
        estimator: LGBMClassifier | LGBMRegressor
        estimator = (
            LGBMRegressor(**params)
            if task == "regression"
            else LGBMClassifier(**params)
        )
        return estimator

    def render_code(self, model_spec: ModelSpec) -> CodeFragment:
        task = str(model_spec.params.get("task", "binary_classification"))
        estimator = "LGBMRegressor" if task == "regression" else "LGBMClassifier"
        params = dict(model_spec.params)
        params.pop("input_features", None)
        params.pop("dataset_rows", None)
        params.pop("task", None)
        params.setdefault("deterministic", True)
        params.setdefault("force_row_wise", True)
        params.setdefault("num_threads", model_spec.threads)
        for key in (
            "seed",
            "feature_fraction_seed",
            "bagging_seed",
            "data_random_seed",
            "drop_seed",
            "extra_seed",
            "objective_seed",
        ):
            params.setdefault(key, model_spec.seed)
        patience = int(model_spec.early_stopping.get("patience", self.patience))
        imports = [f"from lightgbm import {estimator}"]
        extra: dict[str, Any] = {}
        fit_call = "model.fit(X_train, y_train)"
        if model_spec.early_stopping.get("enabled", False):
            imports.append("from lightgbm import early_stopping")
            extra = {
                "eval_X": "X_valid",
                "eval_y": "y_valid",
                "callbacks": [f"early_stopping({patience})"],
            }
            fit_call = (
                "model.fit(X_train, y_train, eval_X=X_valid, eval_y=y_valid, "
                f"callbacks=[early_stopping({patience})])"
            )
        return CodeFragment(
            imports=imports,
            constructor=f"{estimator}(**{params!r})",
            fit_call=fit_call,
            extra_kwargs=extra,
        )

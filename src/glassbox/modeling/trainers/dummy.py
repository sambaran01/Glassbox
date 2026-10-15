"""Constant baseline trainer."""

from __future__ import annotations

from typing import Any

from sklearn.dummy import (  # type: ignore[import-untyped]
    DummyClassifier,
    DummyRegressor,
)

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.base import CodeFragment, Eligibility, TrainerFamily
from glassbox.profiling.models import DatasetProfile


class DummyTrainer:
    name = "dummy"
    tasks = ("binary_classification", "multiclass_classification", "regression")
    family: TrainerFamily = "baseline"
    supports_in_memory = True
    supports_out_of_core = False
    notes = "Stratified/prior classification baseline or mean regression baseline."

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility:
        return Eligibility(
            ok=True, reasons=["Baseline is suitable for every supported task and size"]
        )

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]:
        return {"strategy": "mean" if profile.rows < 0 else "prior"}

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int:
        del rows
        # Hash verification still scans the source Parquet in the generated
        # process. Whole-process-tree measurements scale by about 100 bytes per
        # source row, on top of a 300 MiB imported-process baseline.
        source_rows = int(spec.params.get("dataset_rows", 0))
        return 300 * 1024**2 + source_rows * 100

    def build_estimator(
        self, model_spec: ModelSpec
    ) -> DummyClassifier | DummyRegressor:
        params = dict(model_spec.params)
        task = str(params.pop("task", "binary_classification"))
        params.pop("dataset_rows", None)
        params.pop("input_features", None)
        if task == "regression":
            return DummyRegressor(strategy=str(params.get("strategy", "mean")))
        strategy = str(params.get("strategy", "prior"))
        return DummyClassifier(strategy=strategy, random_state=model_spec.seed)

    def render_code(self, model_spec: ModelSpec) -> CodeFragment:
        task = str(model_spec.params.get("task", "binary_classification"))
        class_name = "DummyRegressor" if task == "regression" else "DummyClassifier"
        params = dict(model_spec.params)
        params.pop("task", None)
        params.pop("dataset_rows", None)
        params.pop("input_features", None)
        if task != "regression":
            params["random_state"] = model_spec.seed
        return CodeFragment(
            imports=[f"from sklearn.dummy import {class_name}"],
            constructor=f"{class_name}(**{params!r})",
            fit_call="model.fit(X_train, y_train)",
        )

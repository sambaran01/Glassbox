"""Small CPU decision-tree trainer demonstrating the public plugin contract."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.base import Eligibility
from glassbox.plugins.api import PluginMetadata
from glassbox.profiling.models import DatasetProfile


class TreeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    max_depth: int = Field(default=4, ge=1, le=12)
    min_samples_leaf: int = Field(default=2, ge=1, le=1000)
    task: Literal["binary_classification", "regression"] | None = None
    threads: int = Field(default=1, ge=1)
    seed: int = 42


class ExampleTreeTrainer:
    metadata = PluginMetadata(
        plugin_id="example_tree",
        kind="trainer",
        display_name="Example CPU decision tree",
        api_version=1,
        implementation_version="0.1.0",
        capabilities={
            "tasks": ["binary_classification", "regression"],
            "training_modes": ["IN_MEMORY"],
            "feature_types": ["numeric", "boolean"],
            "preprocessing": ["Glassbox approved preprocessing"],
            "search": False,
            "prediction": "sklearn fit/predict",
            "serialization": "joblib",
            "resource_estimation": True,
            "generated_execution": True,
            "replay": True,
        },
        configuration_schema=TreeConfig.model_json_schema(),
        required_dependencies=("scikit-learn",),
    )
    name = "example_tree"
    tasks = ("binary_classification", "regression")
    family = "gbdt"
    supports_in_memory = True
    supports_out_of_core = False
    notes = "CPU-only bounded decision tree; supports generated in-memory execution."

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        return TreeConfig.model_validate(config).model_dump()

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility:
        del profile, budget
        ok = problem.task in self.tasks
        return Eligibility(ok=ok, reasons=[] if ok else ["unsupported task"])

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]:
        del profile, budget
        return TreeConfig().model_dump()

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int:
        depth = int(spec.params.get("max_depth", 4))
        return 64 * 1024**2 + max(rows, 1) * min(2**depth, 4096) * 24

    def build_estimator(self, config: dict[str, Any]) -> Any:
        values = self.validate_config(config)
        values.pop("task", None)
        seed = int(values.pop("seed", 42))
        values.pop("threads", None)
        if config.get("task") == "regression":
            return DecisionTreeRegressor(random_state=seed, **values)
        if config.get("task") == "binary_classification":
            return DecisionTreeClassifier(random_state=seed, **values)
        raise ValueError("unsupported task")


plugin = ExampleTreeTrainer()

"""Typed contracts for installed Glassbox trainer and analyzer plugins.

Entry points return a plugin instance. Importing that instance executes
third-party Python code; registry listing deliberately does not load it.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

from glassbox.core.budget import ResourceBudget
from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.models import AnalysisResult
from glassbox.eda.planner import AnalyzerPlan
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.base import Eligibility
from glassbox.profiling.models import DatasetProfile

PLUGIN_API_VERSION = 1
PluginKind = Literal["trainer", "analyzer"]


class TrainerCapabilities(BaseModel):
    """Typed operational declarations required from trainer plugins."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tasks: tuple[str, ...] = Field(min_length=1)
    training_modes: tuple[Literal["IN_MEMORY", "OUT_OF_CORE"], ...] = Field(
        min_length=1
    )
    feature_types: tuple[str, ...] = Field(min_length=1)
    preprocessing: tuple[str, ...] = Field(min_length=1)
    search: bool
    prediction: str = Field(min_length=1)
    serialization: str = Field(min_length=1)
    resource_estimation: bool
    generated_execution: bool
    replay: bool


class AnalyzerCapabilities(BaseModel):
    """Typed input, output, determinism, and report declarations."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_types: tuple[str, ...] = Field(min_length=1)
    required_columns: tuple[str, ...] = ()
    output_schema: dict[str, Any]
    requires_target: bool
    resource_estimation: bool
    deterministic: bool
    report_integration: str = Field(min_length=1)


class PluginMetadata(BaseModel):
    """Stable identity and declared compatibility for one plugin."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    plugin_id: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    kind: PluginKind
    display_name: str = Field(min_length=1, max_length=160)
    api_version: int = Field(ge=1)
    implementation_version: str = Field(min_length=1, max_length=80)
    glassbox_requirement: str = "*"
    capabilities: TrainerCapabilities | AnalyzerCapabilities
    configuration_schema: dict[str, Any] = Field(default_factory=dict)
    required_dependencies: tuple[str, ...] = ()

    @model_validator(mode="after")
    def capabilities_match_kind(self) -> PluginMetadata:
        if self.kind == "trainer" and not isinstance(
            self.capabilities, TrainerCapabilities
        ):
            raise ValueError("trainer plugin requires TrainerCapabilities")
        if self.kind == "analyzer" and not isinstance(
            self.capabilities, AnalyzerCapabilities
        ):
            raise ValueError("analyzer plugin requires AnalyzerCapabilities")
        return self


class TrainerPlugin(Protocol):
    """A plugin trainer; estimator must implement sklearn fit/predict semantics."""

    metadata: PluginMetadata
    name: str
    tasks: tuple[str, ...]
    family: str
    supports_in_memory: bool
    supports_out_of_core: bool
    notes: str

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]: ...

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility: ...

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]: ...

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int: ...

    def build_estimator(self, config: dict[str, Any]) -> Any: ...


class AnalyzerPlugin(Protocol):
    """An analyzer plugin using Glassbox's bounded AnalysisContext contract."""

    metadata: PluginMetadata
    name: str
    version: str
    requires: tuple[str, ...]

    def estimate(self, context: AnalysisContext) -> Estimate: ...

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult: ...

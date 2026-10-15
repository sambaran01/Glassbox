"""Typed trainer contracts and rendered constructor fragments."""

from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.profiling.models import DatasetProfile

TrainerFamily = Literal["linear", "gbdt", "baseline", "incremental"]


class Eligibility(BaseModel):
    model_config = ConfigDict(frozen=True)

    ok: bool
    reasons: list[str] = Field(default_factory=list)


class CodeFragment(BaseModel):
    """Portable imports and code snippets generated from one ModelSpec."""

    model_config = ConfigDict(frozen=True)

    imports: list[str]
    constructor: str
    fit_call: str
    extra_kwargs: dict[str, Any] = Field(default_factory=dict)


class Trainer(Protocol):
    name: str
    tasks: tuple[str, ...]
    family: TrainerFamily
    supports_in_memory: bool
    supports_out_of_core: bool
    notes: str

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility: ...

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]: ...

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int: ...

    def build_estimator(self, model_spec: ModelSpec) -> Any: ...

    def render_code(self, model_spec: ModelSpec) -> CodeFragment: ...

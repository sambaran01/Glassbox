"""Analyzer interface, context and in-process registry."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from glassbox.core.budget import ResourceBudget
from glassbox.engine.protocol import DataEngine
from glassbox.engine.types import DatasetRef
from glassbox.ledger.ledger import Ledger
from glassbox.profiling.models import ColumnClassification, DatasetProfile

if TYPE_CHECKING:
    from glassbox.eda.models import AnalysisResult
    from glassbox.eda.planner import AnalyzerPlan


@dataclass(frozen=True)
class Estimate:
    mode: str
    est_seconds: float
    est_peak_bytes: int
    queries: int
    notes: str = ""


@dataclass
class AnalysisContext:
    engine: DataEngine
    dataset_ref: DatasetRef
    dataset_hash: str
    profile: DatasetProfile
    classification: list[ColumnClassification]
    budget: ResourceBudget
    config: dict[str, Any]
    deadline: float
    ledger: Ledger
    storage: Any | None = None
    target: str | None = None


class Analyzer(Protocol):
    name: str
    version: str
    requires: tuple[str, ...]

    def estimate(self, context: AnalysisContext) -> Estimate: ...

    def run(
        self, context: AnalysisContext, plan: "AnalyzerPlan"
    ) -> "AnalysisResult": ...


class AnalyzerRegistry:
    """Explicit analyzer registry; plugin loading is deferred to M5."""

    def __init__(self) -> None:
        self._analyzers: dict[str, Analyzer] = {}

    def register(self, analyzer: Analyzer) -> None:
        if analyzer.name in self._analyzers:
            raise ValueError(f"Analyzer already registered: {analyzer.name}")
        self._analyzers[analyzer.name] = analyzer

    def get(self, name: str) -> Analyzer:
        return self._analyzers[name]

    def list(self) -> list[Analyzer]:
        return list(self._analyzers.values())

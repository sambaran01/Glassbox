"""Profile-free measured dispatch for the numerical and categorical analyzers."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from benchmarks.modeling_scenarios import _CountingEngine
from glassbox.core.budget import ResourceBudget
from glassbox.eda.analyzer import AnalysisContext
from glassbox.eda.analyzers import CategoricalAnalyzer, NumericalAnalyzer
from glassbox.eda.planner import plan_analyses
from glassbox.eda.scheduler import run_analyses
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ingest.hashing import source_sha256
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger
from glassbox.storage.local import LocalDatasetStorage


def run_eda_scenario(
    scenario: str,
    raw_engine: DuckDBEngine,
    dataset: DatasetRef,
    budget: ResourceBudget,
    cache_dir: Path,
    target: str | None = None,
) -> dict[str, object]:
    """Run profile/classification as setup, then measure analysis planning/run."""
    if scenario not in {"eda_numerical", "eda_categorical", "eda_all"}:
        raise ValueError(f"Unknown EDA scenario: {scenario}")
    cache = LocalDatasetStorage(cache_dir)
    engine = _CountingEngine(raw_engine)
    ledger = Ledger(InMemoryLedgerStore(), "benchmark-eda")
    identity = source_sha256(dataset.path)
    setup_started = time.perf_counter()
    profile = profile_dataset(
        engine,
        dataset,
        ledger,
        ProfilerConfig(),
        budget,
        storage=cache,
        dataset_hash=identity,
    )
    if target is None:
        target = next(
            (
                item.name
                for item in profile.column_profiles
                if item.name in {"churn", "price"}
            ),
            None,
        )
    classes = classify_columns(
        profile,
        ClassifierConfig(),
        target=target,
        engine=engine,
        dataset_ref=dataset,
        storage=cache,
    )
    profile = write_classification_ledger(
        ledger, profile, classes, engine, dataset, storage=cache
    )
    setup_seconds = time.perf_counter() - setup_started
    selected = {
        "eda_numerical": [NumericalAnalyzer],
        "eda_categorical": [CategoricalAnalyzer],
        "eda_all": [NumericalAnalyzer, CategoricalAnalyzer],
    }[scenario]
    analyzers = [factory() for factory in selected]
    context = AnalysisContext(
        engine=engine,
        dataset_ref=dataset,
        dataset_hash=identity,
        profile=profile,
        classification=classes,
        budget=budget,
        config={
            "analyzers_by_name": {item.name: item for item in analyzers},
            "config_hash": hashlib.sha256(scenario.encode()).hexdigest(),
            "force": True,
        },
        deadline=time.monotonic() + 600,
        ledger=ledger,
        storage=cache,
        target=target,
    )
    query_before = engine.query_count
    started = time.perf_counter()
    plan = plan_analyses(analyzers, context)
    bundle = run_analyses(plan, context)
    wall_seconds = time.perf_counter() - started
    return {
        "scenario": scenario,
        "status": "succeeded",
        "rows_processed": profile.rows,
        "setup_seconds_unmeasured": setup_seconds,
        "wall_seconds": wall_seconds,
        "operation_seconds": wall_seconds,
        "queries": engine.query_count - query_before,
        "estimates": [
            {
                "analyzer": item.analyzer,
                "mode": item.mode.value,
                "est_seconds": item.estimate.est_seconds,
                "est_peak_bytes": item.estimate.est_peak_bytes,
                "queries": item.estimate.queries,
                "reason": item.reason,
            }
            for item in plan.items
        ],
        "analyzers": [item.model_dump(mode="json") for item in bundle.results],
        "columns_analyzed": sum(item.columns_analyzed for item in bundle.results),
        "modes": {item.analyzer: item.mode.value for item in bundle.results},
    }

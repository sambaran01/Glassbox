"""Profile-free measured dispatch for the numerical and categorical analyzers."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from benchmarks.modeling_scenarios import _CountingEngine
from glassbox.core.budget import ResourceBudget
from glassbox.eda.analyzer import AnalysisContext
from glassbox.eda.analyzers import (
    CategoricalAnalyzer,
    CorrelationAnalyzer,
    DatetimeAnalyzer,
    LeakageAnalyzer,
    NumericalAnalyzer,
    QualityAnalyzer,
    TargetAnalyzer,
)
from glassbox.eda.planner import plan_analyses
from glassbox.eda.scheduler import run_analyses
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import AggSpec, DatasetRef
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
    factories = {
        "numerical": NumericalAnalyzer,
        "categorical": CategoricalAnalyzer,
        "datetime": DatetimeAnalyzer,
        "target": TargetAnalyzer,
        "quality": QualityAnalyzer,
        "correlation": CorrelationAnalyzer,
        "leakage": LeakageAnalyzer,
    }
    selections = {
        "eda_numerical": ["numerical"],
        "eda_categorical": ["categorical"],
        "eda_datetime": ["datetime"],
        "eda_target": ["target"],
        "eda_quality": ["quality"],
        "eda_correlation": ["correlation"],
        "eda_leakage": ["leakage"],
        "eda_advanced": ["datetime", "target", "quality", "correlation"],
        "eda_all": list(factories),
    }
    if scenario not in selections:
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
    selected = selections[scenario]
    analyzers = [factories[name]() for name in selected]
    target_problem = None
    target_problem_error = None
    if target and ("target" in selected or "leakage" in selected):
        try:
            target_profile = next(
                item for item in profile.column_profiles if item.name == target
            )
            target_counts = None
            if (
                target_profile.distinct_count is not None
                and target_profile.distinct_count <= 100
            ):
                grouped = engine.aggregate(
                    dataset,
                    [AggSpec(func="count", column=target, alias="count")],
                    [target],
                )
                target_counts = {
                    row[target]: int(row["count"]) for row in grouped.to_pylist()
                }
            from glassbox.modeling.problem import detect_problem

            target_problem = detect_problem(
                profile,
                classes,
                target,
                ledger=ledger,
                target_counts=target_counts,
            ).model_dump(mode="json")
        except Exception as exc:
            target_problem_error = f"{type(exc).__name__}: {exc}"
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
            "force": False,
            "target_problem": target_problem,
            "target_problem_error": target_problem_error,
            "leakage_seed": 42,
            "leakage_patterns": ["post_*", "refund_*"],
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
    result_by_name = {item.analyzer: item for item in bundle.results}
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
                "actual_wall_seconds": next(
                    (
                        result.timings.get("wall_seconds")
                        for result in bundle.results
                        if result.analyzer == item.analyzer
                    ),
                    None,
                ),
                "cache_hit": any(
                    result.analyzer == item.analyzer
                    and "cache_read_seconds" in result.timings
                    for result in bundle.results
                ),
                "findings": next(
                    (
                        len(result.findings)
                        for result in bundle.results
                        if result.analyzer == item.analyzer
                    ),
                    0,
                ),
                "sample_rows": _sample_rows(result_by_name.get(item.analyzer)),
                "sampling_fraction": (
                    _sample_rows(result_by_name.get(item.analyzer))
                    / max(profile.rows, 1)
                    if _sample_rows(result_by_name.get(item.analyzer)) is not None
                    else None
                ),
                "evaluated_pairs": next(
                    (
                        result.columns.get("associations", {}).get("evaluated_pairs")
                        for result in bundle.results
                        if result.analyzer == "correlation"
                    ),
                    None,
                )
                if item.analyzer == "correlation"
                else None,
            }
            for item in plan.items
        ],
        "analyzers": [item.model_dump(mode="json") for item in bundle.results],
        "columns_analyzed": sum(item.columns_analyzed for item in bundle.results),
        "modes": {item.analyzer: item.mode.value for item in bundle.results},
        "cache_hits": {
            item.analyzer: "cache_read_seconds" in item.timings
            for item in bundle.results
        },
    }


def _sample_rows(result: object) -> int | None:
    if result is None:
        return None
    columns = getattr(result, "columns", {})
    timings = getattr(result, "timings", {})
    if isinstance(timings, dict) and isinstance(
        timings.get("sample_rows"), (int, float)
    ):
        return int(timings["sample_rows"])
    if not isinstance(columns, dict):
        return None
    associations = columns.get("associations")
    if isinstance(associations, dict) and isinstance(
        associations.get("sample_rows"), int
    ):
        return associations["sample_rows"]
    for value in columns.values():
        if not isinstance(value, dict):
            continue
        for key in ("sample_rows", "missingness_sample_rows"):
            if isinstance(value.get(key), int):
                return value[key]
    return None

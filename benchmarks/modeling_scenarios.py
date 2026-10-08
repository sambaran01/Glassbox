"""Benchmark problem planning and preprocessing operations."""

from __future__ import annotations

import time

import pyarrow as pa

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import ResourceEstimateError
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import AggSpec, DatasetRef, DuplicateCount
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.modeling.preprocessing.builder import build_preprocessor
from glassbox.modeling.preprocessing.loader import load_features
from glassbox.modeling.preprocessing.planner import (
    estimate_memory_bytes,
    plan_preprocessing,
)
from glassbox.modeling.preprocessing.spec import ModelFamily, PreprocessingConfig
from glassbox.modeling.problem import ProblemConfig, detect_problem
from glassbox.modeling.split import SplitSpec, make_split, resolve_split_strategy
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger


class _CountingEngine:
    """Count calls crossing the DataEngine API while delegating operations."""

    def __init__(self, engine: DuckDBEngine) -> None:
        self.engine = engine
        self.query_count = 0

    def schema(self, ds: DatasetRef) -> list[tuple[str, str]]:
        self.query_count += 1
        return self.engine.schema(ds)

    def row_count(self, ds: DatasetRef) -> int:
        self.query_count += 1
        return self.engine.row_count(ds)

    def aggregate(
        self, ds: DatasetRef, specs: list[AggSpec], group_by: list[str] | None = None
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.aggregate(ds, specs, group_by)

    def sample(
        self, ds: DatasetRef, fraction: float, seed: int, stratify_on: str | None = None
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.sample(ds, fraction, seed, stratify_on)

    def to_arrow(
        self, ds: DatasetRef, columns: list[str] | None = None, limit: int | None = None
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.to_arrow(ds, columns, limit)

    def duplicate_row_count(
        self, ds: DatasetRef, columns: list[str] | None = None
    ) -> DuplicateCount:
        self.query_count += 1
        return self.engine.duplicate_row_count(ds, columns)

    def top_values(self, ds: DatasetRef, column: str, k: int) -> pa.Table:
        self.query_count += 1
        return self.engine.top_values(ds, column, k)

    def top_value_share(self, ds: DatasetRef, column: str) -> float:
        self.query_count += 1
        return self.engine.top_value_share(ds, column)


def run_modeling_scenario(
    scenario: str,
    engine: DuckDBEngine,
    dataset: DatasetRef,
    family: ModelFamily,
    budget: ResourceBudget,
) -> dict[str, object]:
    """Run plan, projected load, or train-only fit/transform measurement."""
    if scenario not in {"plan", "load_features", "fit_transform"}:
        raise ValueError(f"Unknown modeling scenario: {scenario}")
    started = time.perf_counter()
    counter = _CountingEngine(engine)
    ledger = Ledger(InMemoryLedgerStore(), f"bench-{scenario}")
    profile = profile_dataset(counter, dataset, ledger, ProfilerConfig(), budget)
    classifications = classify_columns(
        profile,
        ClassifierConfig(),
        target=(
            "churn"
            if any(item.name == "churn" for item in profile.column_profiles)
            else "price"
        ),
        engine=counter,
        dataset_ref=dataset,
    )
    profile = write_classification_ledger(
        ledger, profile, classifications, counter, dataset
    )
    target = (
        "churn"
        if any(item.name == "churn" for item in profile.column_profiles)
        else "price"
    )
    target_counts_table = counter.aggregate(
        dataset,
        [AggSpec(func="count", column=target, alias="count")],
        group_by=[target],
    )
    target_counts = {
        str(row[target]): int(row["count"]) for row in target_counts_table.to_pylist()
    }
    problem = detect_problem(
        profile,
        classifications,
        target,
        ledger=ledger,
        config=ProblemConfig(),
        target_counts=target_counts,
    )
    preprocessing = plan_preprocessing(
        profile, classifications, problem, family, PreprocessingConfig(), ledger=ledger
    )
    estimate = estimate_memory_bytes(preprocessing, profile.rows, profile)
    result: dict[str, object] = {
        "scenario": scenario,
        "rows_processed": profile.rows,
        "columns": profile.columns,
        "feature_count": len(preprocessing.included_columns),
        "memory_estimate_bytes": estimate,
        "family": family,
        "query_count": counter.query_count,
    }
    if scenario != "plan":
        try:
            X, y, _ = load_features(
                counter,
                dataset,
                preprocessing,
                problem,
                profile=profile,
                budget=budget,
            )
        except ResourceEstimateError as exc:
            result.update(
                {
                    "status": "refused_memory_estimate",
                    "memory_check_error": str(exc),
                    "operation_seconds": time.perf_counter() - started,
                }
            )
            return result
        result.update({"loaded_rows": len(X), "target_rows": len(y)})
        if scenario == "fit_transform":
            labels = y.to_numpy()
            resolution = resolve_split_strategy(
                labels, SplitSpec(), task=problem.task, ledger=ledger
            )
            split = make_split(labels, resolution.spec, run_id="bench-fit-transform")
            train = X.iloc[split.train_indices]
            transformed = build_preprocessor(preprocessing).fit_transform(train)
            result.update(
                {
                    "train_rows": len(train),
                    "transformed_features": int(transformed.shape[1]),
                    "actual_train_frame_bytes": int(
                        train.memory_usage(deep=True).sum()
                    ),
                }
            )
        else:
            result["actual_loaded_frame_bytes"] = int(X.memory_usage(deep=True).sum())
    result["operation_seconds"] = time.perf_counter() - started
    return result

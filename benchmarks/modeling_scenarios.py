"""Benchmark problem planning and preprocessing operations."""

from __future__ import annotations

import hashlib
import time

import numpy as np
import pyarrow as pa

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import ResourceEstimateError
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import AggSpec, DatasetRef, DuplicateCount
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.modeling.preprocessing.builder import build_preprocessor
from glassbox.modeling.preprocessing.loader import load_features
from glassbox.modeling.preprocessing.memory import choose_training_mode
from glassbox.modeling.preprocessing.planner import (
    estimate_memory_bytes,
    plan_preprocessing,
)
from glassbox.modeling.preprocessing.spec import ModelFamily, PreprocessingConfig
from glassbox.modeling.problem import ProblemConfig, detect_problem
from glassbox.modeling.split import (
    SplitSpec,
    make_split,
    nested_training_sample,
    resolve_split_strategy,
)
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger
from glassbox.profiling.timing import StageTiming, measure_stage
from glassbox.storage.local import LocalDatasetStorage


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

    def sample_columns(
        self,
        ds: DatasetRef,
        fraction: float,
        seed: int,
        columns: list[str],
        stratify_on: str | None = None,
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.sample_columns(ds, fraction, seed, columns, stratify_on)

    def to_arrow(
        self, ds: DatasetRef, columns: list[str] | None = None, limit: int | None = None
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.to_arrow(ds, columns, limit)

    def to_arrow_rows(
        self, ds: DatasetRef, columns: list[str], row_indices: pa.Array
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.to_arrow_rows(ds, columns, row_indices)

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

    def histogram(
        self, ds: DatasetRef, column: str, bins: int, lo: float, hi: float
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.histogram(ds, column, bins, lo, hi)

    def outlier_counts(
        self, ds: DatasetRef, column: str, bounds: list[tuple[float, float]]
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.outlier_counts(ds, column, bounds)

    def mad(self, ds: DatasetRef, column: str, median: float) -> float | None:
        self.query_count += 1
        return self.engine.mad(ds, column, median)

    def category_stats(
        self, ds: DatasetRef, column: str, top_k: int, rare_threshold: int
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.category_stats(ds, column, top_k, rare_threshold)

    def category_stats_sample(
        self,
        ds: DatasetRef,
        column: str,
        top_k: int,
        rare_threshold: int,
        fraction: float,
        seed: int,
        stratify_on: str | None = None,
    ) -> pa.Table:
        self.query_count += 1
        return self.engine.category_stats_sample(
            ds, column, top_k, rare_threshold, fraction, seed, stratify_on
        )


def run_modeling_scenario(
    scenario: str,
    engine: DuckDBEngine,
    dataset: DatasetRef,
    family: ModelFamily,
    budget: ResourceBudget,
    cache: LocalDatasetStorage | None = None,
    dataset_hash: str | None = None,
) -> dict[str, object]:
    """Run plan, projected load, or train-only fit/transform measurement."""
    if scenario not in {"plan", "load_features", "fit_transform", "plan_end_to_end"}:
        raise ValueError(f"Unknown modeling scenario: {scenario}")
    started = time.perf_counter()
    stages: dict[str, StageTiming] = {}
    object_sizes: dict[str, int] = {}
    counter = _CountingEngine(engine)
    ledger = Ledger(InMemoryLedgerStore(), f"bench-{scenario}")
    stat = dataset.path.stat()
    identity = (
        dataset_hash
        or hashlib.sha256(
            f"{dataset.path.resolve()}:{stat.st_size}:{stat.st_mtime_ns}".encode()
        ).hexdigest()
    )
    with measure_stage(stages, "profile"):
        profile = profile_dataset(
            counter,
            dataset,
            ledger,
            ProfilerConfig(),
            budget,
            storage=cache,
            dataset_hash=identity,
        )
    with measure_stage(stages, "classification"):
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
            storage=cache,
        )
    with measure_stage(stages, "classification_ledger"):
        profile = write_classification_ledger(
            ledger, profile, classifications, counter, dataset, storage=cache
        )
    target = (
        "churn"
        if any(item.name == "churn" for item in profile.column_profiles)
        else "price"
    )
    with measure_stage(stages, "problem_detection"):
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
    with measure_stage(stages, "plan"):
        preprocessing = plan_preprocessing(
            profile,
            classifications,
            problem,
            family,
            PreprocessingConfig(),
            ledger=ledger,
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
        "setup_seconds": time.perf_counter() - started,
    }
    if scenario in {"load_features", "fit_transform"}:
        try:
            if scenario == "load_features":
                X, y, _ = load_features(
                    counter,
                    dataset,
                    preprocessing,
                    problem,
                    profile=profile,
                    budget=budget,
                    timings=stages,
                    object_sizes=object_sizes,
                )
            else:
                with measure_stage(stages, "split"):
                    label_table = counter.to_arrow(dataset, columns=[target])
                    label_series = label_table.to_pandas()[target]
                    non_null_rows = np.flatnonzero(
                        label_series.notna().to_numpy()
                    ).astype(np.int64)
                    labels = label_series.dropna().to_numpy()
                    resolution = resolve_split_strategy(
                        labels, SplitSpec(), task=problem.task, ledger=ledger
                    )
                    split = make_split(
                        labels, resolution.spec, run_id="bench-fit-transform"
                    )
                    preprocessing, used_rows, estimate = choose_training_mode(
                        preprocessing,
                        profile,
                        len(split.train_indices),
                        budget,
                        ledger=ledger,
                    )
                    result["memory_estimate_bytes"] = estimate
                    result["training_mode"] = preprocessing.training_mode
                    result["training_rows_used"] = used_rows
                    selected_train = nested_training_sample(
                        split.train_indices,
                        labels,
                        used_rows,
                        resolution.spec.seed,
                        stratified=resolution.spec.strategy == "stratified",
                    )
                    train_rows = non_null_rows[selected_train]
                    valid_rows = non_null_rows[split.valid_indices]
                    test_rows = non_null_rows[
                        split.test_set.access("bench-fit-transform")
                    ]
                    del label_table, label_series, labels
                X, y, _ = load_features(
                    counter,
                    dataset,
                    preprocessing,
                    problem,
                    profile=profile,
                    budget=budget,
                    timings=stages,
                    object_sizes=object_sizes,
                    row_indices=train_rows,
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
            train = X
            transformer = build_preprocessor(preprocessing)
            with measure_stage(stages, "fit_transform_groups"):
                transformer.fit(train)
            del X
            with measure_stage(stages, "transform_train"):
                transformed = transformer.transform(train)
            train_matrix_bytes = int(
                getattr(transformed, "nbytes", 0)
                or getattr(getattr(transformed, "values", None), "nbytes", 0)
            )
            del transformed, train
            del y
            valid, _, _ = load_features(
                counter,
                dataset,
                preprocessing,
                problem,
                profile=profile,
                budget=budget,
                timings=stages,
                row_indices=valid_rows,
            )
            for start in range(0, len(valid), 50_000):
                with measure_stage(stages, "transform_valid"):
                    valid_result = transformer.transform(
                        valid.iloc[start : start + 50_000]
                    )
                del valid_result
            del valid
            test, _, _ = load_features(
                counter,
                dataset,
                preprocessing,
                problem,
                profile=profile,
                budget=budget,
                timings=stages,
                row_indices=test_rows,
            )
            for start in range(0, len(test), 50_000):
                with measure_stage(stages, "transform_test"):
                    test_result = transformer.transform(
                        test.iloc[start : start + 50_000]
                    )
                del test_result
            del test
            result.update(
                {
                    "train_rows": len(train_rows),
                    "transformed_features": len(transformer.get_feature_names_out()),
                    "transformed_nbytes": train_matrix_bytes,
                    "actual_train_frame_bytes": object_sizes.get("raw_frame_bytes", 0),
                }
            )
        else:
            result["actual_loaded_frame_bytes"] = int(X.memory_usage(deep=True).sum())
    result["object_sizes"] = object_sizes
    selected_stage_names = (
        list(stages)
        if scenario == "plan_end_to_end"
        else ["plan"]
        if scenario == "plan"
        else [
            name
            for name in stages
            if name
            in {
                "engine_read_to_arrow",
                "arrow_to_pandas",
                "row_selection",
                "dtype_casts",
            }
            or (
                scenario == "fit_transform"
                and name
                in {
                    "split",
                    "fit_transform_groups",
                    "transform_train",
                    "transform_valid",
                    "transform_test",
                }
            )
        ]
    )
    result["operation_seconds"] = sum(
        stages[name].wall_seconds for name in selected_stage_names
    )
    result["stages"] = {
        name: value.model_dump(mode="json") for name, value in stages.items()
    }
    return result

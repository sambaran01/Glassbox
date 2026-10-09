"""Single-process model-training benchmark operation (not a runtime trainer path)."""

from __future__ import annotations

import hashlib
import inspect
import time
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa

from glassbox.core.budget import ResourceBudget
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import AggSpec, DatasetRef
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.modeling.evaluation import compute_metrics
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.preprocessing.builder import build_preprocessor
from glassbox.modeling.preprocessing.loader import load_features
from glassbox.modeling.preprocessing.memory import choose_training_mode
from glassbox.modeling.preprocessing.planner import plan_preprocessing
from glassbox.modeling.preprocessing.spec import PreprocessingConfig
from glassbox.modeling.problem import ProblemConfig, detect_problem
from glassbox.modeling.split import (
    SplitSpec,
    make_split,
    nested_training_sample,
    resolve_split_strategy,
)
from glassbox.modeling.trainers import default_registry
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger
from glassbox.profiling.timing import StageTiming, measure_stage
from glassbox.storage.local import LocalDatasetStorage


class _Counter:
    def __init__(self, engine: DuckDBEngine) -> None:
        self.engine = engine
        self.query_count = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self.engine, name)

    def aggregate(self, *args: Any, **kwargs: Any) -> pa.Table:
        self.query_count += 1
        return self.engine.aggregate(*args, **kwargs)

    def schema(self, *args: Any, **kwargs: Any) -> Any:
        self.query_count += 1
        return self.engine.schema(*args, **kwargs)

    def row_count(self, *args: Any, **kwargs: Any) -> Any:
        self.query_count += 1
        return self.engine.row_count(*args, **kwargs)

    def sample(self, *args: Any, **kwargs: Any) -> Any:
        self.query_count += 1
        return self.engine.sample(*args, **kwargs)

    def to_arrow(self, *args: Any, **kwargs: Any) -> pa.Table:
        self.query_count += 1
        return self.engine.to_arrow(*args, **kwargs)

    def to_arrow_rows(self, *args: Any, **kwargs: Any) -> pa.Table:
        self.query_count += 1
        return self.engine.to_arrow_rows(*args, **kwargs)

    def duplicate_row_count(self, *args: Any, **kwargs: Any) -> Any:
        self.query_count += 1
        return self.engine.duplicate_row_count(*args, **kwargs)

    def top_values(self, *args: Any, **kwargs: Any) -> pa.Table:
        self.query_count += 1
        return self.engine.top_values(*args, **kwargs)

    def top_value_share(self, *args: Any, **kwargs: Any) -> float:
        self.query_count += 1
        return self.engine.top_value_share(*args, **kwargs)


def _positive_index(model: Any, positive_class: str | None) -> int:
    for index, value in enumerate(model.classes_):
        if str(value) == positive_class:
            return index
    return len(model.classes_) - 1


def run_train_model(
    engine: DuckDBEngine,
    dataset: DatasetRef,
    model_name: str,
    budget: ResourceBudget,
    profile_cache: LocalDatasetStorage,
    *,
    temp_dir: Path,
) -> dict[str, Any]:
    """Prepare the cached plan, then time one model fit and validation score."""
    if model_name not in {"dummy", "logistic", "lightgbm"}:
        raise ValueError(f"Unsupported benchmark model {model_name!r}")
    counter = _Counter(engine)
    ledger = Ledger(InMemoryLedgerStore(), f"bench-train-{model_name}")
    stat = dataset.path.stat()
    identity = hashlib.sha256(
        f"{dataset.path.resolve()}:{stat.st_size}:{stat.st_mtime_ns}".encode()
    ).hexdigest()
    profile = profile_dataset(
        counter,
        dataset,
        ledger,
        ProfilerConfig(),
        budget,
        storage=profile_cache,
        dataset_hash=identity,
    )
    classifications = classify_columns(
        profile,
        ClassifierConfig(),
        target="churn",
        engine=counter,
        dataset_ref=dataset,
        storage=profile_cache,
    )
    profile = write_classification_ledger(
        ledger,
        profile,
        classifications,
        counter,
        dataset,
        storage=profile_cache,
    )
    count_table = counter.aggregate(
        dataset,
        [AggSpec(func="count", column="churn", alias="count")],
        group_by=["churn"],
    )
    target_counts = {
        str(row["churn"]): int(row["count"]) for row in count_table.to_pylist()
    }
    problem = detect_problem(
        profile,
        classifications,
        "churn",
        ledger=ledger,
        config=ProblemConfig(),
        target_counts=target_counts,
    )
    plan_family = "gbdt" if model_name == "lightgbm" else "linear"
    preprocessing = plan_preprocessing(
        profile,
        classifications,
        problem,
        plan_family,
        PreprocessingConfig(),
        overrides={"refund_status": "exclude", "post_event_date": "exclude"},
        ledger=ledger,
    )
    labels_table = counter.to_arrow(dataset, columns=[problem.target])
    labels_series = labels_table.to_pandas()[problem.target]
    nonnull_rows = np.flatnonzero(labels_series.notna().to_numpy()).astype(np.int64)
    labels = labels_series.dropna().to_numpy()
    resolution = resolve_split_strategy(labels, SplitSpec(seed=42), task=problem.task)
    split = make_split(labels, resolution.spec, run_id=f"bench-{model_name}")
    trainer = default_registry().get(model_name)
    params = trainer.default_params(profile, budget)
    params["task"] = problem.task
    if model_name == "dummy":
        params["strategy"] = "prior"
    model_spec = ModelSpec(
        name=model_name,
        params=params,
        seed=42,
        threads=budget.threads,
        early_stopping={"enabled": model_name == "lightgbm", "patience": 50},
    )
    preprocessing, rows_used, preprocessing_estimate = choose_training_mode(
        preprocessing,
        profile,
        len(split.train_indices),
        budget,
        ledger=ledger,
    )
    train_selection = nested_training_sample(
        split.train_indices,
        labels,
        rows_used,
        42,
        stratified=resolution.spec.strategy == "stratified",
    )
    train_rows = nonnull_rows[train_selection]
    valid_rows = nonnull_rows[split.valid_indices]
    timings: dict[str, StageTiming] = {}
    sizes: dict[str, int] = {}
    started = time.perf_counter()
    with measure_stage(timings, "load_train", interval_seconds=0.005):
        X_train, y_train, _ = load_features(
            counter,
            dataset,
            preprocessing,
            problem,
            profile=profile,
            budget=budget,
            row_indices=train_rows,
            timings=timings,
            object_sizes=sizes,
        )
    with measure_stage(timings, "fit_preprocessor", interval_seconds=0.005):
        preprocessor = build_preprocessor(preprocessing)
        preprocessor.fit(X_train, y_train)
    with measure_stage(timings, "transform_train", interval_seconds=0.005):
        X_train_transformed = preprocessor.transform(X_train)
    del X_train
    with measure_stage(timings, "load_valid", interval_seconds=0.005):
        X_valid, y_valid, _ = load_features(
            counter,
            dataset,
            preprocessing,
            problem,
            profile=profile,
            budget=budget,
            row_indices=valid_rows,
            timings=timings,
            object_sizes=sizes,
        )
    with measure_stage(timings, "transform_valid", interval_seconds=0.005):
        X_valid_transformed = preprocessor.transform(X_valid)
    del X_valid
    model = trainer.build_estimator(model_spec)
    warning_messages: list[str] = []
    with measure_stage(timings, "fit_model", interval_seconds=0.005):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            if model_name == "lightgbm":
                from lightgbm import early_stopping

                if "eval_X" in inspect.signature(model.fit).parameters:
                    model.fit(
                        X_train_transformed,
                        y_train,
                        eval_X=X_valid_transformed,
                        eval_y=y_valid,
                        callbacks=[early_stopping(50, verbose=False)],
                    )
                else:
                    model.fit(
                        X_train_transformed,
                        y_train,
                        eval_set=[(X_valid_transformed, y_valid)],
                        callbacks=[early_stopping(50, verbose=False)],
                    )
            else:
                model.fit(X_train_transformed, y_train)
            warning_messages = [str(item.message) for item in caught]
    with measure_stage(timings, "predict_valid", interval_seconds=0.005):
        prediction = model.predict(X_valid_transformed)
        score: Any = None
        if problem.task != "regression" and hasattr(model, "predict_proba"):
            probabilities = model.predict_proba(X_valid_transformed)
            score = probabilities[:, _positive_index(model, problem.positive_class)]
        metrics = compute_metrics(
            problem.task,
            y_valid,
            prediction,
            score,
            positive_class=(
                model.classes_[_positive_index(model, problem.positive_class)]
                if problem.task != "regression"
                else None
            ),
        )
    model_estimate = trainer.estimate_memory_bytes(model_spec, rows_used)
    estimate = max(preprocessing_estimate, model_estimate)
    elapsed = time.perf_counter() - started
    return {
        "scenario": "train_model",
        "model": model_name,
        "family": plan_family,
        "rows_processed": profile.rows,
        "train_rows_used": rows_used,
        "training_mode": preprocessing.training_mode,
        "feature_count": len(preprocessor.get_feature_names_out()),
        "memory_estimate_bytes": estimate,
        "preprocessing_estimate_bytes": preprocessing_estimate,
        "trainer_estimate_bytes": model_estimate,
        "validation_metrics": metrics,
        "primary_metric": problem.primary_metric,
        "operation_seconds": elapsed,
        "query_count": counter.query_count,
        "stage_timings": {
            name: timing.model_dump(mode="json") for name, timing in timings.items()
        },
        "object_sizes": sizes,
        "train_transformed_bytes": int(getattr(X_train_transformed, "nbytes", 0)),
        "valid_transformed_bytes": int(getattr(X_valid_transformed, "nbytes", 0)),
        "warnings": warning_messages,
        "temp_dir": str(temp_dir),
    }

"""Generated-data training smoke kept in tests, never used as a runtime path."""

from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pytest
from benchmarks.generate import generate
from sklearn.metrics import average_precision_score  # type: ignore[import-untyped]

from glassbox.core.budget import ResourceBudget
from glassbox.core.settings import Settings
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import AggSpec, DatasetRef
from glassbox.experiments.compare import compare_runs
from glassbox.ingest.registry import ingest_dataset
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.modeling.evaluation import compute_metrics
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.preprocessing.builder import build_preprocessor
from glassbox.modeling.preprocessing.loader import load_features
from glassbox.modeling.preprocessing.memory import choose_training_mode
from glassbox.modeling.preprocessing.planner import plan_preprocessing
from glassbox.modeling.preprocessing.spec import PreprocessingConfig
from glassbox.modeling.problem import ProblemConfig, detect_problem
from glassbox.modeling.split import SplitSpec, make_split, resolve_split_strategy
from glassbox.modeling.trainers import default_registry
from glassbox.modeling.trainers.logistic import LogisticTrainer
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.storage.local import LocalDatasetStorage


@pytest.mark.slow
def test_generated_binary_train_compare_with_and_without_leaky_columns(
    tmp_path: Path,
) -> None:
    source = generate(rows=20_000, cols=50, seed=42, out=tmp_path / "generated.parquet")
    settings = Settings(home=tmp_path / "home")
    storage = LocalDatasetStorage(settings.home)
    budget = ResourceBudget(memory_gb=2, threads=2, time_minutes=30)
    report = ingest_dataset(source, storage, settings, budget)
    dataset = DatasetRef(
        path=storage.dataset_path(report.dataset_hash) / "data.parquet"
    )
    ledger = Ledger(InMemoryLedgerStore(), "training-e2e")

    with DuckDBEngine(budget, tmp_path / "duckdb-temp") as engine:
        profile = profile_dataset(engine, dataset, ledger, ProfilerConfig(), budget)
        classification = classify_columns(
            profile,
            ClassifierConfig(),
            target="churn",
            engine=engine,
            dataset_ref=dataset,
            storage=storage,
        )
        counts_table = engine.aggregate(
            dataset,
            [AggSpec(func="count", column="churn", alias="count")],
            group_by=["churn"],
        )
        counts = {
            str(row["churn"]): int(row["count"]) for row in counts_table.to_pylist()
        }
        problem = detect_problem(
            profile,
            classification,
            "churn",
            ledger=ledger,
            config=ProblemConfig(),
            target_counts=counts,
        )
        labels = engine.to_arrow(dataset, columns=["churn"]).to_pandas()["churn"]
        nonnull = np.flatnonzero(labels.notna().to_numpy()).astype(np.int64)
        y = labels.dropna().to_numpy()
        resolution = resolve_split_strategy(y, SplitSpec(seed=42), task=problem.task)
        split = make_split(y, resolution.spec, run_id="training-e2e")
        results: dict[bool, dict[str, float]] = {}
        for exclude_leakage in (True, False):
            overrides = (
                {"refund_status": "exclude", "post_event_date": "exclude"}
                if exclude_leakage
                else {}
            )
            family_scores: dict[str, float] = {}
            for family, model_name in (("linear", "logistic"), ("gbdt", "lightgbm")):
                plan = plan_preprocessing(
                    profile,
                    classification,
                    problem,
                    family,
                    PreprocessingConfig(),
                    overrides=overrides,
                )
                plan, rows_used, _ = choose_training_mode(
                    plan,
                    profile,
                    len(split.train_indices),
                    budget,
                )
                train_idx = nonnull[split.train_indices[:rows_used]]
                valid_idx = nonnull[split.valid_indices]
                X_train, y_train, _ = load_features(
                    engine,
                    dataset,
                    plan,
                    problem,
                    profile=profile,
                    budget=budget,
                    row_indices=train_idx,
                )
                preprocessor = build_preprocessor(plan)
                X_train_t = preprocessor.fit_transform(X_train, y_train)
                X_valid, y_valid, _ = load_features(
                    engine,
                    dataset,
                    plan,
                    problem,
                    profile=profile,
                    budget=budget,
                    row_indices=valid_idx,
                )
                X_valid_t = preprocessor.transform(X_valid)
                params = (
                    {"task": problem.task, "n_estimators": 120, "verbosity": -1}
                    if model_name == "lightgbm"
                    else {"task": problem.task, "max_iter": 300}
                )
                model_spec = ModelSpec(
                    name=model_name, params=params, seed=42, threads=2
                )
                model = default_registry().get(model_name).build_estimator(model_spec)
                with warnings.catch_warnings(record=True) as emitted:
                    warnings.simplefilter("always")
                    model.fit(X_train_t, y_train)
                if model_name == "logistic":
                    drafts = [
                        LogisticTrainer.convergence_warning_draft(str(item.message))
                        for item in emitted
                        if "converg" in str(item.category).lower()
                        or "converg" in str(item.message).lower()
                    ]
                    if drafts:
                        ledger.record_many(drafts)
                positive_index = next(
                    index
                    for index, value in enumerate(model.classes_)
                    if str(value) == problem.positive_class
                )
                score = model.predict_proba(X_valid_t)[:, positive_index]
                metrics = compute_metrics(
                    problem.task,
                    y_valid,
                    model.predict(X_valid_t),
                    score,
                    positive_class=model.classes_[positive_index],
                )
                family_scores[model_name] = float(metrics["average_precision"])
            baseline = (
                default_registry()
                .get("dummy")
                .build_estimator(
                    ModelSpec(
                        name="dummy",
                        params={"task": problem.task, "strategy": "prior"},
                        seed=42,
                    )
                )
            )
            baseline.fit(
                np.zeros((len(split.train_indices), 1)), y[split.train_indices]
            )
            baseline_positive = next(
                index
                for index, value in enumerate(baseline.classes_)
                if str(value) == problem.positive_class
            )
            baseline_score = baseline.predict_proba(
                np.zeros((len(split.valid_indices), 1))
            )[:, baseline_positive]
            family_scores["dummy"] = float(
                average_precision_score(y[split.valid_indices], baseline_score)
            )
            results[exclude_leakage] = family_scores

        assert results[True]["logistic"] > results[True]["dummy"]
        assert results[True]["lightgbm"] > results[True]["dummy"]
        excluded = plan_preprocessing(
            profile,
            classification,
            problem,
            "linear",
            PreprocessingConfig(),
            overrides={"refund_status": "exclude", "post_event_date": "exclude"},
        )
        assert "refund_status" in {item.name for item in excluded.excluded_columns}
        comparisons = [
            {"model": model, "validation_metrics": {"average_precision": score}}
            for model, score in results[True].items()
        ]
        assert compare_runs(
            comparisons, "average_precision", "maximize"
        ).selected_model in {"logistic", "lightgbm"}
        print({"excluded_leaks": results[True], "included_leaks": results[False]})

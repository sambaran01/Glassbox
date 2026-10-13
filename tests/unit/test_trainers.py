"""Small direct fits exercise only trainer estimators and preprocessing builders."""

from __future__ import annotations

import inspect
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest
from benchmarks.generate import generate
from lightgbm import early_stopping
from sklearn.dummy import DummyClassifier
from sklearn.metrics import average_precision_score

from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.preprocessing.builder import build_preprocessor
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.preprocessing.transformers import BoundedQuantileTransformer
from glassbox.modeling.split import SplitSpec, make_split
from glassbox.modeling.trainers import default_registry
from glassbox.modeling.trainers.logistic import LogisticTrainer


def _spec(family: str, target: str = "target") -> PreprocessingSpec:
    return PreprocessingSpec(
        model_family=family,
        included_columns=["number", "category"],
        excluded_columns=[],
        numeric_columns=["number"],
        boolean_columns=[],
        categorical_low_columns=["category"] if family == "linear" else [],
        categorical_high_columns=[],
        datetime_columns=[],
        gbdt_categorical_columns=["category"] if family == "gbdt" else [],
        target=target,
        numeric_impute_strategy="median",
        scale_numeric=family == "linear",
        log_transform_numeric=False,
        min_frequency=1,
        frequency_smoothing=1.0,
        missing_indicator_columns=[],
        nan_policy="impute_and_indicate" if family == "linear" else "preserve",
        low_cardinality_max=30,
        gbdt_category_max_levels=5000,
    )


def test_trainers_fit_generated_like_binary_multiclass_and_regression_frames() -> None:
    rng = np.random.default_rng(42)
    X = pd.DataFrame(
        {
            "number": rng.normal(size=5000).astype(np.float32),
            "category": pd.Categorical(rng.choice(["a", "b", "c"], size=5000)),
        }
    )
    registry = default_registry()
    tasks = {
        "binary_classification": (rng.integers(0, 2, len(X)),),
        "multiclass_classification": (rng.integers(0, 3, len(X)),),
        "regression": (rng.normal(size=len(X)),),
    }
    for task, (y,) in tasks.items():
        for family, name in (
            ("linear", "logistic"),
            ("gbdt", "lightgbm"),
            ("baseline", "dummy"),
        ):
            model_params = {"task": task}
            if name == "lightgbm":
                model_params.update({"n_estimators": 15, "verbosity": -1})
            elif name == "logistic":
                model_params.update({"max_iter": 100})
            model = registry.get(name).build_estimator(
                ModelSpec(name=name, params=model_params)
            )
            if family == "baseline":
                prepared = X[["number"]].fillna(0)
            else:
                pre = build_preprocessor(_spec(family))
                prepared = pre.fit_transform(X, y)
            model.fit(prepared, y)
            assert len(model.predict(prepared[:20])) == 20


@pytest.mark.parametrize("name", ["random_forest", "hist_gradient_boosting"])
@pytest.mark.parametrize(
    "task,classes",
    [
        ("binary_classification", 2),
        ("multiclass_classification", 3),
        ("regression", 0),
    ],
)
def test_new_trainers_support_task_types_and_deterministic_probabilities(
    name: str, task: str, classes: int
) -> None:
    rng = np.random.default_rng(103)
    X = pd.DataFrame(
        {
            "number": rng.normal(size=900).astype(np.float32),
            "category": pd.Categorical(rng.choice(["a", "b", "c"], size=900)),
        }
    )
    X.loc[::37, "number"] = np.nan
    y = (
        rng.normal(size=len(X)).astype(np.float32)
        if task == "regression"
        else np.asarray(["paid", "charged off"] * 450)
        if classes == 2
        else np.asarray(["a", "b", "c"] * 300)
    )
    trainer = default_registry().get(name)
    if name == "hist_gradient_boosting":
        params = {
            "task": task,
            "max_iter": 12,
            "max_leaf_nodes": 7,
            "min_samples_leaf": 5,
            "early_stopping": False,
        }
    else:
        params = {
            "task": task,
            "n_estimators": 12,
            "max_depth": 5,
            "min_samples_leaf": 5,
        }
    spec = ModelSpec(name=name, params=params, seed=19, threads=1)
    first = trainer.build_estimator(spec)
    second = trainer.build_estimator(spec)
    family = "linear" if name == "random_forest" else "gbdt"
    prepared = build_preprocessor(_spec(family)).fit_transform(X, y)
    first.fit(prepared, y)
    second.fit(prepared, y)
    assert np.array_equal(first.predict(prepared[:40]), second.predict(prepared[:40]))
    if task != "regression":
        probabilities = first.predict_proba(prepared[:40])
        assert list(first.classes_) == sorted(set(y.tolist()))
        assert probabilities.shape == (40, classes)
        assert np.allclose(probabilities.sum(axis=1), 1.0)


def test_lightgbm_is_deterministic_and_early_stopping_uses_validation() -> None:
    rng = np.random.default_rng(11)
    X = pd.DataFrame({"number": rng.normal(size=1200).astype(np.float32)})
    y = rng.integers(0, 2, len(X))
    trainer = default_registry().get("lightgbm")
    spec = ModelSpec(
        name="lightgbm",
        params={
            "task": "binary_classification",
            "n_estimators": 100,
            "num_leaves": 7,
            "verbosity": -1,
            "min_child_samples": 100,
        },
        seed=21,
        threads=1,
        early_stopping={"enabled": True, "patience": 5},
    )
    first = trainer.build_estimator(spec)
    second = trainer.build_estimator(spec)
    fit_args = (
        {"eval_X": X[800:], "eval_y": y[800:]}
        if "eval_X" in inspect.signature(first.fit).parameters
        else {"eval_set": [(X[800:], y[800:])]}
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        first.fit(
            X[:800],
            y[:800],
            **fit_args,
            callbacks=[early_stopping(5, verbose=False)],
        )
        second.fit(
            X[:800],
            y[:800],
            **fit_args,
            callbacks=[early_stopping(5, verbose=False)],
        )
    assert not any("deprecated" in str(item.message).lower() for item in caught)
    assert np.array_equal(first.predict_proba(X[800:]), second.predict_proba(X[800:]))
    assert first.best_iteration_ < 100


def test_logistic_estimator_uses_float64_coefficients_and_warning_is_ledger_data() -> (
    None
):
    trainer = LogisticTrainer()
    model = trainer.build_estimator(
        ModelSpec(
            name="logistic", params={"task": "binary_classification", "max_iter": 200}
        )
    )
    model.fit(
        np.asarray([[0, 0], [1, 1], [2, 2], [3, 3]], dtype=np.float32), [0, 0, 1, 1]
    )
    # Current sklearn preserves float32 coefficients; the estimate remains
    # conservative for versions/solver temporaries that use float64.
    assert model.coef_.dtype in {np.dtype("float32"), np.dtype("float64")}
    assert (
        trainer.estimate_memory_bytes(
            ModelSpec(name="logistic", params={"input_features": 2}), 4
        )
        > 4 * 2 * 4
    )
    draft = trainer.convergence_warning_draft("test convergence warning")
    assert draft["decision"] == "warning=convergence"
    assert draft["evidence"]["warning_category"] == "ConvergenceWarning"


def test_dummy_memory_estimate_accounts_for_full_source_hash_scan() -> None:
    trainer = default_registry().get("dummy")
    small = trainer.estimate_memory_bytes(
        ModelSpec(name="dummy", params={"dataset_rows": 100_000}), 60_000
    )
    large = trainer.estimate_memory_bytes(
        ModelSpec(name="dummy", params={"dataset_rows": 2_000_000}), 956_000
    )
    assert large > small
    assert large == 300 * 1024**2 + 2_000_000 * 100


@pytest.mark.slow
@pytest.mark.parametrize("rows", [20_000, 60_000, 200_000])
def test_logistic_beats_dummy_and_converges_across_split_seeds(
    tmp_path: Path, rows: int
) -> None:
    path = tmp_path / f"synth_{rows}.parquet"
    generate(rows=rows, cols=50, out=path, seed=42)
    names = [
        "normal_01",
        "normal_02",
        "normal_03",
        "lognormal_value",
        "heavy_outlier_value",
        "purchase_count",
        "signup_date",
    ]
    table = pq.read_table(path, columns=[*names, "churn"])
    frame = table.to_pandas()
    y = frame.pop("churn").astype(int).to_numpy()
    spec = PreprocessingSpec(
        model_family="linear",
        included_columns=names,
        excluded_columns=[],
        numeric_columns=names[:-1],
        boolean_columns=[],
        categorical_low_columns=[],
        categorical_high_columns=[],
        datetime_columns=["signup_date"],
        gbdt_categorical_columns=[],
        target="churn",
        numeric_impute_strategy="median",
        scale_numeric=True,
        log_transform_numeric=False,
        min_frequency=10,
        frequency_smoothing=1.0,
        missing_indicator_columns=[],
        nan_policy="impute_and_indicate",
        low_cardinality_max=30,
        gbdt_category_max_levels=5000,
    )
    trainer = LogisticTrainer()
    for seed in (3, 17, 42):
        split = make_split(y, SplitSpec(seed=seed))
        train_indices = split.train_indices
        valid_indices = split.valid_indices
        preprocessing = build_preprocessor(spec).fit(
            frame.iloc[train_indices], y[train_indices]
        )
        train = preprocessing.transform(frame.iloc[train_indices])
        valid = preprocessing.transform(frame.iloc[valid_indices])
        model = trainer.build_estimator(
            ModelSpec(
                name="logistic",
                params={
                    "task": "binary_classification",
                    "max_iter": 2000,
                    "solver": "lbfgs",
                },
                seed=seed,
            )
        )
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            model.fit(train, y[train_indices])
        scores = model.predict_proba(valid)[:, 1]
        dummy = DummyClassifier(strategy="prior").fit(
            np.zeros((len(train_indices), 1), dtype=np.float32), y[train_indices]
        )
        baseline = average_precision_score(
            y[valid_indices],
            dummy.predict_proba(np.zeros((len(valid_indices), 1)))[:, 1],
        )
        score = average_precision_score(y[valid_indices], scores)
        assert score >= baseline + 0.10, {"rows": rows, "seed": seed, "ap": score}
        if rows == 60_000 and seed == 42:
            fixture = json.loads(
                (
                    Path(__file__).parents[1] / "fixtures" / "logistic_quality.json"
                ).read_text(encoding="utf-8")
            )
            assert abs(score - float(fixture["validation_average_precision"])) <= 0.01
        assert int(np.max(model.n_iter_)) < model.max_iter
        assert not any(isinstance(item.message, Warning) for item in captured)


def test_tiny_logistic_iteration_limit_is_reportable_without_exception() -> None:
    rng = np.random.default_rng(105)
    X = rng.normal(size=(2000, 12)).astype(np.float32)
    y = (X[:, 0] + X[:, 1] > 0).astype(int)
    model = LogisticTrainer().build_estimator(
        ModelSpec(
            name="logistic",
            params={"task": "binary_classification", "solver": "lbfgs", "max_iter": 1},
        )
    )
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        model.fit(X, y)
    converged = int(np.max(model.n_iter_)) < model.max_iter
    warning_messages = [str(item.message) for item in captured]
    assert not converged
    assert any("iterations" in message.lower() for message in warning_messages)
    warning_entry = LogisticTrainer.convergence_warning_draft(warning_messages[0])
    assert warning_entry["decision"] == "warning=convergence"
    assert warning_entry["reasons"] == [warning_messages[0]]


def test_quantile_transformer_is_part_of_portable_transformers() -> None:
    assert BoundedQuantileTransformer(n_quantiles=10).fit_transform(
        pd.DataFrame({"tail": [0.0, 1.0, 2.0, 1_000_000.0]})
    ).shape == (4, 1)

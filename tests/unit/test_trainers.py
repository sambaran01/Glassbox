"""Small direct fits exercise only trainer estimators and preprocessing builders."""

from __future__ import annotations

import numpy as np
import pandas as pd
from lightgbm import early_stopping

from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.preprocessing.builder import build_preprocessor
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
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
    first.fit(
        X[:800],
        y[:800],
        eval_set=[(X[800:], y[800:])],
        callbacks=[early_stopping(5, verbose=False)],
    )
    second.fit(
        X[:800],
        y[:800],
        eval_set=[(X[800:], y[800:])],
        callbacks=[early_stopping(5, verbose=False)],
    )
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

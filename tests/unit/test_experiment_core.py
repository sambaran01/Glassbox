"""Unit coverage for immutable experiments, trainer rendering and evaluation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.experiments.compare import compare_runs
from glassbox.modeling.evaluation import (
    compute_metrics,
    metric_direction,
    predict_in_batches,
    primary_metric,
    tune_threshold,
)
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.split import SplitSpec
from glassbox.modeling.trainers import default_registry


def _config() -> ExperimentConfig:
    preprocessing = PreprocessingSpec(
        model_family="linear",
        included_columns=["x"],
        excluded_columns=[],
        numeric_columns=["x"],
        boolean_columns=[],
        categorical_low_columns=[],
        categorical_high_columns=[],
        datetime_columns=[],
        gbdt_categorical_columns=[],
        target="y",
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
    problem = ProblemSpec(
        target="y",
        task="binary_classification",
        classes=["0", "1"],
        positive_class="1",
        primary_metric="roc_auc",
        metric_direction="maximize",
        n_target_rows_dropped=0,
    )
    return ExperimentConfig(
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        problem=problem,
        split=SplitSpec(),
        preprocessing=preprocessing,
        training_mode="IN_MEMORY",
        model=ModelSpec(name="logistic", params={"task": "binary_classification"}),
        budget=ResourceBudget(memory_gb=2, threads=2, time_minutes=10),
        primary_metric="roc_auc",
    )


def test_spec_json_round_trip_and_hash() -> None:
    config = _config()
    restored = ExperimentConfig.model_validate_json(config.model_dump_json())
    assert restored == config
    assert restored.config_hash == config.config_hash
    assert config.model_copy(update={"seed": 4}).config_hash != config.config_hash


@pytest.mark.parametrize("trainer_name", ["dummy", "logistic", "lightgbm"])
@pytest.mark.parametrize(
    "task", ["binary_classification", "multiclass_classification", "regression"]
)
def test_rendered_constructor_parity(trainer_name: str, task: str) -> None:
    trainer = default_registry().get(trainer_name)
    spec = ModelSpec(
        name=trainer_name,
        params={"task": task},
        seed=19,
        threads=2,
        early_stopping={"enabled": True, "patience": 4}
        if trainer_name == "lightgbm"
        else {},
    )
    expected = trainer.build_estimator(spec)
    fragment = trainer.render_code(spec)
    namespace: dict[str, object] = {}
    exec("\n".join(fragment.imports), namespace)
    rendered = eval(fragment.constructor, namespace)
    assert rendered.get_params() == expected.get_params()


def test_metrics_threshold_batches_and_metric_helpers() -> None:
    result = compute_metrics(
        "binary_classification", [0, 1, 1], [0, 1, 0], [0.1, 0.9, 0.4]
    )
    assert result["accuracy"] == pytest.approx(2 / 3)
    assert result["roc_auc"] == pytest.approx(1)
    assert result["confusion_matrix"] == [[1, 0], [1, 1]]
    missing = compute_metrics("binary_classification", [1, 1], [1, 0], [0.6, 0.4])
    assert missing["roc_auc"] is None and missing["roc_auc_reason"]
    multi = compute_metrics(
        "multiclass_classification", [0, 1, 2], [0, 1, 2], np.eye(3)
    )
    assert multi["f1_macro"] == 1
    reg = compute_metrics("regression", [0, 2], [1, 3])
    assert reg["rmse"] == pytest.approx(1)
    assert reg["mape"] is None and "zero" in reg["mape_reason"]
    assert tune_threshold([0, 1], [0.5, 0.5]) == 0.5
    assert metric_direction("rmse") == "minimize"
    assert primary_metric("binary_classification", 0.1) == "average_precision"

    class Predictor:
        def predict(self, frame: pd.DataFrame) -> np.ndarray:
            return frame["x"].to_numpy()

    frame = pd.DataFrame({"x": np.arange(11)})
    assert np.array_equal(predict_in_batches(Predictor(), frame, 3), frame.x.to_numpy())


def test_comparison_uses_validation_and_requires_dummy() -> None:
    compared = compare_runs(
        [
            {
                "model": "dummy",
                "validation_metrics": {"average_precision": 0.4},
                "test_metrics": {"average_precision": 0.99},
            },
            {
                "model": "logistic",
                "validation_metrics": {"average_precision": 0.6},
                "test_metrics": {"average_precision": 0.1},
            },
        ],
        "average_precision",
        "maximize",
    )
    assert compared.selected_model == "logistic"
    with pytest.raises(ValueError, match="dummy"):
        compare_runs([], "rmse", "minimize")


def test_registry_duplicates_and_dummy_warning() -> None:
    from glassbox.core.errors import InvalidConfigError
    from glassbox.modeling.trainers import DummyTrainer, TrainerRegistry

    registry = TrainerRegistry()
    registry.register(DummyTrainer())
    with pytest.raises(InvalidConfigError):
        registry.register(DummyTrainer())
    result = compare_runs(
        [
            {"model": "dummy", "validation_metrics": {"rmse": 1.0}},
            {"model": "logistic", "validation_metrics": {"rmse": 1.0}},
        ],
        "rmse",
        "minimize",
    )
    assert result.warning is not None
    assert result.selected_model == "dummy"


def test_test_lockbox_evaluation_is_one_use() -> None:
    from glassbox.modeling.evaluation import evaluate_on_test
    from glassbox.modeling.split import TestSetAlreadyAccessedError, make_split

    split = make_split(np.tile([0, 1], 50), SplitSpec(seed=3), run_id="run-a")
    measured = evaluate_on_test(split.test_set, "run-a", lambda indices: len(indices))
    assert measured == split.test_set.count
    with pytest.raises(TestSetAlreadyAccessedError):
        evaluate_on_test(split.test_set, "run-a", lambda indices: len(indices))

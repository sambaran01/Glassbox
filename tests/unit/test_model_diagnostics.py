from __future__ import annotations

import numpy as np
import pytest

from glassbox.modeling.diagnostics import (
    append_test_partition,
    classification_diagnostics,
    compute_feature_importance,
    deterministic_sample_indices,
    extract_learning_history,
    generalization_assessment,
    mark_sampled_prediction_scope,
    regression_diagnostics,
    validate_diagnostics_report,
)


def test_diagnostic_sampling_is_deterministic_and_bounded() -> None:
    first = deterministic_sample_indices(10_000, maximum=64, seed=13)
    second = deterministic_sample_indices(10_000, maximum=64, seed=13)

    assert first.tolist() == second.tolist()
    assert len(first) == 64
    assert first.tolist() == sorted(set(first.tolist()))
    assert deterministic_sample_indices(3, maximum=64).tolist() == [0, 1, 2]


def test_classification_matrix_preserves_approved_order_and_class_support() -> None:
    result = classification_diagnostics(
        [0, 0, 1, 1], [0, 1, 1, 1], ["no", "yes", "absent"]
    )

    assert result["class_labels"] == ["no", "yes", "absent"]
    assert result["matrix"] == [[1, 1, 0], [0, 2, 0], [0, 0, 0]]
    assert result["support"] == [2, 2, 0]
    assert result["per_class"][0]["precision"] == 1.0
    assert result["per_class"][0]["recall"] == 0.5
    assert result["per_class"][2]["f1"] is None


def test_large_class_matrix_is_explicitly_unavailable_without_dropping_classes() -> (
    None
):
    labels = [f"class-{index}" for index in range(51)]
    result = classification_diagnostics([0, 1], [1, 1], labels)

    assert result["status"] == "matrix_unavailable"
    assert len(result["class_labels"]) == 51
    assert result["support"][:3] == [1, 1, 0]


def test_regression_residuals_use_actual_minus_predicted_and_bounded_sample() -> None:
    result = regression_diagnostics(
        [1.0, 2.0, 3.0, 4.0], [1.5, 1.0, 3.0, 6.0], seed=4, maximum_sample=2
    )

    assert result["residual_definition"] == "actual - predicted"
    assert result["mean_residual"] == pytest.approx(-0.375)
    assert result["rmse"] == pytest.approx(np.sqrt(1.3125))
    assert sum(result["histogram"]["counts"]) == 2
    assert result["statistics_scope"] == "exact_chunked_over_input_rows"
    assert result["histogram_scope"] == "deterministic_bounded_sample"
    assert result["sample"]["is_sampled"] is True
    assert result["sample"]["sample_size"] == 2
    assert all("residual" in point for point in result["sample"]["points"])


def test_native_importance_method_and_transformed_feature_mapping() -> None:
    class Tree:
        feature_importances_ = np.asarray([0.25, 0.75])

    result = compute_feature_importance(Tree(), ["raw__a", "raw__b"], "random_forest")

    assert result["status"] == "available"
    assert result["method"] == "impurity_decrease"
    assert result["feature_space"] == "transformed_features"
    assert result["entries"][0] == {"feature": "raw__b", "value": 0.75, "rank": 1}


def test_unsupported_importance_is_not_fabricated() -> None:
    result = compute_feature_importance(object(), ["a"], "custom_plugin")

    assert result["status"] == "unavailable"
    assert result["entries"] == []


def test_out_of_core_prediction_diagnostics_declare_sampled_scope() -> None:
    classification = {"status": "available", "rows": 24}
    regression = {"status": "available", "rows": 24}

    mark_sampled_prediction_scope(
        classification, regression, source_partition_rows=8_000
    )

    assert classification["partition_scope"] == "sampled_validation_predictions"
    assert classification["source_partition_rows"] == 8_000
    assert regression["statistics_scope"] == (
        "exact_chunked_over_sampled_prediction_rows"
    )


def test_learning_history_reads_only_native_evaluation_history() -> None:
    class Iterative:
        evals_result_ = {"validation": {"binary_logloss": [0.7, 0.4]}}
        best_iteration_ = 2

    result = extract_learning_history(Iterative())

    assert result["status"] == "available"
    assert result["metric"] == "binary_logloss"
    assert result["metric_direction"] == "minimize"
    assert result["series"][0]["values"] == [0.7, 0.4]
    assert result["best_iteration"] == 2


def test_learning_history_has_truthful_unavailable_state() -> None:
    result = extract_learning_history(object())

    assert result["status"] == "unavailable"
    assert "did not expose" in result["reason"]


def test_generalization_assessment_uses_metric_aware_accuracy_reference() -> None:
    result = generalization_assessment(
        {"accuracy": 0.99},
        {"accuracy": 0.70},
        primary_metric="accuracy",
        metric_direction="maximize",
        validation_rows=1_000,
    )

    assert result["assessment"] == "possible_overfitting"
    assert result["generalization_gap"] == pytest.approx(0.29)
    assert result["accuracy_reference_threshold"] == pytest.approx(
        2 * np.sqrt(0.7 * 0.3 / 1_000)
    )


def test_generalization_does_not_apply_accuracy_threshold_to_other_metrics() -> None:
    result = generalization_assessment(
        {"f1": 0.98},
        {"f1": 0.65},
        primary_metric="f1",
        metric_direction="maximize",
        validation_rows=1_000,
    )

    assert result["assessment"] == "insufficient_evidence"
    assert result["generalization_gap"] == pytest.approx(0.33)
    assert result["accuracy_reference_threshold"] is None


def test_final_test_diagnostics_are_attached_to_existing_one_use_report() -> None:
    report: dict[str, object] = {
        "schema_version": 1,
        "provenance": {
            "dataset_identity": "a" * 64,
            "schema_identity": "b" * 64,
            "model_identity": "random_forest",
            "task": "binary_classification",
            "training_mode": "IN_MEMORY",
        },
        "split": {
            "counts": {
                "original": 10,
                "eligible": 10,
                "excluded": 0,
                "train": 6,
                "validation": 2,
                "test": 2,
                "omitted": 0,
            },
            "percentages": {"train": 60, "validation": 20, "test": 0, "omitted": 0},
            "class_distribution": {"train": {"a": 3, "b": 3}},
        },
        "partitions": {
            "train": {"metrics": {"accuracy": 0.9}, "rows": 6},
            "validation": {"metrics": {"accuracy": 0.75}, "rows": 2},
            "test": {"status": "pending_final_evaluation", "rows": 2},
        },
        "generalization": {"baseline_validation": 0.5},
    }

    append_test_partition(
        report,
        [0, 1],
        [0, 0],
        {"accuracy": 0.5},
        task="binary_classification",
        class_labels=["a", "b"],
        seed=4,
        primary_metric="accuracy",
        metric_direction="maximize",
    )

    assert report["partitions"]["test"]["classification"]["matrix"] == [  # type: ignore[index]
        [1, 0],
        [1, 0],
    ]
    assert report["split"]["counts"]["test"] == 2  # type: ignore[index]
    assert report["split"]["percentages"]["test"] == 20  # type: ignore[index]
    assert report["split"]["class_distribution"]["test"] == {  # type: ignore[index]
        "a": 1,
        "b": 1,
    }
    assert report["generalization"]["test_value"] == 0.5  # type: ignore[index]


def _valid_report() -> dict[str, object]:
    return {
        "schema_version": 1,
        "provenance": {
            "dataset_identity": "a" * 64,
            "schema_identity": "b" * 64,
            "model_identity": "random_forest",
            "task": "regression",
            "training_mode": "IN_MEMORY",
            "experiment_identity": "EXP-2026-00001",
            "approved_plan_identity": "c" * 64,
            "training_job_identity": None,
        },
        "split": {
            "counts": {
                "original": 12,
                "eligible": 10,
                "excluded": 2,
                "train": 6,
                "validation": 2,
                "test": 2,
                "omitted": 0,
            }
        },
    }


def test_diagnostic_schema_rejects_inconsistent_split_counts() -> None:
    report = _valid_report()
    report["split"]["counts"]["test"] = 3  # type: ignore[index]

    with pytest.raises(ValueError, match="partition counts"):
        validate_diagnostics_report(report)


def test_diagnostic_schema_rejects_non_finite_json() -> None:
    report = _valid_report()
    report["unexpected"] = float("nan")

    with pytest.raises(ValueError, match="finite JSON"):
        validate_diagnostics_report(report)

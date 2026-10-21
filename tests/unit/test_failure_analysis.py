"""Independent checks for F1-B metric and cohort calculations."""

from __future__ import annotations

import hashlib
import math
import shutil
import time
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.provenance.evaluation import canonical_json_bytes
from glassbox.provenance.runtime import write_split_assignments
from glassbox.reporting import failure_analysis as failure_analysis_module
from glassbox.reporting.failure_analysis import (
    AnalysisProvenance,
    CohortDimension,
    ConfidenceAnalysis,
    FailureAnalysisConfig,
    FailureAnalysisError,
    FailureAnalysisReport,
    UnsupportedFailureAnalysisError,
    _adjust_multiple_comparisons,
    _append_candidate,
    _append_class_recall_candidate,
    _classification_confidence,
    _classification_metrics,
    _classification_source_value_matches,
    _feature_groups,
    _numeric_groups,
    _proportion_difference,
    _regression_metrics,
    _representative_failures,
    _unseen_category_keys,
    analyze_model_failures,
)


def test_binary_confusion_counts_and_per_class_scores_match_hand_calculation() -> None:
    labels = ["negative", "positive"]
    actual = np.asarray([0, 0, 0, 1, 1, 1], dtype=np.int64)
    predicted = np.asarray([0, 1, 0, 0, 1, 1], dtype=np.int64)

    classes, global_metrics, positive = _classification_metrics(
        labels, actual, predicted, "positive"
    )

    assert global_metrics["confusion_matrix"]["actual_rows_predicted_columns"] == [
        [2, 1],
        [1, 2],
    ]
    assert global_metrics["false_positives"] == 1
    assert global_metrics["false_negatives"] == 1
    assert global_metrics["error_rate"] == pytest.approx(1 / 3)
    assert positive == "positive"
    assert [item.precision for item in classes] == pytest.approx([2 / 3, 2 / 3])
    assert [item.recall for item in classes] == pytest.approx([2 / 3, 2 / 3])
    assert [item.f1 for item in classes] == pytest.approx([2 / 3, 2 / 3])
    assert [item.errors for item in classes] == [1, 1]


def test_multiclass_confusion_preserves_verified_label_order() -> None:
    labels = ["zeta", "alpha", "mu"]
    actual = np.asarray([2, 0, 1, 1], dtype=np.int64)
    predicted = np.asarray([0, 0, 1, 2], dtype=np.int64)

    classes, global_metrics, _ = _classification_metrics(
        labels, actual, predicted, None
    )

    assert global_metrics["confusion_matrix"]["label_order"] == labels
    assert global_metrics["confusion_matrix"]["actual_rows_predicted_columns"] == [
        [1, 0, 0],
        [0, 1, 1],
        [1, 0, 0],
    ]
    assert [item.label for item in classes] == labels
    assert global_metrics["most_frequent_confusions"][0] == {
        "actual": "alpha",
        "predicted": "mu",
        "count": 1,
    }


def test_numeric_source_class_labels_use_generated_normalization() -> None:
    labels = ["0", "1"]

    assert _classification_source_value_matches(np.int64(1), "1", labels)
    assert not _classification_source_value_matches(np.int64(1), "0", labels)
    assert not _classification_source_value_matches(np.int64(2), "2", labels)


def test_regression_errors_and_quantiles_match_hand_calculation() -> None:
    actual = np.asarray([1.0, 2.0, 4.0])
    predicted = np.asarray([0.0, 4.0, 2.0])

    global_metrics, regression_metrics, classes = _regression_metrics(actual, predicted)

    assert global_metrics["mae"] == pytest.approx(5 / 3)
    assert global_metrics["rmse"] == pytest.approx(3**0.5)
    assert global_metrics["residual_bias_predicted_minus_actual"] == pytest.approx(
        -1 / 3
    )
    assert global_metrics["underprediction_count"] == 2
    assert global_metrics["overprediction_count"] == 1
    assert regression_metrics["absolute_error_quantiles"]["0.5"] == 2.0
    assert classes == []


def test_binary_confidence_brier_bins_and_high_confidence_errors() -> None:
    probabilities = np.asarray(
        [[0.9, 0.1], [0.8, 0.2], [0.2, 0.8], [0.6, 0.4]],
        dtype=np.float64,
    )
    actual = np.asarray([0, 1, 1, 0], dtype=np.int64)
    predicted = np.asarray([0, 0, 1, 0], dtype=np.int64)
    correct = actual == predicted

    result = _classification_confidence(
        probabilities,
        actual,
        predicted,
        correct,
        ["no", "yes"],
        "yes",
        FailureAnalysisConfig(calibration_bins=4, confidence_threshold=0.8),
    )

    assert result.status == "available"
    assert result.true_class_probability_mean == pytest.approx(0.625)
    assert result.high_confidence_error_count == 1
    assert result.high_confidence_error_rate == pytest.approx(1 / 3)
    assert result.brier_positive_class == "yes"
    assert result.brier_score == pytest.approx(0.2125)
    assert result.expected_calibration_error == pytest.approx(0.225)
    assert sum(item.rows for item in result.calibration_bins) == 4


def test_numeric_categorical_missing_and_unseen_groups_are_deterministic() -> None:
    config = FailureAnalysisConfig(max_numeric_bins=3, max_categorical_values=2)
    numeric = _numeric_groups(
        "amount",
        [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, float("nan")],
        3,
        kind="numeric_range",
    )
    assert [int(group.mask.sum()) for group in numeric] == [2, 2, 2, 1]
    assert sum(group.dimension.kind == "missing" for group in numeric) == 1

    values = ["rain", "rain", "sun", None, "wind", "wind", "new"]
    unseen = {b'"new"'}
    groups = _feature_groups("weather", values, pa.string(), config, unseen_keys=unseen)
    assert [group.dimension.kind for group in groups] == [
        "category",
        "category",
        "other_categories",
        "missing",
    ]
    assert any(
        group.dimension.kind == "unseen_category"
        for group in _feature_groups(
            "weather", values, pa.string(), config, unseen_keys={b'"rain"'}
        )
    )


def test_validation_only_category_not_seen_in_fitted_rows_is_identified(
    tmp_path: Path,
) -> None:
    dataset = tmp_path / "category.parquet"
    pq.write_table(pa.table({"segment": ["known", "known", "known", "new"]}), dataset)
    assignments = tmp_path / "split-assignments.bin"
    write_split_assignments(assignments, bytes([1, 1, 2, 2]))

    result = _unseen_category_keys(
        dataset,
        ["segment"],
        {"segment": ["known", "new"]},
        assignments,
        FailureAnalysisConfig(batch_rows=256),
        time.monotonic() + 5,
    )

    assert result["segment"] == {b'"new"'}


def test_missing_probability_evidence_is_explicitly_unsupported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.unit.test_evaluation_evidence import DATASET, SCHEMA, _build_package

    package = _build_package(
        tmp_path, task="binary_classification", probabilities=False
    )
    dataset = tmp_path / "registered.parquet"
    pq.write_table(
        pa.table(
            {
                "feature": [0.0, 1.0, 2.0, 3.0, 4.0],
                "target": [1, 0, 1, 0, 1],
            }
        ),
        dataset,
    )
    monkeypatch.setattr(failure_analysis_module, "dataset_hash", lambda _path: DATASET)
    monkeypatch.setattr(failure_analysis_module, "schema_hash", lambda _schema: SCHEMA)

    report = analyze_model_failures(
        package,
        dataset,
        FailureAnalysisConfig(min_cohort_rows=2, max_pairwise_intersections=0),
    )

    assert report.confidence_analysis.status == "unsupported"
    assert report.confidence_analysis.brier_score is None
    assert report.confidence_analysis.calibration_bins == []
    assert "not treated as probabilities" in (report.confidence_analysis.reason or "")

    restricted = analyze_model_failures(
        package,
        dataset,
        FailureAnalysisConfig(
            min_cohort_rows=2,
            max_pairwise_intersections=0,
            excluded_features=["feature"],
        ),
    )
    assert restricted.provenance.eligible_feature_count == 0
    assert all(
        dimension.feature != "feature"
        for finding in restricted.cohort_findings
        for dimension in finding.dimensions
    )

    corrupted = tmp_path / "corrupted-package"
    shutil.copytree(package, corrupted)
    prediction_file = corrupted / "metadata" / "evaluation-predictions.parquet"
    prediction_file.write_bytes(prediction_file.read_bytes() + b"bad")
    with pytest.raises(FailureAnalysisError, match="evidence verification failed"):
        analyze_model_failures(package_root=corrupted, dataset_path=dataset)

    for relative_path in ("model/model.joblib", "metadata/plan.json"):
        altered_package = tmp_path / f"altered-{Path(relative_path).stem}"
        shutil.copytree(package, altered_package)
        artifact = altered_package / relative_path
        artifact.write_bytes(artifact.read_bytes() + b"altered")
        with pytest.raises(FailureAnalysisError, match="evidence verification failed"):
            analyze_model_failures(altered_package, dataset)

    monkeypatch.setattr(failure_analysis_module, "dataset_hash", lambda _path: DATASET)
    monkeypatch.setattr(
        failure_analysis_module, "schema_hash", lambda _schema: "f" * 64
    )
    with pytest.raises(FailureAnalysisError, match="schema mismatch"):
        analyze_model_failures(package, dataset)

    monkeypatch.setattr(failure_analysis_module, "schema_hash", lambda _schema: SCHEMA)
    monkeypatch.setattr(failure_analysis_module, "dataset_hash", lambda _path: "f" * 64)
    with pytest.raises(FailureAnalysisError, match="fingerprint mismatch"):
        analyze_model_failures(package, dataset)

    with pytest.raises(FailureAnalysisError, match="evidence verification failed"):
        analyze_model_failures(
            package, dataset, expected_package_manifest_sha256="a" * 64
        )


def test_historical_and_out_of_core_packages_remain_unsupported(
    tmp_path: Path,
) -> None:
    from tests.unit.test_evaluation_evidence import _build_package

    historical = _build_package(
        tmp_path,
        task="binary_classification",
        probabilities=False,
        include_evidence=False,
    )
    with pytest.raises(UnsupportedFailureAnalysisError, match="predates"):
        analyze_model_failures(historical, tmp_path / "not-opened.parquet")

    out_of_core = _build_package(
        tmp_path,
        task="binary_classification",
        probabilities=False,
        training_mode="OUT_OF_CORE",
        variant="out-of-core",
    )
    with pytest.raises(UnsupportedFailureAnalysisError, match="out-of-core"):
        analyze_model_failures(out_of_core, tmp_path / "not-opened.parquet")


def test_class_recall_cohort_and_minimum_support_are_explicit() -> None:
    labels = ["a", "b"]
    actual = np.asarray([index % 2 for index in range(100)], dtype=np.int64)
    predicted = actual.copy()
    # Ten of the 25 class-a rows in the cohort are missed; two of its
    # 25 complementary class-a rows are missed.
    predicted[np.asarray([index for index in range(50) if index % 2 == 0][:10])] = 1
    predicted[np.asarray([index for index in range(50, 100) if index % 2 == 0][:2])] = 1
    group = np.zeros(100, dtype=np.bool_)
    group[:50] = True
    from glassbox.reporting.failure_analysis import _DimensionGroup

    candidate: list[dict[str, Any]] = []
    _append_class_recall_candidate(
        candidate,
        _DimensionGroup(
            CohortDimension(feature="region", kind="category", value="north"), group
        ),
        actual,
        predicted,
        labels,
        0,
        FailureAnalysisConfig(min_cohort_rows=20),
    )

    assert len(candidate) == 1
    assert candidate[0]["performance"] == pytest.approx(0.6)
    assert candidate[0]["complement_performance"] == pytest.approx(0.92)
    assert candidate[0]["difference"] == pytest.approx(0.32)
    assert candidate[0]["minimum_support_met"] is True


def test_cohort_support_and_holm_adjustment_are_reported() -> None:
    losses = np.asarray([1.0] * 24 + [0.0] * 76)
    mask = np.zeros(100, dtype=np.bool_)
    mask[:30] = True
    from glassbox.reporting.failure_analysis import _DimensionGroup

    candidates: list[dict[str, Any]] = []
    _append_candidate(
        candidates,
        (
            _DimensionGroup(
                CohortDimension(feature="x", kind="category", value="high"), mask
            ),
        ),
        mask,
        losses,
        "binary_classification",
        FailureAnalysisConfig(min_cohort_rows=20),
        evidence_kind="exploratory_association",
    )
    tests = _adjust_multiple_comparisons(candidates, 0.05)

    assert candidates[0]["rows"] == 30
    assert candidates[0]["error_count"] == 24
    assert candidates[0]["performance_interval"][0] <= 0.8
    assert candidates[0]["minimum_support_met"] is True
    assert tests == 1
    assert candidates[0]["adjusted_p_value"] < 0.05
    assert candidates[0]["statistical_status"] == "statistically_supported"


def test_proportion_difference_uses_newcombe_wilson_and_suppresses_small_count_p() -> (
    None
):
    z_95 = 1.959963984540054

    def wilson(successes: int, count: int) -> tuple[float, float]:
        proportion = successes / count
        z_squared = z_95**2
        denominator = 1 + z_squared / count
        center = (proportion + z_squared / (2 * count)) / denominator
        margin = (
            z_95
            * math.sqrt(
                proportion * (1 - proportion) / count + z_squared / (4 * count**2)
            )
            / denominator
        )
        return center - margin, center + margin

    p_a, p_b = 16 / 20, 10 / 20
    lower_a, upper_a = wilson(16, 20)
    lower_b, upper_b = wilson(10, 20)
    expected_difference_interval = (
        p_a - p_b - math.sqrt((p_a - lower_a) ** 2 + (upper_b - p_b) ** 2),
        p_a - p_b + math.sqrt((upper_a - p_a) ** 2 + (p_b - lower_b) ** 2),
    )
    difference_interval, p_value, testable = _proportion_difference(16, 20, 10, 20)
    assert difference_interval == pytest.approx(expected_difference_interval)
    assert p_value is not None
    assert testable is True

    small_interval, small_p_value, small_testable = _proportion_difference(1, 10, 8, 10)
    assert small_interval[0] < small_interval[1]
    assert small_p_value is None
    assert small_testable is False


def test_perfect_predictions_do_not_create_failure_examples() -> None:
    count = 4
    predictions = {"actual": [0, 1, 0, 1], "predicted": [0, 1, 0, 1]}
    result = _representative_failures(
        "binary_classification",
        predictions,
        [f"{index:064x}" for index in range(count)],
        list(range(count)),
        list(range(count)),
        np.zeros(count, dtype=np.float64),
        np.asarray([0, 1, 0, 1], dtype=np.int64),
        np.asarray([0, 1, 0, 1], dtype=np.int64),
        np.asarray([0.9, 0.9, 0.8, 0.8]),
        [],
        {},
        FailureAnalysisConfig(),
    )
    assert result == []


def test_analysis_config_rejects_unbounded_search_and_report_hash_detects_edits() -> (
    None
):
    with pytest.raises(ValueError):
        FailureAnalysisConfig(max_features=31)
    with pytest.raises(ValueError):
        FailureAnalysisConfig(max_pairwise_intersections=201)

    identity = {
        name: "a" * 64
        for name in (
            "package_manifest_sha256",
            "evaluation_manifest_sha256",
            "prediction_sha256",
            "dataset_fingerprint",
            "schema_fingerprint",
            "approved_plan_identity",
            "approved_plan_sha256",
            "model_sha256",
            "generated_source_sha256",
            "split_identity",
            "split_assignments_sha256",
        )
    }
    identity.update(
        experiment_id="EXP-2026-00001",
        model_name="candidate",
        estimator_class="sklearn.linear_model.LogisticRegression",
        task="binary_classification",
        training_mode="IN_MEMORY",
        evaluation_partition="validation",
    )
    payload: dict[str, Any] = {
        "schema_version": 1,
        "evidence_identity": identity,
        "analysis_config": FailureAnalysisConfig().model_dump(mode="json"),
        "task": "binary_classification",
        "global_metrics": {
            "evidence_kind": "verified_descriptive",
            "evaluation_rows": 1,
            "correct_predictions": 1,
            "errors": 0,
            "accuracy": 1.0,
            "error_rate": 0.0,
            "confusion_matrix": {
                "label_order": [0, 1],
                "actual_rows_predicted_columns": [[1, 0], [0, 0]],
            },
            "binary_positive_class": 1,
            "false_positives": 0,
            "false_negatives": 0,
        },
        "class_analysis": [
            {
                "label": 0,
                "support": 1,
                "predicted_count": 1,
                "true_positive": 1,
                "errors": 0,
                "precision": 1.0,
                "recall": 1.0,
                "f1": 1.0,
                "evidence_kind": "verified_descriptive",
            },
            {
                "label": 1,
                "support": 0,
                "predicted_count": 0,
                "true_positive": 0,
                "errors": 0,
                "precision": None,
                "recall": None,
                "f1": None,
                "evidence_kind": "verified_descriptive",
            },
        ],
        "regression_analysis": None,
        "confidence_analysis": ConfidenceAnalysis(
            status="unsupported", reason="no probabilities"
        ).model_dump(mode="json"),
        "cohort_findings": [],
        "representative_failures": [],
        "limitations": [],
        "provenance": AnalysisProvenance(
            engine_version="glassbox.failure-analysis/1",
            verified_evidence=True,
            source_dataset_verified=True,
            eligible_feature_count=0,
            analyzed_feature_count=0,
            evaluated_cohort_count=0,
            pairwise_intersection_count=0,
            statistical_test_count=0,
            statistical_correction="Holm-Bonferroni across evaluated cohorts",
            source_row_join="physical Parquet row ordinal",
            raw_feature_values_in_examples=False,
        ).model_dump(mode="json"),
    }
    report_hash = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
    report = FailureAnalysisReport.model_validate(
        {**payload, "report_hash": report_hash}
    )
    assert report.verify_hash()
    changed = report.model_copy(update={"global_metrics": {"evaluation_rows": 1}})
    assert not changed.verify_hash()

    invalid_metrics = dict(payload["global_metrics"])
    invalid_metrics["errors"] = 1
    with pytest.raises(ValueError, match="do not reconcile with confusion"):
        FailureAnalysisReport.model_validate(
            {
                **payload,
                "global_metrics": invalid_metrics,
                "report_hash": report_hash,
            }
        )

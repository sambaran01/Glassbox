"""Focused correctness tests for paired comparison semantics and metrics."""

from __future__ import annotations

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.api.app import _read_model_comparison_row_index
from glassbox.provenance.evaluation import (
    EvaluationEvidenceManifest,
    EvaluationPredictionArtifact,
    canonical_json_bytes,
)
from glassbox.reporting.failure_analysis import (
    AnalysisProvenance,
    CohortDimension,
    CohortFinding,
    ConfidenceAnalysis,
    EvidenceIdentity,
    FailureAnalysisConfig,
    FailureAnalysisReport,
)
from glassbox.reporting.model_comparison import (
    ModelComparisonConfig,
    ModelEvidenceIdentity,
    PairedRow,
    _AdmittedEvidence,
    _compare_admitted,
    _confusion,
    _dimension_matches,
    _regression_metrics,
)


def _identity(
    label: str,
    task: str,
    membership: str = "a" * 64,
    labels: list[str] | None = None,
) -> ModelEvidenceIdentity:
    return ModelEvidenceIdentity(
        experiment_id=f"EXP-2026-{1 if label == 'base' else 2:05d}",
        training_run_id=label,
        training_job_id=None,
        model_name=label,
        estimator_class="sklearn.test.Estimator",
        task=task,  # type: ignore[arg-type]
        dataset_fingerprint="1" * 64,
        schema_fingerprint="2" * 64,
        target_name="target",
        approved_plan_identity=("3" if label == "base" else "4") * 64,
        approved_plan_sha256=("5" if label == "base" else "6") * 64,
        model_sha256=("7" if label == "base" else "8") * 64,
        generated_source_sha256=("9" if label == "base" else "a") * 64,
        split_identity=("b" if label == "base" else "c") * 64,
        split_assignments_sha256=("d" if label == "base" else "e") * 64,
        validation_membership_sha256=membership,
        package_manifest_sha256=("f" if label == "base" else "0") * 64,
        evaluation_manifest_sha256=("1" if label == "base" else "2") * 64,
        prediction_sha256=("3" if label == "base" else "4") * 64,
        prediction_rows=4,
        validation_partition_rows=4,
        row_identity_scheme="sha256(dataset_fingerprint,split_identity,partition,source_row_id)/1",
        class_labels=(labels or ["no", "yes"]) if task != "regression" else [],
        probability_class_labels=[],
        split_strategy_sha256=("5" if label == "base" else "6") * 64,
    )


def _manifest(task: str, labels: list[str] | None = None) -> EvaluationEvidenceManifest:
    return EvaluationEvidenceManifest(
        status="available",
        experiment_id="EXP-2026-00001",
        model_name="model",
        estimator_class="sklearn.test.Estimator",
        metric="accuracy" if task != "regression" else "rmse",
        training_run_id="run",
        training_job_id=None,
        task=task,  # type: ignore[arg-type]
        training_mode="IN_MEMORY",
        dataset_fingerprint="1" * 64,
        dataset_sha256="1" * 64,
        schema_fingerprint="2" * 64,
        approved_plan_identity="3" * 64,
        approved_plan_sha256="4" * 64,
        model_artifact_path="model/model.joblib",
        model_sha256="5" * 64,
        generated_source_sha256="6" * 64,
        split_identity="7" * 64,
        split_assignments_sha256="8" * 64,
        class_labels=labels or ([] if task == "regression" else ["no", "yes"]),
        predictions=EvaluationPredictionArtifact(
            path="metadata/evaluation-predictions.parquet",
            sha256="a" * 64,
            size_bytes=16,
            rows=4,
            source_partition_rows=4,
            coverage="complete_partition",
            sampling_method="glassbox.deterministic_sample_indices/1",
            sampling_seed=1,
            row_identity_scheme="sha256(dataset_fingerprint,split_identity,partition,source_row_id)/1",
        ),
        integrity_sha256="9" * 64,
    )


def _evidence(
    label: str,
    task: str,
    rows: list[tuple[int, str, str, str]],
    *,
    membership: str = "a" * 64,
    labels: list[str] | None = None,
) -> _AdmittedEvidence:
    identity = _identity(label, task, membership, labels)
    manifest = _manifest(task, labels)
    table = pa.table(
        {
            "source_row_id": [item[0] for item in rows],
            "evaluation_row_id": [item[1] for item in rows],
            "evaluation_position": list(range(len(rows))),
            "actual": [item[2] for item in rows],
            "predicted": [item[3] for item in rows],
        }
    )
    return _AdmittedEvidence(identity, manifest, table, "target" * 10 + "11", label)


def test_classification_comparison_aligns_reordered_rows_by_source_identity() -> None:
    baseline = _evidence(
        "base",
        "binary_classification",
        [
            (2, "a" * 64, "yes", "yes"),
            (0, "b" * 64, "no", "no"),
            (3, "c" * 64, "no", "yes"),
            (1, "d" * 64, "yes", "no"),
        ],
    )
    candidate = _evidence(
        "candidate",
        "binary_classification",
        [
            (1, "d" * 64, "yes", "yes"),
            (3, "c" * 64, "no", "no"),
            (0, "b" * 64, "no", "no"),
            (2, "a" * 64, "yes", "no"),
        ],
    )
    report = _compare_admitted(
        baseline, candidate, ModelComparisonConfig(bootstrap_resamples=100), None, None
    )
    assert report.compatibility.outcome == "compatible_paired"
    assert report.compatibility.aligned_rows == 4
    assert report.alignment_sha256 is not None
    assert report.classification is not None
    assert report.classification[
        "baseline_confusion_actual_rows_predicted_columns"
    ] == [[1, 1], [1, 1]]
    assert report.classification[
        "candidate_confusion_actual_rows_predicted_columns"
    ] == [[2, 0], [1, 1]]
    assert report.classification["paired_correctness_transitions"] == {
        "both_correct": 1,
        "both_incorrect": 0,
        "baseline_correct_candidate_incorrect": 1,
        "baseline_incorrect_candidate_correct": 2,
    }
    assert report.classification["mcnemar"]["baseline_correct_candidate_wrong"] == 1
    class_metrics = report.classification["class_metrics"]
    assert class_metrics[1]["paired_correctness_transitions"] == {
        "both_correct": 0,
        "both_incorrect": 0,
        "baseline_correct_candidate_incorrect": 1,
        "baseline_incorrect_candidate_correct": 1,
    }
    assert report.verify_hash()
    assert report.canonical_bytes() == report.canonical_bytes()


def test_different_validation_membership_is_aggregate_only() -> None:
    rows = [(0, "a" * 64, "no", "no"), (1, "b" * 64, "yes", "yes")]
    baseline = _evidence("base", "binary_classification", rows)
    candidate = _evidence(
        "candidate", "binary_classification", rows, membership="b" * 64
    )
    report = _compare_admitted(
        baseline, candidate, ModelComparisonConfig(bootstrap_resamples=100), None, None
    )
    assert report.compatibility.outcome == "compatible_aggregate_only"
    assert report.classification is None
    assert report.alignment_sha256 is None
    assert report.aggregate_metrics is not None
    assert report.aggregate_metrics["paired_deltas"] == "unsupported"
    assert "validation_membership_differs" in report.compatibility.reason_codes


def test_different_dataset_does_not_align_equal_integer_positions() -> None:
    baseline = _evidence("base", "binary_classification", [(0, "a" * 64, "no", "no")])
    candidate = _evidence(
        "candidate", "binary_classification", [(0, "b" * 64, "no", "no")]
    )
    candidate.identity = candidate.identity.model_copy(
        update={"dataset_fingerprint": "9" * 64, "schema_fingerprint": "8" * 64}
    )

    report = _compare_admitted(
        baseline, candidate, ModelComparisonConfig(bootstrap_resamples=100), None, None
    )

    assert report.compatibility.outcome == "incompatible"
    assert report.compatibility.aligned_rows == 0
    assert report.compatibility.baseline_only_rows == 1
    assert report.compatibility.candidate_only_rows == 1
    assert report.alignment_sha256 is None


def test_class_order_difference_is_mapped_by_label_identity() -> None:
    baseline = _evidence(
        "base",
        "binary_classification",
        [(0, "a" * 64, "no", "no"), (1, "b" * 64, "yes", "no")],
    )
    candidate = _evidence(
        "candidate",
        "binary_classification",
        [(0, "a" * 64, "no", "no"), (1, "b" * 64, "yes", "yes")],
        labels=["yes", "no"],
    )
    report = _compare_admitted(
        baseline,
        candidate,
        ModelComparisonConfig(bootstrap_resamples=100),
        None,
        None,
    )
    assert report.compatibility.outcome == "compatible_paired"
    assert report.classification is not None
    assert report.classification["label_order"] == ["no", "yes"]
    assert report.classification[
        "candidate_confusion_actual_rows_predicted_columns"
    ] == [
        [1, 0],
        [0, 1],
    ]


def test_ground_truth_mismatch_fails_closed() -> None:
    baseline = _evidence("base", "binary_classification", [(0, "a" * 64, "no", "no")])
    candidate = _evidence(
        "candidate", "binary_classification", [(0, "a" * 64, "yes", "no")]
    )
    report = _compare_admitted(
        baseline, candidate, ModelComparisonConfig(bootstrap_resamples=100), None, None
    )
    assert report.compatibility.outcome == "incompatible"
    assert report.classification is None
    assert report.aggregate_metrics is None
    assert "ground_truth_mismatch" in report.compatibility.reason_codes


def test_stable_evaluation_identity_mismatch_never_pairs_by_position() -> None:
    baseline = _evidence("base", "binary_classification", [(7, "a" * 64, "no", "no")])
    candidate = _evidence(
        "candidate", "binary_classification", [(7, "b" * 64, "no", "no")]
    )

    report = _compare_admitted(
        baseline,
        candidate,
        ModelComparisonConfig(bootstrap_resamples=100),
        None,
        None,
    )

    assert report.compatibility.outcome == "compatible_aggregate_only"
    assert report.compatibility.aligned_rows == 0
    assert report.alignment_sha256 is None
    assert "exported_evaluation_rows_differ" in report.compatibility.reason_codes

    moved = _evidence("candidate", "binary_classification", [(8, "a" * 64, "no", "no")])
    remapped = _compare_admitted(
        baseline,
        moved,
        ModelComparisonConfig(bootstrap_resamples=100),
        None,
        None,
    )
    assert remapped.compatibility.outcome == "incompatible"
    assert "evaluation_row_identity_mismatch" in remapped.compatibility.reason_codes


def test_regression_metrics_match_independent_calculation_and_constant_r2() -> None:
    import numpy as np

    actual = np.asarray([1.0, 2.0, 3.0])
    predicted = np.asarray([2.0, 2.0, 1.0])
    metrics = _regression_metrics(actual, predicted)
    assert metrics["mae"] == pytest.approx(1.0)
    assert metrics["rmse"] == pytest.approx((5.0 / 3) ** 0.5)
    assert metrics["residual_bias_predicted_minus_actual"] == pytest.approx(-1.0 / 3)
    assert metrics["r2"] == pytest.approx(1.0 - 5.0 / 2.0)
    assert _regression_metrics(np.ones(3), np.ones(3))["r2"] is None


def test_regression_comparison_uses_documented_improvement_sign_and_tie_rule() -> None:
    baseline = _evidence(
        "base",
        "regression",
        [(0, "a" * 64, 1.0, 3.0), (1, "b" * 64, 2.0, 1.0), (2, "c" * 64, 3.0, 3.0)],
    )
    candidate = _evidence(
        "candidate",
        "regression",
        [
            (0, "a" * 64, 1.0, 2.0),
            (1, "b" * 64, 2.0, 0.0),
            (2, "c" * 64, 3.0, 3.0 + 1e-13),
        ],
    )
    report = _compare_admitted(
        baseline,
        candidate,
        ModelComparisonConfig(bootstrap_resamples=100),
        None,
        None,
    )
    assert report.compatibility.outcome == "compatible_paired"
    assert report.regression is not None
    assert report.regression["row_counts"] == {
        "improved": 1,
        "regressed": 1,
        "unchanged": 1,
    }
    assert report.regression["mae_delta_candidate_minus_baseline"] == pytest.approx(
        0.0, abs=1e-12
    )
    assert report.rows[0].transition == "improved"
    assert report.rows[0].improvement == pytest.approx(1.0)


def test_task_mismatch_is_incompatible_without_combined_metrics() -> None:
    baseline = _evidence("base", "binary_classification", [(0, "a" * 64, "no", "no")])
    candidate = _evidence("candidate", "regression", [(0, "b" * 64, 0.0, 0.0)])
    report = _compare_admitted(
        baseline,
        candidate,
        ModelComparisonConfig(bootstrap_resamples=100),
        None,
        None,
    )
    assert report.task == "mixed"
    assert report.compatibility.outcome == "incompatible"
    assert report.aggregate_metrics is None
    assert "task_mismatch" in report.compatibility.reason_codes


def test_multiclass_confusion_uses_label_identity_not_position() -> None:
    labels = ["class_b", "class_a", "class_c"]
    matrix = _confusion(
        labels,
        ["class_a", "class_b", "class_c"],
        ["class_b", "class_b", "class_c"],
    )
    assert matrix == [[1, 0, 0], [1, 0, 0], [0, 0, 1]]


def test_comparison_row_index_is_canonical_bounded_and_hash_verified(
    tmp_path,
) -> None:
    row = PairedRow(
        source_row_id=5,
        baseline_evaluation_row_id="a" * 64,
        candidate_evaluation_row_id="b" * 64,
        baseline_evaluation_position=2,
        candidate_evaluation_position=3,
        actual="yes",
        baseline_prediction="no",
        candidate_prediction="yes",
        transition="baseline_incorrect_candidate_correct",
    )
    line = canonical_json_bytes(row.model_dump(mode="json")) + b"\n"
    path = tmp_path / "rows.jsonl"
    path.write_bytes(line)
    digest = __import__("hashlib").sha256(line).hexdigest()

    actual = _read_model_comparison_row_index(path, digest, 1)

    assert actual == [row]
    with pytest.raises(ValueError, match="digest or row count"):
        _read_model_comparison_row_index(path, "c" * 64, 1)


def test_comparison_row_index_rejects_duplicate_or_unordered_source_ids(
    tmp_path,
) -> None:
    from glassbox.reporting.model_comparison import _publish_row_index

    row = PairedRow(
        source_row_id=5,
        baseline_evaluation_row_id="a" * 64,
        candidate_evaluation_row_id="b" * 64,
        baseline_evaluation_position=2,
        candidate_evaluation_position=3,
        actual="yes",
        baseline_prediction="no",
        candidate_prediction="yes",
        transition="baseline_incorrect_candidate_correct",
    )
    path = tmp_path / "rows.jsonl"
    digest = _publish_row_index(
        path, [row, row.model_copy(update={"source_row_id": 5})]
    )
    assert list(tmp_path.glob(".comparison-rows-*.tmp")) == []
    with pytest.raises(ValueError, match="duplicated or unordered"):
        _read_model_comparison_row_index(path, digest, 2)


def test_segment_dimension_predicates_cover_categories_ranges_and_missing() -> None:
    assert _dimension_matches(
        "rain", CohortDimension(feature="weather", kind="category", value="rain")
    )
    assert not _dimension_matches(
        "sun", CohortDimension(feature="weather", kind="category", value="rain")
    )
    assert _dimension_matches(
        2.0,
        CohortDimension(
            feature="amount",
            kind="numeric_range",
            lower=1.0,
            upper=2.0,
            upper_inclusive=True,
        ),
    )
    assert not _dimension_matches(
        2.0,
        CohortDimension(
            feature="amount",
            kind="numeric_range",
            lower=1.0,
            upper=2.0,
        ),
    )
    assert _dimension_matches(None, CohortDimension(feature="amount", kind="missing"))
    assert not _dimension_matches(
        float("nan"),
        CohortDimension(feature="weather", kind="category", value="rain"),
    )


def _failure_report_for_identity(
    evidence: _AdmittedEvidence, *, performance: float
) -> FailureAnalysisReport:
    identity = evidence.identity
    evidence_identity = EvidenceIdentity(
        package_manifest_sha256=identity.package_manifest_sha256,
        evaluation_manifest_sha256=identity.evaluation_manifest_sha256,
        prediction_sha256=identity.prediction_sha256,
        dataset_fingerprint=identity.dataset_fingerprint,
        schema_fingerprint=identity.schema_fingerprint,
        approved_plan_identity=identity.approved_plan_identity,
        approved_plan_sha256=identity.approved_plan_sha256,
        model_sha256=identity.model_sha256,
        generated_source_sha256=identity.generated_source_sha256,
        split_identity=identity.split_identity,
        split_assignments_sha256=identity.split_assignments_sha256,
        experiment_id=identity.experiment_id,
        model_name=identity.model_name,
        estimator_class=identity.estimator_class,
        task=identity.task,
        training_mode="IN_MEMORY",
        evaluation_partition="validation",
    )
    dimension = CohortDimension(feature="weather", kind="category", value="rain")
    finding = CohortFinding(
        finding_id="f" * 64,
        dimensions=[dimension],
        metric="error_rate",
        cohort_rows=2,
        evaluation_fraction=0.5,
        error_count=int(performance * 2),
        absolute_loss_sum=None,
        performance=performance,
        complement_rows=2,
        complement_performance=0.0,
        overall_baseline=performance / 2,
        absolute_difference=performance / 2,
        relative_difference=None,
        performance_interval_95=[0.0, 1.0],
        complement_interval_95=[0.0, 0.5],
        difference_interval_95=[0.0, 1.0],
        minimum_support_met=True,
        p_value=None,
        adjusted_p_value=None,
        statistical_status="exploratory",
        evidence_kind="exploratory_association",
        description="Rain cohort descriptive error rate.",
        representative_evaluation_row_ids=[],
    )
    report = FailureAnalysisReport.model_construct(
        schema_version=1,
        evidence_identity=evidence_identity,
        analysis_config=FailureAnalysisConfig(),
        task=identity.task,
        global_metrics={},
        class_analysis=[],
        regression_analysis=None,
        confidence_analysis=ConfidenceAnalysis(
            status="unsupported", reason="fixture has no probability artifact"
        ),
        cohort_findings=[finding],
        representative_failures=[],
        limitations=[],
        provenance=AnalysisProvenance(
            engine_version="glassbox.failure-analysis/1",
            verified_evidence=True,
            source_dataset_verified=True,
            eligible_feature_count=1,
            analyzed_feature_count=1,
            evaluated_cohort_count=1,
            pairwise_intersection_count=0,
            statistical_test_count=0,
            statistical_correction="Holm-Bonferroni across evaluated cohorts",
            source_row_join="physical Parquet row ordinal",
            raw_feature_values_in_examples=False,
        ),
        report_hash="0" * 64,
    )
    return _rehash_failure_report(report)


def _rehash_failure_report(report: FailureAnalysisReport) -> FailureAnalysisReport:
    digest = (
        __import__("hashlib")
        .sha256(
            canonical_json_bytes(
                report.model_dump(mode="json", exclude={"report_hash"})
            )
        )
        .hexdigest()
    )
    return report.model_copy(update={"report_hash": digest})


def test_paired_segments_recompute_membership_and_improvement(tmp_path) -> None:
    baseline = _evidence(
        "base",
        "binary_classification",
        [
            (0, "a" * 64, "yes", "no"),
            (1, "b" * 64, "yes", "yes"),
            (2, "c" * 64, "no", "no"),
            (3, "d" * 64, "no", "no"),
        ],
    )
    candidate = _evidence(
        "candidate",
        "binary_classification",
        [
            (0, "a" * 64, "yes", "yes"),
            (1, "b" * 64, "yes", "yes"),
            (2, "c" * 64, "no", "yes"),
            (3, "d" * 64, "no", "no"),
        ],
    )
    dataset = tmp_path / "segments.parquet"
    pq.write_table(
        pa.table(
            {
                "weather": ["rain", "rain", "sun", "sun"],
                "amount": [0.0, 1.0, 2.0, 3.0],
                "target": ["yes", "yes", "no", "no"],
            }
        ),
        dataset,
    )
    for evidence in (baseline, candidate):
        evidence.dataset_path = dataset
        evidence.inference_features = frozenset({"weather", "amount"})
    rain_report = _failure_report_for_identity(baseline, performance=0.5)
    rain_finding = rain_report.cohort_findings[0]
    overlapping_finding = rain_finding.model_copy(
        update={
            "finding_id": "e" * 64,
            "dimensions": [
                CohortDimension(
                    feature="amount",
                    kind="numeric_range",
                    lower=0.0,
                    upper=2.0,
                    upper_inclusive=True,
                )
            ],
            "cohort_rows": 3,
            "evaluation_fraction": 0.75,
            "error_count": 1,
            "performance": 1.0 / 3.0,
            "complement_rows": 1,
            "overall_baseline": 0.25,
            "absolute_difference": 1.0 / 12.0,
            "description": "Low amount range descriptive error rate.",
        }
    )
    baseline_report = _rehash_failure_report(
        rain_report.model_copy(
            update={"cohort_findings": [rain_finding, overlapping_finding]}
        )
    )
    candidate_report = _rehash_failure_report(
        _failure_report_for_identity(candidate, performance=0.0).model_copy(
            update={"cohort_findings": []}
        )
    )

    report = _compare_admitted(
        baseline,
        candidate,
        ModelComparisonConfig(bootstrap_resamples=100),
        baseline_report,
        candidate_report,
    )

    assert report.segments["status"] == "available"
    segment = next(
        item
        for item in report.segments["items"]
        if item["dimensions"][0]["feature"] == "weather"
    )
    assert segment["support"] == 2
    assert segment["complement_support"] == 2
    assert segment["baseline"] == 0.5
    assert segment["candidate"] == 0.0
    assert segment["paired_row_counts"] == {
        "improved": 1,
        "regressed": 0,
        "unchanged": 1,
    }
    assert segment["paired_uncertainty"]["status"] == "unsupported"
    assert segment["discovered_by"] == ["baseline"]
    segment_id = segment["segment_id"]
    assert {
        row.source_row_id for row in report.rows if segment_id in row.segment_ids
    } == {0, 1}
    assert any(len(row.segment_ids) > 1 for row in report.rows)
    assert all(row.segment_ids == sorted(set(row.segment_ids)) for row in report.rows)

    candidate.inference_features = frozenset()
    blocked_report = _compare_admitted(
        baseline,
        candidate,
        ModelComparisonConfig(bootstrap_resamples=100),
        baseline_report,
        candidate_report,
    )
    assert blocked_report.segments["status"] == "unsupported"
    assert "approved by both immutable plans" in blocked_report.segments["reason"]


def test_corrupted_f1a_prediction_package_is_rejected_before_comparison(
    tmp_path, monkeypatch
) -> None:
    from tests.unit.test_evaluation_evidence import (
        DATASET,
        SCHEMA,
        _build_package,
    )

    import glassbox.reporting.model_comparison as comparison

    baseline_package = _build_package(
        tmp_path, task="binary_classification", probabilities=True, variant="base"
    )
    candidate_package = _build_package(
        tmp_path,
        task="binary_classification",
        probabilities=True,
        variant="candidate",
    )
    registered_dataset = tmp_path / "registered.parquet"
    pq.write_table(pa.table({"feature": [0, 1, 0, 1, 1]}), registered_dataset)
    monkeypatch.setattr(comparison, "dataset_hash", lambda _path: DATASET)
    monkeypatch.setattr(comparison, "schema_hash", lambda _schema: SCHEMA)

    prediction_path = candidate_package / "metadata" / "evaluation-predictions.parquet"
    prediction_path.write_bytes(prediction_path.read_bytes() + b"tampered")

    with pytest.raises(
        comparison.ModelComparisonError, match="F1-A evidence verification failed"
    ):
        comparison.compare_verified_models(
            baseline_package,
            candidate_package,
            registered_dataset,
            registered_dataset,
            ModelComparisonConfig(bootstrap_resamples=100),
        )

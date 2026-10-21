"""F1-E deterministic admission and read-only report tests."""

from __future__ import annotations

import pytest

from glassbox.modeling.trainers import default_registry
from glassbox.plans.schema import validate_approved_plan
from glassbox.provenance.evaluation import (
    EvaluationEvidenceManifest,
    EvaluationPredictionArtifact,
)
from glassbox.reporting.feature_eligibility import report_source_feature_names
from glassbox.reporting.improvement_advice import (
    AdvisorConfig,
    ImprovementAdviceError,
    _selected_comparison_identity,
    generate_improvement_advice,
    registered_capabilities,
)
from glassbox.reporting.model_comparison import (
    MODEL_COMPARISON_VERSION,
    CompatibilityAssessment,
    ModelComparisonConfig,
    ModelComparisonReport,
    ModelEvidenceIdentity,
)
from tests.unit.test_training_ir import _approved_plan


def test_report_derived_target_ranges_do_not_become_feature_filters() -> None:
    regression = report_source_feature_names(
        [("target_value", "target_range"), ("feature_a", "numeric_range")],
        task="regression",
    )
    assert regression == {"feature_a"}

    with pytest.raises(ValueError, match="target-range dimension"):
        report_source_feature_names(
            [("target_value", "target_range")], task="binary_classification"
        )


def _verified_manifest(plan: object) -> EvaluationEvidenceManifest:
    approved = plan  # keep the fixture helper's return type local to the test
    identity = validate_approved_plan(approved)  # type: ignore[arg-type]
    return EvaluationEvidenceManifest(
        status="available",
        experiment_id="EXP-2026-00001",
        model_name="logistic",
        estimator_class="sklearn.linear_model.LogisticRegression",
        metric="roc_auc",
        training_run_id="run-evidence-1",
        training_job_id="1" * 32,
        task="binary_classification",
        training_mode="IN_MEMORY",
        dataset_fingerprint="a" * 64,
        dataset_sha256="a" * 64,
        schema_fingerprint="b" * 64,
        approved_plan_identity=identity,
        approved_plan_sha256="c" * 64,
        model_artifact_path="model/model.joblib",
        model_sha256="d" * 64,
        generated_source_sha256="e" * 64,
        split_identity="f" * 64,
        split_assignments_sha256="0" * 64,
        class_labels=["no", "yes"],
        predictions=EvaluationPredictionArtifact(
            path="metadata/evaluation-predictions.parquet",
            sha256="1" * 64,
            size_bytes=2048,
            rows=4,
            source_partition_rows=4,
            coverage="complete_partition",
            sampling_method="glassbox.deterministic_sample_indices/1",
            sampling_seed=7,
            row_identity_scheme=(
                "sha256(dataset_fingerprint,split_identity,partition,source_row_id)/1"
            ),
        ),
        integrity_sha256="2" * 64,
    )


def test_insufficient_evidence_is_deterministic_and_does_not_mutate_plan() -> None:
    plan = _approved_plan()
    approved_identity = validate_approved_plan(plan)
    manifest = _verified_manifest(plan)
    capabilities = registered_capabilities(manifest.task, manifest.training_mode)
    before = plan.model_dump(mode="json")

    first = generate_improvement_advice(
        manifest,
        None,
        None,
        plan,
        capabilities,
        AdvisorConfig(),
        package_manifest_sha256="3" * 64,
        evaluation_manifest_sha256="4" * 64,
        eligible_features=["x"],
    )
    second = generate_improvement_advice(
        manifest,
        None,
        None,
        plan,
        capabilities,
        AdvisorConfig(),
        package_manifest_sha256="3" * 64,
        evaluation_manifest_sha256="4" * 64,
        eligible_features=["x"],
    )

    assert first.status == "INSUFFICIENT_EVIDENCE"
    assert first.recommendations == []
    assert first.reason_codes == [
        "NO_RULE_THRESHOLD_MET",
        "F1B_REPORT_NOT_PROVIDED",
        "F1D_REPORT_NOT_PROVIDED",
    ]
    assert first.report_sha256 == second.report_sha256
    assert first.verify_hash()
    assert first.approved_plan_identity == approved_identity
    assert plan.model_dump(mode="json") == before
    assert default_registry().get("logistic") is not None


def test_advisor_fails_closed_on_target_or_excluded_features() -> None:
    plan = _approved_plan()
    manifest = _verified_manifest(plan)
    capabilities = registered_capabilities(manifest.task, manifest.training_mode)

    for blocked in ("y", "leaky", "email"):
        with pytest.raises(ImprovementAdviceError, match="eligible-feature set"):
            generate_improvement_advice(
                manifest,
                None,
                None,
                plan,
                capabilities,
                package_manifest_sha256="3" * 64,
                evaluation_manifest_sha256="4" * 64,
                eligible_features=["x", blocked],
            )


def test_advisor_rejects_evidence_without_durable_training_identity() -> None:
    plan = _approved_plan()
    manifest = _verified_manifest(plan).model_copy(update={"training_job_id": None})

    with pytest.raises(ImprovementAdviceError, match="durable training run"):
        generate_improvement_advice(
            manifest,
            None,
            None,
            plan,
            registered_capabilities(manifest.task, manifest.training_mode),
            package_manifest_sha256="3" * 64,
            evaluation_manifest_sha256="4" * 64,
            eligible_features=["x"],
        )


def test_comparison_admission_binds_full_selected_run_identity() -> None:
    plan = _approved_plan()
    manifest = _verified_manifest(plan)
    package_sha = "3" * 64
    evaluation_sha = "4" * 64

    selected = ModelEvidenceIdentity(
        experiment_id=manifest.experiment_id,
        training_run_id=manifest.training_run_id,
        training_job_id=manifest.training_job_id,
        model_name=manifest.model_name,
        estimator_class=manifest.estimator_class or "",
        task=manifest.task,
        dataset_fingerprint=manifest.dataset_fingerprint,
        schema_fingerprint=manifest.schema_fingerprint,
        target_name=plan.configurations[manifest.model_name].problem.target,
        approved_plan_identity=manifest.approved_plan_identity or "",
        approved_plan_sha256=manifest.approved_plan_sha256 or "",
        model_sha256=manifest.model_sha256 or "",
        generated_source_sha256=manifest.generated_source_sha256 or "",
        split_identity=manifest.split_identity or "",
        split_assignments_sha256=manifest.split_assignments_sha256 or "",
        validation_membership_sha256="5" * 64,
        package_manifest_sha256=package_sha,
        evaluation_manifest_sha256=evaluation_sha,
        prediction_sha256=manifest.predictions.sha256,  # type: ignore[union-attr]
        prediction_rows=manifest.predictions.rows,  # type: ignore[union-attr]
        validation_partition_rows=manifest.predictions.source_partition_rows,  # type: ignore[union-attr]
        row_identity_scheme=manifest.predictions.row_identity_scheme,  # type: ignore[union-attr]
        class_labels=manifest.class_labels,
        probability_class_labels=manifest.probability_class_labels,
        split_strategy_sha256="6" * 64,
    )
    other = selected.model_copy(
        update={
            "experiment_id": "EXP-2026-00002",
            "training_run_id": "other-run",
            "training_job_id": "2" * 32,
        }
    )
    report = ModelComparisonReport(
        schema_version=1,
        version=MODEL_COMPARISON_VERSION,
        baseline=selected,
        candidate=other,
        task=manifest.task,
        compatibility=CompatibilityAssessment(
            outcome="compatible_paired",
            reason_codes=[],
            explanations=[],
            baseline_only_rows=0,
            candidate_only_rows=0,
            aligned_rows=4,
        ),
        analysis_config=ModelComparisonConfig(),
        analysis_config_sha256="7" * 64,
        metric_definitions={},
        aggregate_metrics={},
        classification={},
        regression=None,
        segments={},
        limitations=[],
        report_sha256="8" * 64,
    )

    assert _selected_comparison_identity(
        report, manifest, plan, package_sha, evaluation_sha
    )
    for field in (
        "dataset_fingerprint",
        "schema_fingerprint",
        "split_identity",
        "split_assignments_sha256",
        "approved_plan_identity",
        "generated_source_sha256",
        "prediction_sha256",
    ):
        altered = selected.model_copy(update={field: "9" * 64})
        mismatched = report.model_copy(update={"baseline": altered})
        assert not _selected_comparison_identity(
            mismatched, manifest, plan, package_sha, evaluation_sha
        ), field


def test_capability_registry_cannot_be_overridden_by_caller() -> None:
    plan = _approved_plan()
    manifest = _verified_manifest(plan)

    with pytest.raises(ImprovementAdviceError, match="registry is stale"):
        generate_improvement_advice(
            manifest,
            None,
            None,
            plan,
            ["unsupported_estimator"],
            package_manifest_sha256="3" * 64,
            evaluation_manifest_sha256="4" * 64,
            eligible_features=["x"],
        )

# ruff: noqa: E501
"""Deterministic, read-only improvement proposals grounded in verified reports.

F1-E does not train models or edit approved plans. Recommendations are
reviewable investigative proposals; a separate approved plan is required
before any experiment can run.
"""

from __future__ import annotations

import hashlib
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from glassbox.plans.schema import PlanDocument, validate_approved_plan
from glassbox.provenance.evaluation import (
    EvaluationEvidenceManifest,
    canonical_json_bytes,
)
from glassbox.reporting.failure_analysis import FailureAnalysisReport
from glassbox.reporting.model_comparison import ModelComparisonReport

IMPROVEMENT_ADVICE_VERSION = "glassbox.improvement-advice/1"
RULE_REGISTRY_VERSION = "glassbox.improvement-advice-rules/1"
_HASH_PATTERN = r"^[0-9a-f]{64}$"
RecommendationCategory = Literal[
    "model_capacity",
    "class_performance",
    "calibration",
    "regression_error",
    "cohort_specific",
    "comparison_follow_up",
]
EvidenceStrength = Literal[
    "strong_descriptive_evidence",
    "exploratory_evidence",
    "insufficient_evidence",
]


class ImprovementAdviceError(ValueError):
    """Evidence or approved-plan bindings failed admission."""


class AdvisorConfig(BaseModel):
    """Deterministic rule thresholds. Bounds prevent unbounded report growth."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    min_cohort_rows: int = Field(default=30, ge=2, le=20_000)
    min_class_support: int = Field(default=30, ge=2, le=20_000)
    high_error_rate: float = Field(default=0.2, ge=0.0, le=1.0)
    low_class_recall: float = Field(default=0.7, ge=0.0, le=1.0)
    high_calibration_error: float = Field(default=0.1, ge=0.0, le=1.0)
    min_cohort_error_difference: float = Field(default=0.1, ge=0.0, le=1.0)
    minimum_meaningful_improvement: float = Field(default=0.01, ge=0.0, le=1.0)
    regression_tolerance: float = Field(default=0.02, ge=0.0, le=1.0)
    max_recommendations: int = Field(default=6, ge=0, le=12)


class AdviceEvidenceIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    experiment_id: str
    training_job_id: str
    training_run_id: str
    model_name: str
    estimator_class: str
    task: Literal["binary_classification", "multiclass_classification", "regression"]
    dataset_fingerprint: str = Field(pattern=_HASH_PATTERN)
    schema_fingerprint: str = Field(pattern=_HASH_PATTERN)
    approved_plan_identity: str = Field(pattern=_HASH_PATTERN)
    approved_plan_sha256: str = Field(pattern=_HASH_PATTERN)
    model_sha256: str = Field(pattern=_HASH_PATTERN)
    generated_source_sha256: str = Field(pattern=_HASH_PATTERN)
    split_identity: str = Field(pattern=_HASH_PATTERN)
    split_assignments_sha256: str = Field(pattern=_HASH_PATTERN)
    evaluation_partition: Literal["validation"]
    evaluation_manifest_sha256: str = Field(pattern=_HASH_PATTERN)
    prediction_sha256: str = Field(pattern=_HASH_PATTERN)
    package_manifest_sha256: str = Field(pattern=_HASH_PATTERN)
    failure_report_sha256: str | None = Field(default=None, pattern=_HASH_PATTERN)
    comparison_report_sha256: str | None = Field(default=None, pattern=_HASH_PATTERN)


class ExperimentProposal(BaseModel):
    """A human-reviewed experiment proposal; never an execution request."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    proposal_id: str = Field(pattern=_HASH_PATTERN)
    recommendation_id: str = Field(pattern=_HASH_PATTERN)
    proposal_type: Literal["investigative", "executable"] = "investigative"
    execution_status: Literal["human_plan_required"] = "human_plan_required"
    baseline_identity: dict[str, str]
    supported_change: dict[str, Any]
    required_plan_changes: list[str]
    invariant_constraints: list[str]
    validation_metrics: list[str]
    monitored_cohorts: list[str]
    acceptance_criteria: list[str]
    limitations: list[str]


class ImprovementRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    recommendation_id: str = Field(pattern=_HASH_PATTERN)
    rule_id: str
    category: RecommendationCategory
    rank: int = Field(ge=1)
    ranking_reasons: list[str]
    evidence_strength: EvidenceStrength
    observed_evidence: list[dict[str, Any]]
    hypothesis: str
    proposed_experiment: ExperimentProposal
    expected_trade_offs: list[str]
    validation_metrics: list[str]
    required_evidence: list[str]
    limitations: list[str]


class ImprovementAdviceReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1]
    version: Literal["glassbox.improvement-advice/1"]
    rule_registry_version: Literal["glassbox.improvement-advice-rules/1"]
    status: Literal["available", "INSUFFICIENT_EVIDENCE"]
    reason_codes: list[str]
    evidence_identity: AdviceEvidenceIdentity
    analysis_config: AdvisorConfig
    analysis_config_sha256: str = Field(pattern=_HASH_PATTERN)
    approved_plan_identity: str = Field(pattern=_HASH_PATTERN)
    supported_capabilities: list[str]
    recommendations: list[ImprovementRecommendation]
    limitations: list[str]
    report_sha256: str = Field(pattern=_HASH_PATTERN)

    def verify_hash(self) -> bool:
        payload = self.model_dump(mode="json", exclude={"report_sha256"})
        return (
            hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
            == self.report_sha256
        )

    def canonical_bytes(self) -> bytes:
        if not self.verify_hash():
            raise ImprovementAdviceError("improvement-advice report hash mismatch")
        return canonical_json_bytes(self.model_dump(mode="json"))


def registered_capabilities(task: str, training_mode: str) -> list[str]:
    """Return built-in estimator capabilities from the actual trainer registry."""
    from glassbox.modeling.trainers import default_registry

    mode_attribute = {
        "IN_MEMORY": "supports_in_memory",
        "SAMPLED": "supports_in_memory",
        "OUT_OF_CORE": "supports_out_of_core",
    }.get(training_mode)
    if mode_attribute is None:
        return []
    return sorted(
        trainer.name
        for trainer in default_registry().list_trainers()
        if task in trainer.tasks and bool(getattr(trainer, mode_attribute, False))
    )


def _supported_estimator_parameters(model_name: str, task: str) -> set[str]:
    """Inspect registered constructor parameters without fitting a model."""
    from glassbox.modeling.experiment import ModelSpec
    from glassbox.modeling.trainers import default_registry

    try:
        trainer = default_registry().get(model_name)
        estimator = trainer.build_estimator(
            ModelSpec(name=model_name, params={"task": task})
        )
        return set(estimator.get_params(deep=False))
    except (AttributeError, TypeError, ValueError):
        return set()


def _selected_comparison_identity(
    report: ModelComparisonReport,
    manifest: EvaluationEvidenceManifest,
    approved_plan: PlanDocument,
    package_manifest_sha256: str,
    evaluation_manifest_sha256: str,
) -> bool:
    predictions = manifest.predictions
    if predictions is None:
        return False
    for side in (report.baseline, report.candidate):
        if (
            side.training_job_id == manifest.training_job_id
            and side.training_run_id == manifest.training_run_id
            and side.experiment_id == manifest.experiment_id
            and side.model_name == manifest.model_name
            and side.estimator_class == manifest.estimator_class
            and side.task == manifest.task
            and side.dataset_fingerprint == manifest.dataset_fingerprint
            and side.schema_fingerprint == manifest.schema_fingerprint
            and side.target_name
            == approved_plan.configurations[manifest.model_name].problem.target
            and side.approved_plan_identity == manifest.approved_plan_identity
            and side.approved_plan_sha256 == manifest.approved_plan_sha256
            and side.model_sha256 == manifest.model_sha256
            and side.generated_source_sha256 == manifest.generated_source_sha256
            and side.split_identity == manifest.split_identity
            and side.split_assignments_sha256 == manifest.split_assignments_sha256
            and side.package_manifest_sha256 == package_manifest_sha256
            and side.evaluation_manifest_sha256 == evaluation_manifest_sha256
            and side.prediction_sha256 == predictions.sha256
            and side.prediction_rows == predictions.rows
            and side.validation_partition_rows == predictions.source_partition_rows
            and side.row_identity_scheme == predictions.row_identity_scheme
            and side.class_labels == manifest.class_labels
            and side.probability_class_labels == manifest.probability_class_labels
        ):
            return True
    return False


def _evidence_identity(
    manifest: EvaluationEvidenceManifest,
    approved_plan: PlanDocument,
    package_manifest_sha256: str,
    evaluation_manifest_sha256: str,
    failure: FailureAnalysisReport | None,
    comparison: ModelComparisonReport | None,
) -> AdviceEvidenceIdentity:
    required = {
        "approved_plan_identity": manifest.approved_plan_identity,
        "approved_plan_sha256": manifest.approved_plan_sha256,
        "estimator_class": manifest.estimator_class,
        "model_sha256": manifest.model_sha256,
        "generated_source_sha256": manifest.generated_source_sha256,
        "split_identity": manifest.split_identity,
        "split_assignments_sha256": manifest.split_assignments_sha256,
        "predictions": manifest.predictions,
    }
    if any(value is None for value in required.values()):
        raise ImprovementAdviceError("F1-A evidence is incomplete")
    predictions = manifest.predictions
    if predictions is None:
        raise ImprovementAdviceError("F1-A prediction artifact is unavailable")
    if failure is not None:
        identity = failure.evidence_identity
        if (
            identity.experiment_id != manifest.experiment_id
            or identity.package_manifest_sha256 != package_manifest_sha256
            or identity.evaluation_manifest_sha256 != evaluation_manifest_sha256
            or identity.model_sha256 != manifest.model_sha256
            or identity.approved_plan_identity != manifest.approved_plan_identity
            or identity.dataset_fingerprint != manifest.dataset_fingerprint
            or identity.schema_fingerprint != manifest.schema_fingerprint
            or identity.model_name != manifest.model_name
            or identity.task != manifest.task
            or identity.split_identity != manifest.split_identity
            or identity.prediction_sha256 != predictions.sha256
            or not failure.verify_hash()
        ):
            raise ImprovementAdviceError(
                "F1-B report does not match verified F1-A evidence"
            )
    if comparison is not None:
        if (
            not comparison.verify_hash()
            or comparison.task != manifest.task
            or comparison.compatibility.outcome != "compatible_paired"
            or not _selected_comparison_identity(
                comparison,
                manifest,
                approved_plan,
                package_manifest_sha256,
                evaluation_manifest_sha256,
            )
        ):
            raise ImprovementAdviceError(
                "F1-D report is invalid, unpaired, or mismatched to the selected run"
            )
    return AdviceEvidenceIdentity(
        experiment_id=manifest.experiment_id,
        training_job_id=manifest.training_job_id or "",
        training_run_id=manifest.training_run_id,
        model_name=manifest.model_name,
        estimator_class=manifest.estimator_class or "",
        task=manifest.task,
        dataset_fingerprint=manifest.dataset_fingerprint,
        schema_fingerprint=manifest.schema_fingerprint,
        approved_plan_identity=manifest.approved_plan_identity or "",
        approved_plan_sha256=manifest.approved_plan_sha256 or "",
        model_sha256=manifest.model_sha256 or "",
        generated_source_sha256=manifest.generated_source_sha256 or "",
        split_identity=manifest.split_identity or "",
        split_assignments_sha256=manifest.split_assignments_sha256 or "",
        evaluation_partition=manifest.evaluation_partition,
        evaluation_manifest_sha256=evaluation_manifest_sha256,
        prediction_sha256=predictions.sha256,
        package_manifest_sha256=package_manifest_sha256,
        failure_report_sha256=failure.report_hash if failure is not None else None,
        comparison_report_sha256=(
            comparison.report_sha256 if comparison is not None else None
        ),
    )


def _finding_evidence(finding: Any) -> dict[str, Any]:
    dims: list[dict[str, Any]] = []
    for dimension in finding.dimensions:
        dims.append(
            {
                "feature": dimension.feature,
                "kind": dimension.kind,
            }
        )
    return {
        "finding_id": finding.finding_id,
        "dimensions": dims,
        "metric": finding.metric,
        "support": finding.cohort_rows,
        "complement_support": finding.complement_rows,
        "evaluation_fraction": finding.evaluation_fraction,
        "performance": finding.performance,
        "complement_performance": finding.complement_performance,
        "overall_baseline": finding.overall_baseline,
        "absolute_difference": finding.absolute_difference,
        "difference_interval_95": finding.difference_interval_95,
        "adjusted_p_value": finding.adjusted_p_value,
        "statistical_status": finding.statistical_status,
        "evidence_kind": finding.evidence_kind,
    }


def _dimension_label(dimensions: list[dict[str, Any]]) -> str:
    pieces: list[str] = []
    for dimension in dimensions:
        name = dimension.get("feature")
        kind = dimension.get("kind")
        if kind == "class_label":
            pieces.append("actual-class segment")
        elif kind == "target_range":
            pieces.append("target-value range (monitoring only)")
        elif kind == "numeric_range":
            pieces.append(f"{name} numeric range")
        elif kind == "missing":
            pieces.append(f"{name} missingness")
        elif kind in {"category", "other_categories", "unseen_category"}:
            pieces.append(f"{name} category segment")
        else:
            pieces.append(f"{name} segment")
    return " and ".join(pieces) or "the evaluated cohort"


def _probability_for_label(
    probabilities: list[dict[str, Any]] | None, label: Any
) -> float | None:
    if probabilities is None:
        return None
    for item in probabilities:
        if item.get("label") == label:
            value = item.get("probability")
            if isinstance(value, (int, float)) and 0 <= value <= 1:
                return float(value)
    return None


def _recommendation(
    *,
    rule_id: str,
    category: RecommendationCategory,
    evidence: list[dict[str, Any]],
    hypothesis: str,
    change: dict[str, Any],
    required_plan_changes: list[str],
    monitored_cohorts: list[str],
    validation_metrics: list[str],
    tradeoffs: list[str],
    strength: EvidenceStrength,
    ranking_reasons: list[str],
    limitations: list[str],
    evidence_identity: AdviceEvidenceIdentity,
    config: AdvisorConfig,
) -> ImprovementRecommendation:
    material = {
        "rule_id": rule_id,
        "rule_registry_version": RULE_REGISTRY_VERSION,
        "analysis_config": config.model_dump(mode="json"),
        "evidence_identity": evidence_identity.model_dump(mode="json"),
        "evidence": evidence,
        "change": change,
    }
    recommendation_id = hashlib.sha256(canonical_json_bytes(material)).hexdigest()
    proposal_material = {
        "recommendation_id": recommendation_id,
        "hypothesis": hypothesis,
        "supported_change": change,
        "required_plan_changes": required_plan_changes,
    }
    proposal_id = hashlib.sha256(canonical_json_bytes(proposal_material)).hexdigest()
    proposal = ExperimentProposal(
        proposal_id=proposal_id,
        recommendation_id=recommendation_id,
        baseline_identity={
            "experiment_id": evidence_identity.experiment_id,
            "training_job_id": evidence_identity.training_job_id,
            "model_sha256": evidence_identity.model_sha256,
            "approved_plan_identity": evidence_identity.approved_plan_identity,
        },
        supported_change=change,
        required_plan_changes=required_plan_changes,
        invariant_constraints=[
            "Keep target and task semantics unchanged.",
            "Use the same verified dataset and compatible held-out row population.",
            "Keep the original approved plan and model artifacts immutable.",
            "Create and approve a separate plan before training; advice never queues training.",
        ],
        validation_metrics=validation_metrics,
        monitored_cohorts=monitored_cohorts,
        acceptance_criteria=[
            "Bind the newly trained candidate run and model artifact to its separate approved plan before analysis.",
            "Require at least "
            f"{config.minimum_meaningful_improvement:g} primary-metric improvement.",
            f"Limit guardrail regressions to {config.regression_tolerance:g} or less.",
            "Require paired F1-D evidence on a compatible held-out population "
            "and report uncertainty.",
            "Treat repeated use of validation evidence for selection as "
            "exploratory; prefer an untouched final test set.",
        ],
        limitations=limitations,
    )
    return ImprovementRecommendation(
        recommendation_id=recommendation_id,
        rule_id=rule_id,
        category=category,
        rank=1,
        ranking_reasons=[
            *ranking_reasons,
            "Complexity, runtime, and monetary cost are unknown until measured by a completed worker run.",
        ],
        evidence_strength=strength,
        observed_evidence=evidence,
        hypothesis=hypothesis,
        proposed_experiment=proposal,
        expected_trade_offs=tradeoffs,
        validation_metrics=validation_metrics,
        required_evidence=[
            "A newly approved plan revision",
            "Fresh verified F1-A predictions",
            "F1-B failure analysis for monitored cohorts",
            "F1-D paired comparison against the named baseline",
        ],
        limitations=limitations,
    )


def generate_improvement_advice(
    verified_evaluation: EvaluationEvidenceManifest,
    verified_failure_report: FailureAnalysisReport | None,
    verified_comparison_report: ModelComparisonReport | None,
    approved_plan: PlanDocument,
    supported_capabilities: list[str],
    advisor_config: AdvisorConfig | None = None,
    *,
    package_manifest_sha256: str,
    evaluation_manifest_sha256: str,
    eligible_features: list[str],
) -> ImprovementAdviceReport:
    """Generate hash-bound proposals from reports whose artifact gates passed.

    ``verified_evaluation`` must be returned by the F1-A package verifier and
    ``eligible_features`` by the server-owned F1-C eligibility policy.
    """

    config = advisor_config or AdvisorConfig()
    manifest = verified_evaluation
    if manifest.status != "available" or manifest.predictions is None:
        raise ImprovementAdviceError("verified F1-A prediction evidence is unavailable")
    if not manifest.training_job_id or not manifest.training_run_id:
        raise ImprovementAdviceError(
            "F1-A evidence is not bound to a durable training run"
        )
    try:
        plan_hash = validate_approved_plan(approved_plan)
    except ValueError as exc:
        raise ImprovementAdviceError(f"approved plan validation failed: {exc}") from exc
    if (
        plan_hash != manifest.approved_plan_identity
        or approved_plan.dataset.fingerprint != manifest.dataset_fingerprint
        or approved_plan.dataset.schema_fingerprint != manifest.schema_fingerprint
        or manifest.model_name not in approved_plan.configurations
    ):
        raise ImprovementAdviceError("approved plan does not match F1-A evidence")
    if (
        verified_failure_report is not None
        and not verified_failure_report.verify_hash()
    ):
        raise ImprovementAdviceError("F1-B report hash verification failed")
    if (
        verified_comparison_report is not None
        and not verified_comparison_report.verify_hash()
    ):
        raise ImprovementAdviceError("F1-D report hash verification failed")
    identity = _evidence_identity(
        manifest,
        approved_plan,
        package_manifest_sha256,
        evaluation_manifest_sha256,
        verified_failure_report,
        verified_comparison_report,
    )
    eligible = set(eligible_features)
    plan_config = approved_plan.configurations[manifest.model_name]
    inference = set(plan_config.preprocessing.included_columns)
    target = plan_config.problem.target
    if not eligible <= inference or target in eligible:
        raise ImprovementAdviceError(
            "server eligible-feature set is inconsistent with the approved plan"
        )
    known_capabilities = sorted(set(supported_capabilities))
    if any(not value or len(value) > 128 for value in known_capabilities):
        raise ImprovementAdviceError("supported capability registry is invalid")
    if known_capabilities != registered_capabilities(
        manifest.task, manifest.training_mode
    ):
        raise ImprovementAdviceError(
            "supported capability registry is stale or mismatched"
        )

    drafts: list[tuple[tuple[int, float, int, str], ImprovementRecommendation]] = []
    limitations = [
        "Recommendations are deterministic hypotheses, not causal explanations or predictions of success.",
        "No plan is changed and no training job is submitted by this report.",
        "Repeated selection on validation evidence can overfit the evaluation process; prefer an untouched final test set.",
        "Experiment complexity, runtime, and monetary cost are not estimated by this advisor.",
    ]
    failure = verified_failure_report
    if failure is not None:
        if (
            failure.task != manifest.task
            or failure.evidence_identity.approved_plan_sha256
            != manifest.approved_plan_sha256
            or failure.evidence_identity.schema_fingerprint
            != manifest.schema_fingerprint
        ):
            raise ImprovementAdviceError("F1-B report task or plan provenance mismatch")
        global_metrics = failure.global_metrics
        rows = int(global_metrics.get("evaluation_rows", 0))
        error_rate = global_metrics.get("error_rate")

        if (
            failure.task != "regression"
            and isinstance(error_rate, (int, float))
            and error_rate >= config.high_error_rate
        ):
            alternatives = [
                name
                for name in known_capabilities
                if name in {"random_forest", "hist_gradient_boosting", "lightgbm"}
                and name != manifest.model_name
            ]
            if alternatives:
                evidence: list[dict[str, Any]] = [
                    {"metric": "error_rate", "value": error_rate, "rows": rows}
                ]
                change = {
                    "kind": "compare_supported_model_families",
                    "candidate_estimators": alternatives,
                    "capability_status": "registered_for_task_and_mode",
                }
                recommendation = _recommendation(
                    rule_id="F1E-CAPACITY-001",
                    category="model_capacity",
                    evidence=evidence,
                    hypothesis="A model family with nonlinear decision structure may represent patterns that the current estimator does not; held-out error alone does not prove underfitting.",
                    change=change,
                    required_plan_changes=[
                        "Add a separately approved candidate configuration using one listed estimator."
                    ],
                    monitored_cohorts=[],
                    validation_metrics=[
                        "accuracy",
                        "per-class precision/recall/F1",
                        "paired correctness transitions",
                    ],
                    tradeoffs=[
                        "Greater model flexibility can increase variance, resource use, and subgroup regressions."
                    ],
                    strength="strong_descriptive_evidence"
                    if rows >= config.min_class_support
                    else "insufficient_evidence",
                    ranking_reasons=[
                        "Verified global error exceeds the configured descriptive threshold.",
                        "Alternative estimator is registered for this task and training mode.",
                    ],
                    limitations=[
                        "This is an estimator-family investigation, not a finding that the current model is underfit."
                    ],
                    evidence_identity=identity,
                    config=config,
                )
                drafts.append(
                    (
                        (
                            2 if rows >= config.min_class_support else 0,
                            float(error_rate),
                            rows,
                            recommendation.rule_id,
                        ),
                        recommendation,
                    )
                )

        if failure.task != "regression":
            weak_classes = [
                item
                for item in failure.class_analysis
                if item.support >= config.min_class_support
                and item.recall is not None
                and item.recall <= config.low_class_recall
            ]
            if weak_classes:
                item = min(
                    weak_classes,
                    key=lambda value: (value.recall or 0.0, str(value.label)),
                )
                strength: EvidenceStrength = (
                    "strong_descriptive_evidence"
                    if item.support >= config.min_class_support
                    else "insufficient_evidence"
                )
                evidence = [
                    {
                        "class_label": item.label,
                        "support": item.support,
                        "recall": item.recall,
                        "precision": item.precision,
                        "errors": item.errors,
                    }
                ]
                supports_class_weight = (
                    "class_weight"
                    in _supported_estimator_parameters(
                        manifest.model_name, manifest.task
                    )
                )
                change = {
                    "kind": (
                        "investigate_supported_class_weight"
                        if supports_class_weight
                        else "manual_class_specific_performance_study"
                    ),
                    "class_label": item.label,
                    "candidate_parameters": (
                        ["class_weight"] if supports_class_weight else []
                    ),
                    "capability_status": (
                        "parameter_supported_by_fitted_estimator"
                        if supports_class_weight
                        else "investigative_only"
                    ),
                }
                recommendation = _recommendation(
                    rule_id="F1E-CLASS-001",
                    category="class_performance",
                    evidence=evidence,
                    hypothesis="The observed class recall may warrant a class-specific decision or weighting study; changing the trade-off could reduce precision or performance on other classes.",
                    change=change,
                    required_plan_changes=[
                        "Review and approve a separate classification plan before changing estimator parameters."
                    ],
                    monitored_cohorts=[f"actual class {item.label!r}"],
                    validation_metrics=[
                        "per-class precision",
                        "per-class recall",
                        "macro F1",
                        "overall accuracy",
                        "paired correctness transitions",
                    ],
                    tradeoffs=[
                        "Increasing recall for this class can increase false positives and reduce precision or other-class recall."
                    ],
                    strength=strength,
                    ranking_reasons=[
                        "Class support meets the configured minimum.",
                        "Recall is at or below the configured descriptive threshold.",
                    ],
                    limitations=[
                        "Class-weighted training is only suggested for estimators whose fitted constructor supports that parameter; the proposal is still investigative and requires a separately approved plan."
                    ],
                    evidence_identity=identity,
                    config=config,
                )
                drafts.append(
                    (
                        (
                            2 if strength == "strong_descriptive_evidence" else 0,
                            1.0 - float(item.recall or 0.0),
                            item.support,
                            recommendation.rule_id,
                        ),
                        recommendation,
                    )
                )

        confidence = failure.confidence_analysis
        ece = confidence.expected_calibration_error
        if (
            confidence.status == "available"
            and ece is not None
            and ece >= config.high_calibration_error
        ):
            evidence = [
                {
                    "metric": "expected_calibration_error",
                    "value": ece,
                    "rows": rows,
                    "probability_evidence": True,
                }
            ]
            recommendation = _recommendation(
                rule_id="F1E-CALIBRATION-001",
                category="calibration",
                evidence=evidence,
                hypothesis="The verified probability bins show calibration error on this validation sample; a separate calibration study could test whether post-processing improves probability quality.",
                change={
                    "kind": "manual_calibration_study",
                    "capability_status": "no_post_training_calibrator_implemented",
                },
                required_plan_changes=[
                    "No executable plan change is available; conduct a separately reviewed calibration study."
                ],
                monitored_cohorts=[],
                validation_metrics=[
                    "Brier score",
                    "expected calibration error",
                    "reliability bins",
                    "accuracy/recall guardrails",
                ],
                tradeoffs=[
                    "Calibration can change probability values and threshold-dependent decisions without improving ranking or accuracy."
                ],
                strength="exploratory_evidence",
                ranking_reasons=[
                    "F1-B used verified model-produced probabilities.",
                    "ECE meets the configured investigation threshold.",
                ],
                limitations=[
                    "Calibration estimates are sample-dependent and Glassbox has no implemented post-training calibrator."
                ],
                evidence_identity=identity,
                config=config,
            )
            drafts.append(
                ((1, float(ece), rows, recommendation.rule_id), recommendation)
            )

        findings = [
            finding
            for finding in failure.cohort_findings
            if finding.cohort_rows >= config.min_cohort_rows
            and finding.absolute_difference >= config.min_cohort_error_difference
            and finding.statistical_status != "insufficient_support"
            and all(
                dimension.kind in {"class_label", "target_range"}
                or dimension.feature in eligible
                for dimension in finding.dimensions
            )
        ]
        for finding in findings[: config.max_recommendations]:
            evidence = [_finding_evidence(finding)]
            cohort = _dimension_label(evidence[0]["dimensions"])
            strength = (
                "strong_descriptive_evidence"
                if finding.statistical_status == "statistically_supported"
                else "exploratory_evidence"
                if finding.statistical_status != "insufficient_support"
                else "insufficient_evidence"
            )
            category: RecommendationCategory = (
                "regression_error"
                if failure.task == "regression"
                else "cohort_specific"
            )
            recommendation = _recommendation(
                rule_id="F1E-REGRESSION-001"
                if failure.task == "regression"
                else "F1E-COHORT-001",
                category=category,
                evidence=evidence,
                hypothesis="The observed held-out loss concentration in this supported cohort may respond differently to another supported model family or training policy; the association does not establish a cause.",
                change={
                    "kind": "compare_supported_estimators_on_fixed_population",
                    "candidate_estimators": [
                        name
                        for name in known_capabilities
                        if name not in {manifest.model_name, "dummy"}
                    ],
                    "capability_status": "registered_for_task_and_mode",
                },
                required_plan_changes=[
                    "Create and approve a separate candidate plan; do not add the cohort dimension as an input unless it is an eligible inference feature."
                ],
                monitored_cohorts=[cohort],
                validation_metrics=[
                    "MAE",
                    "RMSE",
                    "R² where defined",
                    "cohort MAE and support",
                    "paired per-row absolute-error changes",
                ]
                if failure.task == "regression"
                else [
                    "overall accuracy",
                    f"cohort {finding.metric}",
                    "complement cohort metric",
                    "cohort support",
                    "paired correctness transitions",
                ],
                tradeoffs=[
                    "An overall gain can coexist with regressions in this cohort or its complement."
                ],
                strength=strength,
                ranking_reasons=[
                    f"Cohort support is {finding.cohort_rows} rows.",
                    f"Observed loss difference is {finding.absolute_difference:.6g}.",
                    f"Evidence status is {finding.statistical_status}.",
                ],
                limitations=[
                    "F1-B cohorts are selected using evaluation outcomes and are exploratory; use an untouched final test set for confirmation."
                ],
                evidence_identity=identity,
                config=config,
            )
            priority = (
                3
                if strength == "strong_descriptive_evidence"
                else 1
                if strength == "exploratory_evidence"
                else 0
            )
            drafts.append(
                (
                    (
                        priority,
                        finding.absolute_difference,
                        finding.cohort_rows,
                        recommendation.rule_id + finding.finding_id,
                    ),
                    recommendation,
                )
            )

    comparison = verified_comparison_report
    if comparison is not None and comparison.task == manifest.task:
        if comparison.task != "regression" and isinstance(
            comparison.classification, dict
        ):
            classification = comparison.classification
            accuracy_delta = classification.get(
                "accuracy_difference_candidate_minus_baseline"
            )
            class_metrics = classification.get("class_metrics", [])
            if (
                isinstance(accuracy_delta, (int, float))
                and accuracy_delta > 0
                and isinstance(class_metrics, list)
            ):
                for class_result in class_metrics:
                    if not isinstance(class_result, dict):
                        continue
                    label = class_result.get("label")
                    baseline = class_result.get("baseline")
                    candidate = class_result.get("candidate")
                    support = (
                        baseline.get("support") if isinstance(baseline, dict) else None
                    )
                    deltas = {
                        name: class_result.get(f"{name}_delta")
                        for name in ("precision", "recall", "f1")
                    }
                    regressions = {
                        name: value
                        for name, value in deltas.items()
                        if isinstance(value, (int, float))
                        and value <= -config.minimum_meaningful_improvement
                    }
                    if (
                        not isinstance(support, int)
                        or support < config.min_class_support
                        or not regressions
                    ):
                        continue
                    evidence = [
                        {
                            "class_label": label,
                            "support": support,
                            "baseline": baseline,
                            "candidate": candidate,
                            "metric_deltas": deltas,
                            "overall_accuracy_delta": accuracy_delta,
                            "paired_correctness_transitions": class_result.get(
                                "paired_correctness_transitions"
                            ),
                        }
                    ]
                    recommendation = _recommendation(
                        rule_id="F1E-COMPARISON-002",
                        category="comparison_follow_up",
                        evidence=evidence,
                        hypothesis="The candidate improved overall accuracy but reduced at least one supported class metric; review the class trade-off before considering replacement.",
                        change={
                            "kind": "review_class_specific_precision_recall_tradeoff",
                            "capability_status": "investigative_follow_up",
                        },
                        required_plan_changes=[
                            "Predeclare the affected class metric and guardrails in a separately approved follow-up plan."
                        ],
                        monitored_cohorts=[f"actual class {label!r}"],
                        validation_metrics=[
                            "overall accuracy",
                            "affected-class precision",
                            "affected-class recall",
                            "affected-class F1",
                            "paired correctness transitions",
                        ],
                        tradeoffs=[
                            "Recovering the affected-class metric may reduce the candidate's overall gain or shift errors to other classes."
                        ],
                        strength="exploratory_evidence",
                        ranking_reasons=[
                            "Verified paired overall accuracy improved.",
                            "A class metric regressed by at least the configured meaningful threshold.",
                            f"The class support is {support} aligned rows.",
                        ],
                        limitations=[
                            "Class metrics are observed on the same held-out population used for model comparison and selection."
                        ],
                        evidence_identity=identity,
                        config=config,
                    )
                    drafts.append(
                        (
                            (
                                3,
                                max(
                                    abs(float(value)) for value in regressions.values()
                                ),
                                support,
                                recommendation.rule_id + str(label),
                            ),
                            recommendation,
                        )
                    )

            confidence_analysis = classification.get("candidate_probability_analysis")
            confidence_threshold = (
                confidence_analysis.get("high_confidence_threshold")
                if isinstance(confidence_analysis, dict)
                else None
            )
            if (
                isinstance(accuracy_delta, (int, float))
                and accuracy_delta > 0
                and isinstance(confidence_threshold, (int, float))
                and 0 < confidence_threshold <= 1
            ):
                introduced: list[dict[str, Any]] = []
                for row in comparison.rows:
                    baseline_confidence = _probability_for_label(
                        row.baseline_probabilities, row.baseline_prediction
                    )
                    candidate_confidence = _probability_for_label(
                        row.candidate_probabilities, row.candidate_prediction
                    )
                    candidate_error = row.candidate_prediction != row.actual
                    baseline_high_confidence_error = (
                        row.baseline_prediction != row.actual
                        and baseline_confidence is not None
                        and baseline_confidence >= confidence_threshold
                    )
                    if (
                        candidate_error
                        and candidate_confidence is not None
                        and candidate_confidence >= confidence_threshold
                        and not baseline_high_confidence_error
                    ):
                        introduced.append(
                            {
                                "source_row_id": row.source_row_id,
                                "actual": row.actual,
                                "baseline_prediction": row.baseline_prediction,
                                "candidate_prediction": row.candidate_prediction,
                                "baseline_confidence": baseline_confidence,
                                "candidate_confidence": candidate_confidence,
                            }
                        )
                if introduced:
                    evidence = [
                        {
                            "confidence_threshold": confidence_threshold,
                            "overall_accuracy_delta": accuracy_delta,
                            "bounded_report_row_count": len(comparison.rows),
                            "candidate_high_confidence_errors_not_high_confidence_errors_in_baseline": introduced[
                                :20
                            ],
                            "evidence_scope": "bounded paired examples stored in the verified F1-D report",
                        }
                    ]
                    recommendation = _recommendation(
                        rule_id="F1E-COMPARISON-003",
                        category="comparison_follow_up",
                        evidence=evidence,
                        hypothesis="The candidate improves overall accuracy but introduces high-confidence mistakes among the bounded paired examples; inspect these exact rows before considering replacement.",
                        change={
                            "kind": "review_candidate_high_confidence_error_examples",
                            "capability_status": "investigative_follow_up",
                        },
                        required_plan_changes=[
                            "Review the named paired rows and predeclare confidence/error guardrails in a separate approved plan."
                        ],
                        monitored_cohorts=["paired rows in the verified report sample"],
                        validation_metrics=[
                            "overall accuracy",
                            "high-confidence error examples at the recorded threshold",
                            "paired correctness transitions",
                        ],
                        tradeoffs=[
                            "Reducing high-confidence mistakes may change the candidate's overall accuracy or probability behavior."
                        ],
                        strength="exploratory_evidence",
                        ranking_reasons=[
                            "The exact examples come from a hash-verified paired report.",
                            "The candidate improved overall accuracy.",
                            f"{len(introduced)} bounded report rows meet the high-confidence follow-up rule.",
                        ],
                        limitations=[
                            "The report stores bounded row examples; this is not a population count of all newly introduced high-confidence errors."
                        ],
                        evidence_identity=identity,
                        config=config,
                    )
                    drafts.append(
                        (
                            (
                                4,
                                float(len(introduced)),
                                len(comparison.rows),
                                recommendation.rule_id,
                            ),
                            recommendation,
                        )
                    )

            accuracy_interval = classification.get("accuracy_difference_interval_95")
            if (
                isinstance(accuracy_interval, list)
                and len(accuracy_interval) == 2
                and all(isinstance(value, (int, float)) for value in accuracy_interval)
                and accuracy_interval[0] <= 0 <= accuracy_interval[1]
            ):
                evidence = [
                    {
                        "metric": "accuracy difference candidate minus baseline",
                        "interval_95": accuracy_interval,
                        "aligned_rows": comparison.compatibility.aligned_rows,
                    }
                ]
                recommendation = _recommendation(
                    rule_id="F1E-COMPARISON-004",
                    category="comparison_follow_up",
                    evidence=evidence,
                    hypothesis="The paired accuracy interval includes zero, so this comparison does not resolve the direction of the observed difference; evaluate the predeclared comparison on an untouched test population.",
                    change={
                        "kind": "replicate_comparison_on_untouched_test_set",
                        "capability_status": "investigative_follow_up",
                    },
                    required_plan_changes=[
                        "Define an untouched test population and analysis before running a new approved candidate."
                    ],
                    monitored_cohorts=[],
                    validation_metrics=[
                        "paired accuracy difference",
                        "paired correctness transitions",
                        "confidence interval",
                    ],
                    tradeoffs=[
                        "A new held-out test requires additional data and may not reproduce this validation-sample difference."
                    ],
                    strength="exploratory_evidence",
                    ranking_reasons=[
                        "The verified paired interval includes zero.",
                        "An untouched test set is needed to reduce repeated-selection bias.",
                    ],
                    limitations=[
                        "This indicates inconclusive evidence, not equivalence of the models."
                    ],
                    evidence_identity=identity,
                    config=config,
                )
                drafts.append(
                    (
                        (
                            1,
                            float(accuracy_interval[1] - accuracy_interval[0]),
                            comparison.compatibility.aligned_rows,
                            recommendation.rule_id,
                        ),
                        recommendation,
                    )
                )

        segments = comparison.segments.get("items", [])
        overall = (
            segments[0].get("overall_comparison")
            if segments and isinstance(segments[0], dict)
            else None
        )
        overall_delta = (
            overall.get("delta_candidate_minus_baseline")
            if isinstance(overall, dict)
            else None
        )
        if isinstance(overall_delta, (int, float)):
            for segment in segments:
                if not isinstance(segment, dict):
                    continue
                support = segment.get("support")
                delta = segment.get("delta_candidate_minus_baseline")
                metric = segment.get("metric")
                dimensions = segment.get("dimensions", [])
                if (
                    not isinstance(support, int)
                    or support < config.min_cohort_rows
                    or not isinstance(delta, (int, float))
                    or not isinstance(dimensions, list)
                    or not all(
                        not isinstance(dimension, dict)
                        or dimension.get("kind") in {"class_label", "target_range"}
                        or dimension.get("feature") in eligible
                        for dimension in dimensions
                    )
                ):
                    continue
                worsened = delta > 0 if metric in {"error_rate", "mae"} else delta < 0
                if overall_delta < 0 and worsened:
                    evidence = [
                        {
                            "segment_id": segment.get("segment_id"),
                            "metric": metric,
                            "support": support,
                            "baseline": segment.get("baseline"),
                            "candidate": segment.get("candidate"),
                            "delta_candidate_minus_baseline": delta,
                            "overall_delta_candidate_minus_baseline": overall_delta,
                            "paired_row_counts": segment.get("paired_row_counts"),
                            "paired_uncertainty": segment.get("paired_uncertainty"),
                            "selection_disclosure": segment.get("selection_disclosure"),
                        }
                    ]
                    cohort = _dimension_label(dimensions)
                    recommendation = _recommendation(
                        rule_id="F1E-COMPARISON-001",
                        category="comparison_follow_up",
                        evidence=evidence,
                        hypothesis="The candidate improved the overall comparison metric but regressed in this supported segment; investigate the trade-off before considering replacement.",
                        change={
                            "kind": "follow_up_candidate_cohort_regression",
                            "baseline_training_job_id": comparison.baseline.training_job_id,
                            "candidate_training_job_id": comparison.candidate.training_job_id,
                            "capability_status": "investigative_follow_up",
                        },
                        required_plan_changes=[
                            "Do not replace the baseline based on the aggregate delta alone; run a predeclared follow-up under a separately approved plan."
                        ],
                        monitored_cohorts=[cohort],
                        validation_metrics=[
                            str(metric),
                            "overall metric",
                            "segment support",
                            "paired improvements and regressions",
                            "paired uncertainty",
                        ],
                        tradeoffs=[
                            "Optimizing this segment can reduce the overall gain or worsen other cohorts."
                        ],
                        strength="exploratory_evidence",
                        ranking_reasons=[
                            "The paired comparison is compatible and hash-verified.",
                            "Overall metric improved while this segment metric regressed.",
                            f"Segment support is {support} rows.",
                        ],
                        limitations=[
                            "The segment was selected using evaluation outcomes; its comparison is exploratory and not independent confirmation."
                        ],
                        evidence_identity=identity,
                        config=config,
                    )
                    drafts.append(
                        (
                            (
                                3,
                                abs(float(delta)),
                                support,
                                recommendation.rule_id
                                + str(segment.get("segment_id", "")),
                            ),
                            recommendation,
                        )
                    )

    drafts.sort(key=lambda item: (-item[0][0], -item[0][1], -item[0][2], item[0][3]))
    recommendations = [item[1] for item in drafts[: config.max_recommendations]]
    recommendations = [
        item.model_copy(update={"rank": index + 1})
        for index, item in enumerate(recommendations)
    ]
    reason_codes: list[str] = []
    status: Literal["available", "INSUFFICIENT_EVIDENCE"] = "available"
    if not recommendations:
        status = "INSUFFICIENT_EVIDENCE"
        reason_codes.append("NO_RULE_THRESHOLD_MET")
    if failure is None:
        reason_codes.append("F1B_REPORT_NOT_PROVIDED")
    if comparison is None:
        reason_codes.append("F1D_REPORT_NOT_PROVIDED")
    if not known_capabilities:
        reason_codes.append("NO_REGISTERED_CANDIDATE_CAPABILITIES")
    config_hash = hashlib.sha256(
        canonical_json_bytes(config.model_dump(mode="json"))
    ).hexdigest()
    payload: dict[str, Any] = {
        "schema_version": 1,
        "version": IMPROVEMENT_ADVICE_VERSION,
        "rule_registry_version": RULE_REGISTRY_VERSION,
        "status": status,
        "reason_codes": reason_codes,
        "evidence_identity": identity.model_dump(mode="json"),
        "analysis_config": config.model_dump(mode="json"),
        "analysis_config_sha256": config_hash,
        "approved_plan_identity": plan_hash,
        "supported_capabilities": known_capabilities,
        "recommendations": [item.model_dump(mode="json") for item in recommendations],
        "limitations": limitations,
    }
    digest = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
    return ImprovementAdviceReport(**payload, report_sha256=digest)

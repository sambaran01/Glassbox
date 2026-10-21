"""Deterministic failure analysis over verified held-out prediction evidence.

The engine re-runs the F1-A verifier before reading predictions and requires the
registered dataset so feature cohorts can be joined by verified physical row
ordinal. Reports are returned separately from the immutable model package.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import struct
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.provenance.evaluation import (
    EvaluationEvidenceError,
    canonical_json_bytes,
    verify_evaluation_evidence,
)

FAILURE_ANALYSIS_VERSION = "glassbox.failure-analysis/1"
_HASH_PATTERN = r"^[0-9a-f]{64}$"
_MAX_EVIDENCE_ROWS = 20_000
_WILSON_Z = 1.959963984540054


class FailureAnalysisError(ValueError):
    """Raised when evidence, source data, or the configured bounds are invalid."""


class UnsupportedFailureAnalysisError(FailureAnalysisError):
    """Raised when a verified package explicitly has unsupported evidence."""


class FailureAnalysisConfig(BaseModel):
    """Strict deterministic search, privacy, and resource limits."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    max_features: int = Field(default=30, ge=1, le=30)
    max_numeric_bins: int = Field(default=5, ge=2, le=10)
    max_categorical_values: int = Field(default=8, ge=1, le=20)
    max_pairwise_intersections: int = Field(default=100, ge=0, le=200)
    max_class_cohort_labels: int = Field(default=10, ge=0, le=20)
    max_class_cohort_evaluations: int = Field(default=1_000, ge=0, le=5_000)
    min_cohort_rows: int = Field(default=30, ge=2, le=_MAX_EVIDENCE_ROWS)
    max_findings: int = Field(default=20, ge=1, le=100)
    max_examples: int = Field(default=30, ge=1, le=100)
    confidence_threshold: float = Field(default=0.9, gt=0.0, le=1.0)
    calibration_bins: int = Field(default=10, ge=2, le=20)
    significance_alpha: float = Field(default=0.05, gt=0.0, le=0.2)
    batch_rows: int = Field(default=8192, ge=256, le=32_768)
    memory_bytes: int = Field(default=512 * 1024**2, ge=16 * 1024**2)
    max_runtime_seconds: int = Field(default=300, ge=1, le=86_400)
    excluded_features: list[str] = Field(default_factory=list)

    @field_validator("excluded_features")
    @classmethod
    def canonical_exclusions(cls, values: list[str]) -> list[str]:
        if any(not value or not value.strip() for value in values):
            raise ValueError("excluded feature names must be non-empty")
        return sorted(set(values))


class EvidenceIdentity(BaseModel):
    """Complete package and F1-A evidence identity consumed by this report."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    package_manifest_sha256: str = Field(pattern=_HASH_PATTERN)
    evaluation_manifest_sha256: str = Field(pattern=_HASH_PATTERN)
    prediction_sha256: str = Field(pattern=_HASH_PATTERN)
    dataset_fingerprint: str = Field(pattern=_HASH_PATTERN)
    schema_fingerprint: str = Field(pattern=_HASH_PATTERN)
    approved_plan_identity: str = Field(pattern=_HASH_PATTERN)
    approved_plan_sha256: str = Field(pattern=_HASH_PATTERN)
    model_sha256: str = Field(pattern=_HASH_PATTERN)
    generated_source_sha256: str = Field(pattern=_HASH_PATTERN)
    split_identity: str = Field(pattern=_HASH_PATTERN)
    split_assignments_sha256: str = Field(pattern=_HASH_PATTERN)
    experiment_id: str
    model_name: str
    estimator_class: str
    task: Literal["binary_classification", "multiclass_classification", "regression"]
    training_mode: Literal["IN_MEMORY", "SAMPLED"]
    evaluation_partition: Literal["validation"]


class ClassMetric(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    label: Any
    support: int = Field(ge=0)
    predicted_count: int = Field(ge=0)
    true_positive: int = Field(ge=0)
    errors: int = Field(ge=0)
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    evidence_kind: Literal["verified_descriptive"] = "verified_descriptive"


class ConfidenceBin(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    lower: float
    upper: float
    rows: int = Field(ge=0)
    mean_confidence: float | None = None
    accuracy: float | None = None


class ConfidenceAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    status: Literal["available", "unsupported", "not_applicable"]
    reason: str | None = None
    predicted_confidence_correct: dict[str, float | int] | None = None
    predicted_confidence_incorrect: dict[str, float | int] | None = None
    true_class_probability_mean: float | None = None
    high_confidence_threshold: float | None = None
    high_confidence_error_count: int | None = Field(default=None, ge=0)
    high_confidence_error_rate: float | None = None
    brier_score: float | None = None
    brier_positive_class: Any | None = None
    expected_calibration_error: float | None = None
    calibration_bins: list[ConfidenceBin] = Field(default_factory=list)
    binning: str | None = None


class CohortDimension(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    feature: str
    kind: Literal[
        "numeric_range",
        "category",
        "other_categories",
        "missing",
        "target_range",
        "class_label",
        "unseen_category",
    ]
    value: Any | None = None
    lower: float | None = None
    upper: float | None = None
    upper_inclusive: bool = False


class CohortFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    finding_id: str = Field(pattern=_HASH_PATTERN)
    dimensions: list[CohortDimension]
    metric: Literal["error_rate", "class_recall", "mean_absolute_error"]
    cohort_rows: int = Field(ge=1)
    evaluation_fraction: float = Field(ge=0.0, le=1.0)
    error_count: int | None = Field(default=None, ge=0)
    absolute_loss_sum: float | None = Field(default=None, ge=0.0)
    performance: float = Field(ge=0.0)
    complement_rows: int = Field(ge=1)
    complement_performance: float = Field(ge=0.0)
    overall_baseline: float = Field(ge=0.0)
    absolute_difference: float
    relative_difference: float | None
    performance_interval_95: list[float]
    complement_interval_95: list[float]
    difference_interval_95: list[float]
    minimum_support_met: bool
    p_value: float | None = None
    adjusted_p_value: float | None = None
    statistical_status: Literal[
        "statistically_supported",
        "exploratory",
        "exploratory_low_expected_count",
        "insufficient_support",
    ]
    evidence_kind: Literal["exploratory_association", "outcome_stratification"]
    description: str
    representative_evaluation_row_ids: list[str] = Field(default_factory=list)


class RepresentativeFailure(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    evaluation_row_id: str = Field(pattern=_HASH_PATTERN)
    source_row_id: int = Field(ge=0)
    evaluation_position: int = Field(ge=0)
    actual: Any
    predicted: Any
    reason: Literal[
        "high_confidence_misclassification",
        "common_class_confusion",
        "largest_absolute_error",
        "high_error_cohort",
    ]
    confidence: float | None = None
    absolute_error: float | None = None
    cohort_finding_id: str | None = Field(default=None, pattern=_HASH_PATTERN)


class AnalysisProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    engine_version: Literal["glassbox.failure-analysis/1"]
    verified_evidence: Literal[True]
    source_dataset_verified: Literal[True]
    eligible_feature_count: int = Field(ge=0)
    analyzed_feature_count: int = Field(ge=0)
    evaluated_cohort_count: int = Field(ge=0)
    pairwise_intersection_count: int = Field(ge=0)
    statistical_test_count: int = Field(ge=0)
    statistical_correction: Literal["Holm-Bonferroni across evaluated cohorts"]
    source_row_join: Literal["physical Parquet row ordinal"]
    raw_feature_values_in_examples: Literal[False]


class FailureAnalysisReport(BaseModel):
    """Strict, versioned result with deterministic content hash."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1]
    evidence_identity: EvidenceIdentity
    analysis_config: FailureAnalysisConfig
    task: Literal["binary_classification", "multiclass_classification", "regression"]
    global_metrics: dict[str, Any]
    class_analysis: list[ClassMetric]
    regression_analysis: dict[str, Any] | None
    confidence_analysis: ConfidenceAnalysis
    cohort_findings: list[CohortFinding]
    representative_failures: list[RepresentativeFailure]
    limitations: list[str]
    provenance: AnalysisProvenance
    report_hash: str = Field(pattern=_HASH_PATTERN)

    @model_validator(mode="after")
    def validate_metric_contract(self) -> FailureAnalysisReport:
        if self.evidence_identity.task != self.task:
            raise ValueError("report task differs from verified evidence identity")
        if self.task == "regression":
            expected = {
                "evidence_kind",
                "evaluation_rows",
                "mae",
                "rmse",
                "residual_bias_predicted_minus_actual",
                "underprediction_count",
                "overprediction_count",
                "exact_prediction_count",
                "absolute_error_quantiles",
                "constant_target",
            }
            if set(self.global_metrics) != expected:
                raise ValueError("regression metrics do not match report schema v1")
            if self.regression_analysis != self.global_metrics:
                raise ValueError("regression summaries must reconcile exactly")
            if (
                self.class_analysis
                or self.confidence_analysis.status != "not_applicable"
            ):
                raise ValueError("classification metrics are invalid for regression")
            if self.global_metrics["evidence_kind"] != "verified_descriptive":
                raise ValueError("regression metrics are not marked descriptive")
            if self.global_metrics["evaluation_rows"] < 1:
                raise ValueError("regression report requires held-out rows")
            return self

        common = {
            "evidence_kind",
            "evaluation_rows",
            "correct_predictions",
            "errors",
            "accuracy",
            "error_rate",
            "confusion_matrix",
        }
        task_keys = (
            {"binary_positive_class", "false_positives", "false_negatives"}
            if self.task == "binary_classification"
            else {"most_frequent_confusions"}
        )
        if set(self.global_metrics) != common | task_keys:
            raise ValueError("classification metrics do not match report schema v1")
        if self.regression_analysis is not None:
            raise ValueError("classification report cannot contain regression metrics")
        if self.confidence_analysis.status == "not_applicable":
            raise ValueError(
                "classification confidence status cannot be not_applicable"
            )
        if self.global_metrics["evidence_kind"] != "verified_descriptive":
            raise ValueError("classification metrics are not marked descriptive")
        rows = self.global_metrics["evaluation_rows"]
        confusion = self.global_metrics["confusion_matrix"]
        if not isinstance(rows, int) or rows < 1:
            raise ValueError("classification report requires held-out rows")
        if not isinstance(confusion, dict) or set(confusion) != {
            "label_order",
            "actual_rows_predicted_columns",
        }:
            raise ValueError("confusion matrix does not match report schema v1")
        labels = confusion["label_order"]
        matrix = confusion["actual_rows_predicted_columns"]
        if not isinstance(labels, list) or len(labels) != len(self.class_analysis):
            raise ValueError("class metrics do not match confusion label order")
        if len({_value_key(label) for label in labels}) != len(labels):
            raise ValueError("confusion label order contains duplicates")
        if self.task == "binary_classification" and len(labels) != 2:
            raise ValueError("binary report must contain exactly two class labels")
        if not isinstance(matrix, list) or len(matrix) != len(labels):
            raise ValueError("confusion matrix row count differs from label count")
        if any(
            not isinstance(row, list)
            or len(row) != len(labels)
            or any(not isinstance(value, int) or value < 0 for value in row)
            for row in matrix
        ):
            raise ValueError("confusion matrix contains invalid counts")
        if any(
            _value_key(metric.label) != _value_key(label)
            for metric, label in zip(self.class_analysis, labels, strict=True)
        ):
            raise ValueError("class metrics differ from verified label ordering")
        for index, metric in enumerate(self.class_analysis):
            support = sum(matrix[index])
            predicted_count = sum(row[index] for row in matrix)
            true_positive = matrix[index][index]
            if (
                metric.support != support
                or metric.predicted_count != predicted_count
                or metric.true_positive != true_positive
                or metric.errors != support - true_positive
            ):
                raise ValueError("per-class counts do not reconcile with confusion")
            expected_precision = (
                true_positive / predicted_count if predicted_count else None
            )
            expected_recall = true_positive / support if support else None
            if (
                metric.precision != expected_precision
                or metric.recall != expected_recall
            ):
                raise ValueError("per-class rates do not reconcile with confusion")
            expected_f1 = (
                2
                * expected_precision
                * expected_recall
                / (expected_precision + expected_recall)
                if expected_precision is not None
                and expected_recall is not None
                and expected_precision + expected_recall > 0
                else (
                    0.0
                    if expected_precision is not None and expected_recall is not None
                    else None
                )
            )
            if metric.f1 != expected_f1:
                raise ValueError("per-class F1 does not reconcile with confusion")
        total = sum(sum(row) for row in matrix)
        errors = total - sum(matrix[index][index] for index in range(len(labels)))
        if (
            total != rows
            or self.global_metrics["errors"] != errors
            or self.global_metrics["correct_predictions"] != rows - errors
            or self.global_metrics["error_rate"] != errors / rows
            or self.global_metrics["accuracy"] != (rows - errors) / rows
        ):
            raise ValueError("classification metrics do not reconcile with confusion")
        if self.task == "binary_classification":
            positive = self.global_metrics["binary_positive_class"]
            positive_key = _value_key(positive)
            if positive_key not in {_value_key(label) for label in labels}:
                raise ValueError("binary positive class is absent from label order")
            index = next(
                index
                for index, label in enumerate(labels)
                if _value_key(label) == positive_key
            )
            false_positives = sum(row[index] for row in matrix) - matrix[index][index]
            false_negatives = sum(matrix[index]) - matrix[index][index]
            if (
                self.global_metrics["false_positives"] != false_positives
                or self.global_metrics["false_negatives"] != false_negatives
            ):
                raise ValueError(
                    "binary false-positive/negative counts do not reconcile"
                )
        return self

    def verify_hash(self) -> bool:
        payload = self.model_dump(mode="json", exclude={"report_hash"})
        actual = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
        return actual == self.report_hash

    def canonical_bytes(self) -> bytes:
        if not self.verify_hash():
            raise FailureAnalysisError("failure analysis report hash mismatch")
        return canonical_json_bytes(self.model_dump(mode="json"))


@dataclass(frozen=True)
class _DimensionGroup:
    dimension: CohortDimension
    mask: np.ndarray[Any, np.dtype[np.bool_]]


def analyze_model_failures(
    package_root: str | Path,
    dataset_path: str | Path,
    analysis_config: FailureAnalysisConfig | None = None,
    *,
    expected_package_manifest_sha256: str | None = None,
) -> FailureAnalysisReport:
    """Analyze only predictions admitted by the existing F1-A verifier.

    ``dataset_path`` must be the registered, immutable Parquet dataset. Its
    logical content and schema identities are recomputed, then prediction
    source ordinals are joined by a bounded projected scan. No model replay or
    training-row fallback occurs.
    """
    config = analysis_config or FailureAnalysisConfig()
    started = time.monotonic()
    deadline = started + config.max_runtime_seconds
    package = Path(package_root)
    dataset = Path(dataset_path)
    try:
        verified = verify_evaluation_evidence(
            package,
            expected_package_manifest_sha256=expected_package_manifest_sha256,
        )
    except (EvaluationEvidenceError, OSError) as exc:
        raise FailureAnalysisError(f"F1-A evidence verification failed: {exc}") from exc
    if verified.status != "available" or verified.manifest is None:
        raise UnsupportedFailureAnalysisError(
            verified.reason or "F1-A evidence is unsupported"
        )
    manifest = verified.manifest
    if manifest.training_mode not in {"IN_MEMORY", "SAMPLED"}:
        raise UnsupportedFailureAnalysisError(
            f"training mode {manifest.training_mode} has no supported F1-A evidence"
        )
    if manifest.predictions is None:
        raise UnsupportedFailureAnalysisError("prediction artifact is unavailable")
    root = package.resolve(strict=True)
    data = dataset.resolve(strict=True)
    if dataset.is_symlink() or not data.is_file():
        raise FailureAnalysisError("registered dataset path must be a regular file")
    _check_deadline(deadline)

    try:
        actual_dataset_hash = dataset_hash(data)
        dataset_schema = parquet_schema(data)
        actual_schema_hash = schema_hash(dataset_schema)
    except (OSError, pa.ArrowException, ValueError) as exc:
        raise FailureAnalysisError(
            f"registered dataset cannot be verified: {exc}"
        ) from exc
    _check_deadline(deadline)
    if actual_dataset_hash != manifest.dataset_fingerprint:
        raise FailureAnalysisError("registered dataset fingerprint mismatch")
    if actual_schema_hash != manifest.schema_fingerprint:
        raise FailureAnalysisError("registered dataset schema mismatch")

    plan = _load_json(root / "metadata" / "plan.json")
    configurations = plan.get("resolved_configurations")
    configuration = (
        configurations.get(manifest.model_name)
        if isinstance(configurations, dict)
        else None
    )
    if not isinstance(configuration, dict):
        raise FailureAnalysisError("approved plan configuration is unavailable")
    preprocessing = configuration.get("preprocessing")
    problem = configuration.get("problem")
    if not isinstance(preprocessing, dict) or not isinstance(problem, dict):
        raise FailureAnalysisError("approved plan feature contract is unavailable")
    target_name = problem.get("target")
    included = preprocessing.get("included_columns")
    excluded = preprocessing.get("excluded_columns")
    if not isinstance(target_name, str) or not isinstance(included, list):
        raise FailureAnalysisError("approved plan does not name inference features")
    excluded_names = {
        item.get("name")
        for item in (excluded if isinstance(excluded, list) else [])
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    }
    blocked_names = excluded_names | set(config.excluded_features) | {target_name}
    source_schema_names = [item["name"] for item in dataset_schema]
    if target_name not in source_schema_names:
        raise FailureAnalysisError("approved target is missing from source dataset")
    for name in included:
        if not isinstance(name, str) or name not in source_schema_names:
            raise FailureAnalysisError(
                "approved inference feature is missing from dataset"
            )
    eligible_names = [
        name
        for name in included
        if name not in blocked_names and name in source_schema_names
    ]
    supported_names = [
        name
        for name in eligible_names
        if _feature_kind(_arrow_type(data, name)) is not None
    ]
    selected_features = supported_names[: config.max_features]
    _check_memory_estimate(
        rows=manifest.predictions.rows,
        feature_count=len(selected_features),
        probability_count=len(manifest.probability_columns),
        config=config,
        dataset=data,
        selected_features=selected_features,
        target_name=target_name,
    )

    prediction_table = pq.read_table(
        root / manifest.predictions.path,
        columns=[
            "evaluation_position",
            "evaluation_row_id",
            "source_row_id",
            "actual",
            "predicted",
            *manifest.probability_columns,
        ],
    )
    predictions = {
        name: prediction_table[name].to_pylist()
        for name in prediction_table.column_names
    }
    if prediction_table.num_rows != manifest.predictions.rows:
        raise FailureAnalysisError(
            "verified prediction row count changed during analysis"
        )
    feature_values = _load_heldout_features(
        data,
        selected_features,
        target_name,
        [int(item) for item in predictions["source_row_id"]],
        predictions["actual"],
        manifest.class_labels if manifest.task != "regression" else None,
        config,
        deadline,
    )
    unseen_categories = _unseen_category_keys(
        data,
        selected_features,
        feature_values,
        root / "metadata" / "split-assignments.bin",
        config,
        deadline,
    )

    if manifest.task == "regression":
        actual = _finite_numeric(predictions["actual"], "actual")
        predicted = _finite_numeric(predictions["predicted"], "predicted")
        global_metrics, regression, class_metrics = _regression_metrics(
            actual, predicted
        )
        confidence = ConfidenceAnalysis(
            status="not_applicable",
            reason="Probability analysis does not apply to regression.",
        )
        loss_values = np.abs(predicted - actual)
        correct_mask = None
        predicted_confidence = None
        true_index = predicted_index = None
    else:
        labels = manifest.class_labels
        label_to_index = {_value_key(value): i for i, value in enumerate(labels)}
        true_index = _label_indices(predictions["actual"], label_to_index, "actual")
        predicted_index = _label_indices(
            predictions["predicted"], label_to_index, "predicted"
        )
        class_metrics, global_metrics, positive_class = _classification_metrics(
            labels, true_index, predicted_index, problem.get("positive_class")
        )
        correct_mask = true_index == predicted_index
        loss_values = (~correct_mask).astype(np.float64)
        regression = None
        probability_matrix: np.ndarray[Any, Any] | None = None
        if manifest.probability_columns:
            probability_matrix = np.column_stack(
                [
                    _finite_numeric(predictions[name], name)
                    for name in manifest.probability_columns
                ]
            )
            if probability_matrix.shape != (len(true_index), len(labels)):
                raise FailureAnalysisError(
                    "probability shape differs from verified labels"
                )
            if np.any(probability_matrix < 0.0) or np.any(probability_matrix > 1.0):
                raise FailureAnalysisError("verified probabilities are outside [0, 1]")
            if not np.allclose(
                probability_matrix.sum(axis=1), 1.0, rtol=0.0, atol=1e-6
            ):
                raise FailureAnalysisError("verified probabilities are not normalized")
            predicted_confidence = probability_matrix[
                np.arange(len(true_index)), predicted_index
            ]
            confidence = _classification_confidence(
                probability_matrix,
                true_index,
                predicted_index,
                correct_mask,
                labels,
                positive_class,
                config,
            )
        else:
            predicted_confidence = None
            confidence = ConfidenceAnalysis(
                status="unsupported",
                reason=(
                    "F1-A evidence has no model-produced probabilities; confidence, "
                    "calibration, Brier score, and high-confidence error analyses "
                    "are unsupported. Decision scores are not treated as probabilities."
                ),
            )

    groups_by_feature: list[tuple[str, list[_DimensionGroup]]] = []
    for feature in selected_features:
        _check_deadline(deadline)
        groups = _feature_groups(
            feature,
            feature_values[feature],
            _arrow_type(data, feature),
            config,
            unseen_keys=unseen_categories.get(feature, set()),
        )
        if groups:
            groups_by_feature.append((feature, groups))

    candidate_rows: list[dict[str, Any]] = []
    class_cohort_evaluations = 0
    selected_class_indices: list[int] = []
    if manifest.task != "regression" and true_index is not None:
        supports = np.bincount(true_index, minlength=len(manifest.class_labels))
        selected_class_indices = sorted(
            range(len(manifest.class_labels)),
            key=lambda index: (-int(supports[index]), index),
        )[: config.max_class_cohort_labels]
    for _, groups in groups_by_feature:
        for group in groups:
            _check_deadline(deadline)
            _append_candidate(
                candidate_rows,
                (group,),
                group.mask,
                loss_values,
                manifest.task,
                config,
                evidence_kind="exploratory_association",
            )
            if true_index is not None and predicted_index is not None:
                for class_index in selected_class_indices:
                    if class_cohort_evaluations >= config.max_class_cohort_evaluations:
                        break
                    _append_class_recall_candidate(
                        candidate_rows,
                        group,
                        true_index,
                        predicted_index,
                        manifest.class_labels,
                        class_index,
                        config,
                    )
                    class_cohort_evaluations += 1

    pair_count = 0
    stop_pairs = False
    for left_index, (_, left_groups) in enumerate(groups_by_feature):
        for _, right_groups in groups_by_feature[left_index + 1 :]:
            for left in left_groups:
                for right in right_groups:
                    if pair_count >= config.max_pairwise_intersections:
                        stop_pairs = True
                        break
                    pair_count += 1
                    _check_deadline(deadline)
                    _append_candidate(
                        candidate_rows,
                        (left, right),
                        left.mask & right.mask,
                        loss_values,
                        manifest.task,
                        config,
                        evidence_kind="exploratory_association",
                    )
                if stop_pairs:
                    break
            if stop_pairs:
                break
        if stop_pairs:
            break

    if manifest.task == "regression" and config.max_numeric_bins >= 2:
        target_groups = _numeric_groups(
            "target_value",
            actual,
            config.max_numeric_bins,
            kind="target_range",
        )
        for group in target_groups:
            _check_deadline(deadline)
            _append_candidate(
                candidate_rows,
                (group,),
                group.mask,
                loss_values,
                manifest.task,
                config,
                evidence_kind="outcome_stratification",
            )

    test_count = _adjust_multiple_comparisons(candidate_rows, config.significance_alpha)
    worse = [candidate for candidate in candidate_rows if candidate["difference"] > 0.0]
    worse.sort(
        key=lambda candidate: (
            -candidate["difference"],
            -candidate["rows"],
            candidate["finding_id"],
        )
    )
    chosen = worse[: config.max_findings]
    row_ids = [str(value) for value in predictions["evaluation_row_id"]]
    positions = [int(value) for value in predictions["evaluation_position"]]
    source_ids = [int(value) for value in predictions["source_row_id"]]
    cohort_findings: list[CohortFinding] = []
    cohort_membership: dict[str, np.ndarray[Any, np.dtype[np.bool_]]] = {}
    for candidate in chosen:
        members = candidate["mask"]
        refs = _cohort_example_indices(
            members,
            loss_values,
            predicted_confidence,
            config.max_examples,
        )
        candidate["representative_evaluation_row_ids"] = [
            row_ids[index] for index in refs
        ]
        cohort_membership[candidate["finding_id"]] = members
        cohort_findings.append(_candidate_to_model(candidate))

    representatives = _representative_failures(
        manifest.task,
        predictions,
        row_ids,
        source_ids,
        positions,
        loss_values,
        true_index,
        predicted_index,
        predicted_confidence,
        cohort_findings,
        cohort_membership,
        config,
    )

    evaluation_manifest_bytes = (
        root / "metadata" / "evaluation-evidence.json"
    ).read_bytes()
    prediction_sha = manifest.predictions.sha256
    identity = EvidenceIdentity(
        package_manifest_sha256=_sha256(root / "manifest.json"),
        evaluation_manifest_sha256=hashlib.sha256(
            evaluation_manifest_bytes
        ).hexdigest(),
        prediction_sha256=prediction_sha,
        dataset_fingerprint=manifest.dataset_fingerprint,
        schema_fingerprint=manifest.schema_fingerprint,
        approved_plan_identity=cast(str, manifest.approved_plan_identity),
        approved_plan_sha256=cast(str, manifest.approved_plan_sha256),
        model_sha256=cast(str, manifest.model_sha256),
        generated_source_sha256=cast(str, manifest.generated_source_sha256),
        split_identity=cast(str, manifest.split_identity),
        split_assignments_sha256=cast(str, manifest.split_assignments_sha256),
        experiment_id=manifest.experiment_id,
        model_name=manifest.model_name,
        estimator_class=cast(str, manifest.estimator_class),
        task=manifest.task,
        training_mode=manifest.training_mode,
        evaluation_partition=manifest.evaluation_partition,
    )
    limitations = [
        "Cohort findings are associations in the approved held-out validation "
        "evidence, not causal explanations.",
        "Exploratory cohort search is deterministic and bounded; unsearched "
        "features or intersections may contain other patterns.",
        "Validation rows may have participated in approved early stopping or "
        "threshold selection; this is not a final test-lockbox assessment.",
        "Feature visibility follows the approved plan and caller-supplied "
        "excluded_features; examples contain row references and labels, not "
        "raw feature values.",
        "Proportion tests use a pooled normal two-proportion test only when "
        "expected counts are at least five; low-count comparisons stay exploratory.",
        "Regression cohort intervals use a Welch standard error with a normal "
        "approximation. Cohort searches receive Holm-Bonferroni correction.",
    ]
    if len(eligible_names) > len(supported_names):
        limitations.append(
            f"{len(eligible_names) - len(supported_names)} approved feature(s) "
            "use unsupported source types and were not cohorted."
        )
    if len(supported_names) > len(selected_features):
        limitations.append(
            "Feature search was capped at "
            f"{len(selected_features)} of {len(supported_names)} eligible "
            "features in approved plan order."
        )
    if manifest.task != "regression" and len(manifest.class_labels) > len(
        selected_class_indices
    ):
        limitations.append(
            "Class-specific cohort search covered "
            f"{len(selected_class_indices)} of {len(manifest.class_labels)} "
            "classes, selected by held-out support then verified label order."
        )
    if config.max_class_cohort_evaluations == 0:
        limitations.append("Class-specific cohort search was disabled by config.")
    elif class_cohort_evaluations >= config.max_class_cohort_evaluations:
        limitations.append(
            "Class-specific cohort evaluation reached its configured cap of "
            f"{config.max_class_cohort_evaluations}."
        )
    if manifest.task != "regression" and not manifest.probability_columns:
        limitations.append(
            "Probability-dependent analysis is unsupported because no verified "
            "model probabilities were exported."
        )
    if manifest.task != "regression" and manifest.probability_columns:
        limitations.append(
            "Expected calibration error uses fixed equal-width top-label bins "
            "on this validation sample; it is descriptive, not a calibration guarantee."
        )
    if manifest.task == "regression" and np.ptp(actual) == 0.0:
        limitations.append(
            "The held-out target is constant; target-range cohorts are not informative."
        )

    provenance = AnalysisProvenance(
        engine_version="glassbox.failure-analysis/1",
        verified_evidence=True,
        source_dataset_verified=True,
        eligible_feature_count=len(eligible_names),
        analyzed_feature_count=len(selected_features),
        evaluated_cohort_count=len(candidate_rows),
        pairwise_intersection_count=pair_count,
        statistical_test_count=test_count,
        statistical_correction="Holm-Bonferroni across evaluated cohorts",
        source_row_join="physical Parquet row ordinal",
        raw_feature_values_in_examples=False,
    )
    payload = {
        "schema_version": 1,
        "evidence_identity": identity.model_dump(mode="json"),
        "analysis_config": config.model_dump(mode="json"),
        "task": manifest.task,
        "global_metrics": global_metrics,
        "class_analysis": [item.model_dump(mode="json") for item in class_metrics],
        "regression_analysis": regression,
        "confidence_analysis": confidence.model_dump(mode="json"),
        "cohort_findings": [item.model_dump(mode="json") for item in cohort_findings],
        "representative_failures": [
            item.model_dump(mode="json") for item in representatives
        ],
        "limitations": limitations,
        "provenance": provenance.model_dump(mode="json"),
    }
    report_hash = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
    report = FailureAnalysisReport.model_validate(
        {**payload, "report_hash": report_hash}
    )
    if not report.verify_hash():
        raise FailureAnalysisError("internal report hash verification failed")
    return report


def _load_heldout_features(
    dataset: Path,
    features: list[str],
    target_name: str,
    source_row_ids: list[int],
    expected_actual: list[Any],
    classification_labels: list[Any] | None,
    config: FailureAnalysisConfig,
    deadline: float,
) -> dict[str, list[Any]]:
    parquet = pq.ParquetFile(dataset, pre_buffer=False)
    row_count = int(parquet.metadata.num_rows)
    if any(row < 0 or row >= row_count for row in source_row_ids):
        raise FailureAnalysisError(
            "prediction source row is outside registered dataset"
        )
    order = np.argsort(np.asarray(source_row_ids, dtype=np.int64), kind="stable")
    sorted_rows = np.asarray(source_row_ids, dtype=np.int64)[order]
    result = {name: [None] * len(source_row_ids) for name in features}
    actuals: list[Any] = [None] * len(source_row_ids)
    columns = [*features, target_name]
    offset = 0
    for batch in parquet.iter_batches(
        batch_size=config.batch_rows, columns=columns, use_threads=False
    ):
        _check_deadline(deadline)
        end = offset + batch.num_rows
        left = int(np.searchsorted(sorted_rows, offset, side="left"))
        right = int(np.searchsorted(sorted_rows, end, side="left"))
        if right > left:
            eval_indices = order[left:right]
            local_indices = (sorted_rows[left:right] - offset).tolist()
            take = pa.array(local_indices, type=pa.int64())
            for column_index, name in enumerate(columns):
                observed = batch.column(column_index).take(take).to_pylist()
                if name == target_name:
                    for index, value in zip(eval_indices, observed, strict=True):
                        actuals[int(index)] = value
                else:
                    values = result[name]
                    for index, value in zip(eval_indices, observed, strict=True):
                        values[int(index)] = value
        offset = end
    if any(value is None for value in actuals):
        raise FailureAnalysisError(
            "source row join did not resolve all held-out targets"
        )
    for source_actual, evidence_actual in zip(actuals, expected_actual, strict=True):
        values_match = (
            _classification_source_value_matches(
                source_actual, evidence_actual, classification_labels
            )
            if classification_labels is not None
            else _value_key(source_actual) == _value_key(evidence_actual)
        )
        if not values_match:
            raise FailureAnalysisError(
                "held-out actual value differs from the registered source row"
            )
    return result


def _unseen_category_keys(
    dataset: Path,
    features: list[str],
    heldout_values: dict[str, list[Any]],
    assignment_path: Path,
    config: FailureAnalysisConfig,
    deadline: float,
) -> dict[str, set[bytes]]:
    """Find validation categories absent from the rows actually fitted."""
    categorical = [
        name
        for name in features
        if _feature_kind(_arrow_type(dataset, name)) == "category"
    ]
    remaining = {
        name: {
            _value_key(value)
            for value in heldout_values[name]
            if not _is_missing(value)
        }
        for name in categorical
    }
    if not remaining:
        return {}
    parquet = pq.ParquetFile(dataset, pre_buffer=False)
    row_count = int(parquet.metadata.num_rows)
    with assignment_path.open("rb") as stream:
        header = stream.read(16)
    if len(header) != 16:
        raise FailureAnalysisError("verified split assignment header is truncated")
    magic, assigned_rows = struct.unpack(">8sQ", header)
    if magic != b"GBXSPLT1" or assigned_rows != row_count:
        raise FailureAnalysisError("verified split assignment shape changed")
    assignment_codes = np.memmap(
        assignment_path,
        mode="r",
        dtype=np.uint8,
        offset=16,
        shape=(row_count,),
    )
    offset = 0
    for batch in parquet.iter_batches(
        batch_size=config.batch_rows,
        columns=categorical,
        use_threads=False,
    ):
        _check_deadline(deadline)
        end = offset + batch.num_rows
        fitted_rows = np.flatnonzero(assignment_codes[offset:end] == 1)
        if fitted_rows.size:
            for column_index, name in enumerate(categorical):
                candidates = remaining[name]
                if not candidates:
                    continue
                values = batch.column(column_index).to_pylist()
                for local_row in fitted_rows:
                    value = values[int(local_row)]
                    if not _is_missing(value):
                        candidates.discard(_value_key(value))
        offset = end
        if all(not values for values in remaining.values()):
            break
    del assignment_codes
    return remaining


def _feature_kind(arrow_type: pa.DataType) -> Literal["numeric", "category"] | None:
    if pa.types.is_boolean(arrow_type):
        return "category"
    if (
        pa.types.is_integer(arrow_type)
        or pa.types.is_floating(arrow_type)
        or pa.types.is_decimal(arrow_type)
    ):
        return "numeric"
    if (
        pa.types.is_string(arrow_type)
        or pa.types.is_large_string(arrow_type)
        or pa.types.is_dictionary(arrow_type)
    ):
        return "category"
    return None


def _arrow_type(dataset: Path, name: str) -> pa.DataType:
    return pq.read_schema(dataset).field(name).type


def _feature_groups(
    name: str,
    values: list[Any],
    arrow_type: pa.DataType,
    config: FailureAnalysisConfig,
    *,
    unseen_keys: set[bytes] | None = None,
) -> list[_DimensionGroup]:
    kind = _feature_kind(arrow_type)
    if kind == "numeric":
        return _numeric_groups(
            name, values, config.max_numeric_bins, kind="numeric_range"
        )
    if kind != "category":
        return []
    keys = [_value_key(value) if not _is_missing(value) else None for value in values]
    counts: dict[bytes, int] = {}
    representatives: dict[bytes, Any] = {}
    for key, value in zip(keys, values, strict=True):
        if key is not None:
            counts[key] = counts.get(key, 0) + 1
            representatives[key] = _json_scalar(value)
    ranked = sorted(counts, key=lambda key: (-counts[key], key))
    selected = ranked[: config.max_categorical_values]
    groups: list[_DimensionGroup] = []
    for key in selected:
        mask = np.fromiter(
            (item == key for item in keys), dtype=np.bool_, count=len(keys)
        )
        groups.append(
            _DimensionGroup(
                CohortDimension(
                    feature=name,
                    kind=(
                        "unseen_category"
                        if unseen_keys is not None and key in unseen_keys
                        else "category"
                    ),
                    value=representatives[key],
                ),
                mask,
            )
        )
    if len(selected) < len(ranked):
        selected_set = set(selected)
        mask = np.fromiter(
            (item is not None and item not in selected_set for item in keys),
            dtype=np.bool_,
            count=len(keys),
        )
        groups.append(
            _DimensionGroup(
                CohortDimension(feature=name, kind="other_categories"), mask
            )
        )
    missing = np.fromiter(
        (item is None for item in keys), dtype=np.bool_, count=len(keys)
    )
    if missing.any():
        groups.append(
            _DimensionGroup(CohortDimension(feature=name, kind="missing"), missing)
        )
    return groups


def _numeric_groups(
    name: str,
    values: list[Any] | np.ndarray[Any, Any],
    requested_bins: int,
    *,
    kind: Literal["numeric_range", "target_range"],
) -> list[_DimensionGroup]:
    numeric = np.asarray(
        [float(value) if not _is_missing(value) else np.nan for value in values],
        dtype=np.float64,
    )
    present = np.isfinite(numeric)
    if not present.any():
        return []
    present_values = numeric[present]
    quantiles = np.linspace(0.0, 1.0, requested_bins + 1)
    edges = np.unique(np.quantile(present_values, quantiles, method="linear"))
    if len(edges) == 1:
        masks = [present]
        bounds = [(float(edges[0]), float(edges[0]))]
    else:
        bucket = np.searchsorted(edges[1:-1], numeric, side="right")
        masks = [present & (bucket == index) for index in range(len(edges) - 1)]
        bounds = [
            (float(edges[index]), float(edges[index + 1]))
            for index in range(len(edges) - 1)
        ]
    groups: list[_DimensionGroup] = []
    for index, (mask, (lower, upper)) in enumerate(zip(masks, bounds, strict=True)):
        if not mask.any():
            continue
        groups.append(
            _DimensionGroup(
                CohortDimension(
                    feature=name,
                    kind=kind,
                    lower=lower,
                    upper=upper,
                    upper_inclusive=index == len(masks) - 1,
                ),
                mask,
            )
        )
    missing = ~present
    if missing.any() and kind == "numeric_range":
        groups.append(
            _DimensionGroup(CohortDimension(feature=name, kind="missing"), missing)
        )
    return groups


def _append_candidate(
    candidates: list[dict[str, Any]],
    dimensions: tuple[_DimensionGroup, ...],
    mask: np.ndarray[Any, np.dtype[np.bool_]],
    losses: np.ndarray[Any, np.dtype[np.float64]],
    task: str,
    config: FailureAnalysisConfig,
    *,
    evidence_kind: Literal["exploratory_association", "outcome_stratification"],
) -> None:
    rows = int(mask.sum())
    complement_mask = ~mask
    complement_rows = len(mask) - rows
    if rows == 0 or complement_rows == 0:
        return
    cohort_values = losses[mask]
    complement_values = losses[complement_mask]
    cohort_performance = float(cohort_values.mean())
    complement_performance = float(complement_values.mean())
    difference = cohort_performance - complement_performance
    dimension_models = [group.dimension.model_dump(mode="json") for group in dimensions]
    finding_id = hashlib.sha256(
        canonical_json_bytes(
            {
                "dimensions": dimension_models,
                "metric": "error_rate"
                if task != "regression"
                else "mean_absolute_error",
                "evidence_kind": evidence_kind,
            }
        )
    ).hexdigest()
    if task == "regression":
        diff_interval, p_value, testable = _welch_difference(
            cohort_values, complement_values
        )
        performance_interval = _mean_interval(cohort_values)
        complement_interval = _mean_interval(complement_values)
        error_count = None
        absolute_loss_sum = float(cohort_values.sum())
    else:
        cohort_errors = int(cohort_values.sum())
        complement_errors = int(complement_values.sum())
        performance_interval = _wilson(cohort_errors, rows)
        complement_interval = _wilson(complement_errors, complement_rows)
        diff_interval, p_value, testable = _proportion_difference(
            cohort_errors, rows, complement_errors, complement_rows
        )
        error_count = cohort_errors
        absolute_loss_sum = None
    global_baseline = float(losses.mean())
    candidates.append(
        {
            "finding_id": finding_id,
            "dimensions": dimensions,
            "dimension_models": dimension_models,
            "mask": mask,
            "metric": "error_rate" if task != "regression" else "mean_absolute_error",
            "rows": rows,
            "fraction": rows / len(mask),
            "error_count": error_count,
            "absolute_loss_sum": absolute_loss_sum,
            "performance": cohort_performance,
            "complement_rows": complement_rows,
            "complement_performance": complement_performance,
            "overall_baseline": global_baseline,
            "difference": difference,
            "relative_difference": (
                difference / complement_performance
                if complement_performance > 0
                else None
            ),
            "performance_interval": performance_interval,
            "complement_interval": complement_interval,
            "difference_interval": diff_interval,
            "minimum_support_met": rows >= config.min_cohort_rows
            and complement_rows >= config.min_cohort_rows,
            "p_value": p_value if testable else None,
            "adjusted_p_value": None,
            "testable": testable
            and rows >= config.min_cohort_rows
            and complement_rows >= config.min_cohort_rows,
            "statistical_status": "exploratory",
            "evidence_kind": evidence_kind,
            "representative_evaluation_row_ids": [],
        }
    )


def _append_class_recall_candidate(
    candidates: list[dict[str, Any]],
    group: _DimensionGroup,
    actual: np.ndarray[Any, np.dtype[np.int64]],
    predicted: np.ndarray[Any, np.dtype[np.int64]],
    labels: list[Any],
    class_index: int,
    config: FailureAnalysisConfig,
) -> None:
    class_mask = actual == class_index
    cohort_mask = group.mask & class_mask
    complement_mask = ~group.mask & class_mask
    rows = int(cohort_mask.sum())
    complement_rows = int(complement_mask.sum())
    if rows == 0 or complement_rows == 0:
        return
    hits = int(np.count_nonzero(cohort_mask & (predicted == class_index)))
    complement_hits = int(
        np.count_nonzero(complement_mask & (predicted == class_index))
    )
    recall = hits / rows
    complement_recall = complement_hits / complement_rows
    # A positive delta means recall is lower in the named cohort.
    difference = complement_recall - recall
    miss_interval, p_value, testable = _proportion_difference(
        rows - hits,
        rows,
        complement_rows - complement_hits,
        complement_rows,
    )
    dimensions = (
        group,
        _DimensionGroup(
            CohortDimension(
                feature="actual_class",
                kind="class_label",
                value=_json_scalar(labels[class_index]),
            ),
            cohort_mask,
        ),
    )
    dimension_models = [item.dimension.model_dump(mode="json") for item in dimensions]
    finding_id = hashlib.sha256(
        canonical_json_bytes(
            {
                "dimensions": dimension_models,
                "metric": "class_recall",
                "evidence_kind": "exploratory_association",
            }
        )
    ).hexdigest()
    delta_interval = miss_interval
    candidates.append(
        {
            "finding_id": finding_id,
            "dimensions": dimensions,
            "dimension_models": dimension_models,
            "mask": cohort_mask,
            "metric": "class_recall",
            "rows": rows,
            "fraction": rows / len(actual),
            "error_count": rows - hits,
            "absolute_loss_sum": None,
            "performance": recall,
            "complement_rows": complement_rows,
            "complement_performance": complement_recall,
            "overall_baseline": (hits + complement_hits) / (rows + complement_rows),
            "difference": difference,
            "relative_difference": (
                difference / complement_recall if complement_recall > 0 else None
            ),
            "performance_interval": _wilson(hits, rows),
            "complement_interval": _wilson(complement_hits, complement_rows),
            "difference_interval": delta_interval,
            "minimum_support_met": rows >= config.min_cohort_rows
            and complement_rows >= config.min_cohort_rows,
            "p_value": p_value if testable else None,
            "adjusted_p_value": None,
            "testable": testable
            and rows >= config.min_cohort_rows
            and complement_rows >= config.min_cohort_rows,
            "statistical_status": "exploratory",
            "evidence_kind": "exploratory_association",
            "representative_evaluation_row_ids": [],
        }
    )


def _adjust_multiple_comparisons(candidates: list[dict[str, Any]], alpha: float) -> int:
    eligible = [candidate for candidate in candidates if candidate["testable"]]
    ranked = sorted(eligible, key=lambda item: (item["p_value"], item["finding_id"]))
    running = 0.0
    count = len(ranked)
    for index, candidate in enumerate(ranked):
        adjusted = min(1.0, (count - index) * float(candidate["p_value"]))
        running = max(running, adjusted)
        candidate["adjusted_p_value"] = running
    for candidate in candidates:
        if not candidate["minimum_support_met"]:
            candidate["statistical_status"] = "insufficient_support"
        elif candidate["p_value"] is None:
            candidate["statistical_status"] = "exploratory_low_expected_count"
        elif (
            candidate["adjusted_p_value"] is not None
            and candidate["adjusted_p_value"] < alpha
            and candidate["difference"] > 0
        ):
            candidate["statistical_status"] = "statistically_supported"
        else:
            candidate["statistical_status"] = "exploratory"
    return count


def _candidate_to_model(candidate: dict[str, Any]) -> CohortFinding:
    dimensions = [group.dimension for group in candidate["dimensions"]]
    description = "; ".join(_describe_dimension(item) for item in dimensions)
    metric = candidate["metric"]
    if metric == "error_rate":
        summary = (
            f"Observed error rate {candidate['performance']:.4f} for "
            f"{candidate['rows']} rows "
            f"versus {candidate['complement_performance']:.4f} in the complement."
        )
    elif metric == "class_recall":
        summary = (
            f"Observed class recall {candidate['performance']:.4f} for "
            f"{candidate['rows']} true-class rows versus "
            f"{candidate['complement_performance']:.4f} in the complement."
        )
    else:
        summary = (
            f"Observed mean absolute error {candidate['performance']:.6g} for "
            f"{candidate['rows']} rows versus "
            f"{candidate['complement_performance']:.6g} "
            "in the complement."
        )
    status = cast(
        Literal[
            "statistically_supported",
            "exploratory",
            "exploratory_low_expected_count",
            "insufficient_support",
        ],
        candidate["statistical_status"],
    )
    return CohortFinding(
        finding_id=candidate["finding_id"],
        dimensions=dimensions,
        metric=metric,
        cohort_rows=candidate["rows"],
        evaluation_fraction=candidate["fraction"],
        error_count=candidate["error_count"],
        absolute_loss_sum=candidate["absolute_loss_sum"],
        performance=candidate["performance"],
        complement_rows=candidate["complement_rows"],
        complement_performance=candidate["complement_performance"],
        overall_baseline=candidate["overall_baseline"],
        absolute_difference=candidate["difference"],
        relative_difference=candidate["relative_difference"],
        performance_interval_95=list(candidate["performance_interval"]),
        complement_interval_95=list(candidate["complement_interval"]),
        difference_interval_95=list(candidate["difference_interval"]),
        minimum_support_met=candidate["minimum_support_met"],
        p_value=candidate["p_value"],
        adjusted_p_value=candidate["adjusted_p_value"],
        statistical_status=status,
        evidence_kind=candidate["evidence_kind"],
        description=(
            f"{description}: {summary} This is an observed association, "
            "not a causal claim."
        ),
        representative_evaluation_row_ids=candidate[
            "representative_evaluation_row_ids"
        ],
    )


def _classification_metrics(
    labels: list[Any],
    actual: np.ndarray[Any, np.dtype[np.int64]],
    predicted: np.ndarray[Any, np.dtype[np.int64]],
    positive_class: Any,
) -> tuple[list[ClassMetric], dict[str, Any], Any | None]:
    matrix = np.zeros((len(labels), len(labels)), dtype=np.int64)
    np.add.at(matrix, (actual, predicted), 1)
    class_metrics: list[ClassMetric] = []
    for index, label in enumerate(labels):
        support = int(matrix[index, :].sum())
        predicted_count = int(matrix[:, index].sum())
        true_positive = int(matrix[index, index])
        precision = true_positive / predicted_count if predicted_count else None
        recall = true_positive / support if support else None
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision is not None and recall is not None and precision + recall > 0
            else (0.0 if precision is not None and recall is not None else None)
        )
        class_metrics.append(
            ClassMetric(
                label=_json_scalar(label),
                support=support,
                predicted_count=predicted_count,
                true_positive=true_positive,
                errors=support - true_positive,
                precision=precision,
                recall=recall,
                f1=f1,
            )
        )
    count = int(len(actual))
    errors = int(count - np.trace(matrix))
    global_metrics: dict[str, Any] = {
        "evidence_kind": "verified_descriptive",
        "evaluation_rows": count,
        "correct_predictions": count - errors,
        "errors": errors,
        "accuracy": float((count - errors) / count) if count else None,
        "error_rate": float(errors / count) if count else None,
        "confusion_matrix": {
            "label_order": [_json_scalar(label) for label in labels],
            "actual_rows_predicted_columns": matrix.tolist(),
        },
    }
    resolved_positive = positive_class
    if len(labels) == 2 and _value_key(positive_class) not in {
        _value_key(item) for item in labels
    }:
        resolved_positive = labels[-1]
    if len(labels) == 2:
        positive_index = next(
            index
            for index, label in enumerate(labels)
            if _value_key(label) == _value_key(resolved_positive)
        )
        false_positive = int(
            matrix[:, positive_index].sum() - matrix[positive_index, positive_index]
        )
        false_negative = int(
            matrix[positive_index, :].sum() - matrix[positive_index, positive_index]
        )
        global_metrics["binary_positive_class"] = _json_scalar(resolved_positive)
        global_metrics["false_positives"] = false_positive
        global_metrics["false_negatives"] = false_negative
    else:
        pairs: list[dict[str, Any]] = []
        for true_index in range(len(labels)):
            for predicted_index in range(len(labels)):
                n = int(matrix[true_index, predicted_index])
                if true_index != predicted_index and n:
                    pairs.append(
                        {
                            "actual": _json_scalar(labels[true_index]),
                            "predicted": _json_scalar(labels[predicted_index]),
                            "count": n,
                        }
                    )
        pairs.sort(
            key=lambda item: (
                -item["count"],
                _value_key(item["actual"]),
                _value_key(item["predicted"]),
            )
        )
        global_metrics["most_frequent_confusions"] = pairs[:10]
    return class_metrics, global_metrics, resolved_positive


def _regression_metrics(
    actual: np.ndarray[Any, np.dtype[np.float64]],
    predicted: np.ndarray[Any, np.dtype[np.float64]],
) -> tuple[dict[str, Any], dict[str, Any], list[ClassMetric]]:
    residual = predicted - actual
    absolute = np.abs(residual)
    metrics = {
        "evidence_kind": "verified_descriptive",
        "evaluation_rows": int(len(actual)),
        "mae": float(absolute.mean()),
        "rmse": float(np.sqrt(np.mean(np.square(residual)))),
        "residual_bias_predicted_minus_actual": float(residual.mean()),
        "underprediction_count": int(np.count_nonzero(residual < 0)),
        "overprediction_count": int(np.count_nonzero(residual > 0)),
        "exact_prediction_count": int(np.count_nonzero(residual == 0)),
        "absolute_error_quantiles": {
            str(q): float(np.quantile(absolute, q, method="linear"))
            for q in (0.0, 0.5, 0.9, 0.95, 0.99, 1.0)
        },
        "constant_target": bool(np.ptp(actual) == 0.0),
    }
    return metrics, metrics.copy(), []


def _classification_confidence(
    probabilities: np.ndarray[Any, Any],
    actual: np.ndarray[Any, np.dtype[np.int64]],
    predicted: np.ndarray[Any, np.dtype[np.int64]],
    correct: np.ndarray[Any, np.dtype[np.bool_]],
    labels: list[Any],
    positive_class: Any | None,
    config: FailureAnalysisConfig,
) -> ConfidenceAnalysis:
    count = len(actual)
    predicted_confidence = probabilities[np.arange(count), predicted]
    true_confidence = probabilities[np.arange(count), actual]
    bins: list[ConfidenceBin] = []
    edges = np.linspace(0.0, 1.0, config.calibration_bins + 1)
    ece = 0.0
    for index in range(config.calibration_bins):
        include = (predicted_confidence >= edges[index]) & (
            predicted_confidence <= edges[index + 1]
            if index == config.calibration_bins - 1
            else predicted_confidence < edges[index + 1]
        )
        n = int(include.sum())
        mean_confidence = float(predicted_confidence[include].mean()) if n else None
        accuracy = float(correct[include].mean()) if n else None
        if n and mean_confidence is not None and accuracy is not None:
            ece += n / count * abs(mean_confidence - accuracy)
        bins.append(
            ConfidenceBin(
                lower=float(edges[index]),
                upper=float(edges[index + 1]),
                rows=n,
                mean_confidence=mean_confidence,
                accuracy=accuracy,
            )
        )
    high = predicted_confidence >= config.confidence_threshold
    high_count = int(high.sum())
    brier: float | None = None
    positive: Any | None = None
    if len(labels) == 2 and positive_class is not None:
        positive_index = next(
            (
                index
                for index, label in enumerate(labels)
                if _value_key(label) == _value_key(positive_class)
            ),
            None,
        )
        if positive_index is not None:
            target = (actual == positive_index).astype(np.float64)
            brier = float(np.mean(np.square(probabilities[:, positive_index] - target)))
            positive = _json_scalar(positive_class)
    return ConfidenceAnalysis(
        status="available",
        predicted_confidence_correct=_distribution(predicted_confidence[correct]),
        predicted_confidence_incorrect=_distribution(predicted_confidence[~correct]),
        true_class_probability_mean=float(true_confidence.mean()),
        high_confidence_threshold=config.confidence_threshold,
        high_confidence_error_count=int(np.count_nonzero(high & ~correct)),
        high_confidence_error_rate=(
            float(np.mean(~correct[high])) if high_count else None
        ),
        brier_score=brier,
        brier_positive_class=positive,
        expected_calibration_error=float(ece),
        calibration_bins=bins,
        binning=(
            f"Top-label confidence in {config.calibration_bins} fixed "
            "equal-width bins over [0, 1]."
        ),
    )


def _representative_failures(
    task: str,
    predictions: dict[str, list[Any]],
    row_ids: list[str],
    source_ids: list[int],
    positions: list[int],
    losses: np.ndarray[Any, np.dtype[np.float64]],
    true_index: np.ndarray[Any, np.dtype[np.int64]] | None,
    predicted_index: np.ndarray[Any, np.dtype[np.int64]] | None,
    confidence: np.ndarray[Any, Any] | None,
    findings: list[CohortFinding],
    membership: dict[str, np.ndarray[Any, np.dtype[np.bool_]]],
    config: FailureAnalysisConfig,
) -> list[RepresentativeFailure]:
    chosen: list[tuple[int, str, str | None]] = []
    seen: set[int] = set()
    if task == "regression":
        ranked = sorted(
            range(len(losses)), key=lambda index: (-losses[index], positions[index])
        )
        chosen.extend(
            (index, "largest_absolute_error", None)
            for index in ranked[: config.max_examples]
        )
    else:
        assert true_index is not None and predicted_index is not None
        wrong = np.flatnonzero(true_index != predicted_index).tolist()
        if confidence is not None:
            ranked = sorted(
                wrong, key=lambda index: (-confidence[index], positions[index])
            )
            chosen.extend(
                (index, "high_confidence_misclassification", None)
                for index in ranked[: min(config.max_examples, 10)]
            )
        pairs: dict[tuple[int, int], list[int]] = {}
        for index in wrong:
            pairs.setdefault(
                (int(true_index[index]), int(predicted_index[index])), []
            ).append(index)
        common_pairs = sorted(pairs, key=lambda pair: (-len(pairs[pair]), pair))[:3]
        for pair in common_pairs:
            ordered = sorted(
                pairs[pair],
                key=lambda index: (
                    -(confidence[index] if confidence is not None else 0.0),
                    positions[index],
                ),
            )
            chosen.extend(
                (index, "common_class_confusion", None) for index in ordered[:2]
            )
    for finding in findings[: min(5, len(findings))]:
        mask = membership[finding.finding_id]
        candidates = np.flatnonzero(mask & (losses > 0)).tolist()
        candidates.sort(
            key=lambda index: (
                -(confidence[index] if confidence is not None else losses[index]),
                -losses[index],
                positions[index],
            )
        )
        chosen.extend(
            (index, "high_error_cohort", finding.finding_id) for index in candidates[:2]
        )
    output: list[RepresentativeFailure] = []
    for index, reason, cohort_id in chosen:
        if index in seen or len(output) >= config.max_examples:
            continue
        seen.add(index)
        output.append(
            RepresentativeFailure(
                evaluation_row_id=row_ids[index],
                source_row_id=source_ids[index],
                evaluation_position=positions[index],
                actual=_json_scalar(predictions["actual"][index]),
                predicted=_json_scalar(predictions["predicted"][index]),
                reason=cast(
                    Literal[
                        "high_confidence_misclassification",
                        "common_class_confusion",
                        "largest_absolute_error",
                        "high_error_cohort",
                    ],
                    reason,
                ),
                confidence=float(confidence[index]) if confidence is not None else None,
                absolute_error=float(losses[index]) if task == "regression" else None,
                cohort_finding_id=cohort_id,
            )
        )
    return output


def _cohort_example_indices(
    mask: np.ndarray[Any, np.dtype[np.bool_]],
    losses: np.ndarray[Any, np.dtype[np.float64]],
    confidence: np.ndarray[Any, Any] | None,
    maximum: int,
) -> list[int]:
    indices = np.flatnonzero(mask & (losses > 0)).tolist()
    indices.sort(
        key=lambda index: (
            -(confidence[index] if confidence is not None else losses[index]),
            -losses[index],
            index,
        )
    )
    return indices[: min(maximum, 3)]


def _classification_metrics_labels(
    values: list[Any], label_index: dict[bytes, int], name: str
) -> np.ndarray[Any, np.dtype[np.int64]]:
    try:
        return np.asarray(
            [label_index[_value_key(value)] for value in values], dtype=np.int64
        )
    except KeyError as exc:
        raise FailureAnalysisError(
            f"{name} contains a label outside the verified class order"
        ) from exc


def _label_indices(
    values: list[Any], label_index: dict[bytes, int], name: str
) -> np.ndarray[Any, np.dtype[np.int64]]:
    return _classification_metrics_labels(values, label_index, name)


def _finite_numeric(
    values: list[Any], name: str
) -> np.ndarray[Any, np.dtype[np.float64]]:
    try:
        output = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError, OverflowError) as exc:
        raise FailureAnalysisError(f"{name} contains a non-numeric value") from exc
    if not np.isfinite(output).all():
        raise FailureAnalysisError(f"{name} contains a non-finite value")
    return output


def _wilson(successes: int, count: int) -> tuple[float, float]:
    if count == 0:
        return 0.0, 1.0
    p = successes / count
    z2 = _WILSON_Z**2
    denominator = 1.0 + z2 / count
    center = (p + z2 / (2 * count)) / denominator
    margin = (
        _WILSON_Z * math.sqrt(p * (1 - p) / count + z2 / (4 * count**2)) / denominator
    )
    return max(0.0, center - margin), min(1.0, center + margin)


def _proportion_difference(
    positive_a: int, n_a: int, positive_b: int, n_b: int
) -> tuple[tuple[float, float], float | None, bool]:
    p_a = positive_a / n_a
    p_b = positive_b / n_b
    difference = p_a - p_b
    lower_a, upper_a = _wilson(positive_a, n_a)
    lower_b, upper_b = _wilson(positive_b, n_b)
    lower_margin = math.sqrt((p_a - lower_a) ** 2 + (upper_b - p_b) ** 2)
    upper_margin = math.sqrt((upper_a - p_a) ** 2 + (p_b - lower_b) ** 2)
    difference_interval = (
        difference - lower_margin,
        difference + upper_margin,
    )
    pooled = (positive_a + positive_b) / (n_a + n_b)
    expected = [pooled * n_a, pooled * n_b, (1 - pooled) * n_a, (1 - pooled) * n_b]
    if min(expected) < 5:
        return difference_interval, None, False
    pooled_variance = pooled * (1 - pooled) * (1 / n_a + 1 / n_b)
    if pooled_variance == 0.0:
        p_value = 1.0
    else:
        z = abs(difference) / math.sqrt(pooled_variance)
        p_value = math.erfc(z / math.sqrt(2.0))
    return difference_interval, p_value, True


def _welch_difference(
    values_a: np.ndarray[Any, np.dtype[np.float64]],
    values_b: np.ndarray[Any, np.dtype[np.float64]],
) -> tuple[tuple[float, float], float | None, bool]:
    difference = float(values_a.mean() - values_b.mean())
    var_a = float(values_a.var(ddof=1)) if len(values_a) > 1 else 0.0
    var_b = float(values_b.var(ddof=1)) if len(values_b) > 1 else 0.0
    standard_error = math.sqrt(var_a / len(values_a) + var_b / len(values_b))
    if standard_error == 0.0:
        p_value = 0.0 if difference != 0.0 else 1.0
        return (difference, difference), p_value, True
    z = abs(difference) / standard_error
    p_value = math.erfc(z / math.sqrt(2.0))
    margin = _WILSON_Z * standard_error
    return (difference - margin, difference + margin), p_value, True


def _mean_interval(
    values: np.ndarray[Any, np.dtype[np.float64]],
) -> tuple[float, float]:
    mean = float(values.mean())
    if len(values) < 2:
        return (mean, mean)
    margin = _WILSON_Z * float(values.std(ddof=1)) / math.sqrt(len(values))
    return mean - margin, mean + margin


def _distribution(values: np.ndarray[Any, Any]) -> dict[str, float | int] | None:
    if len(values) == 0:
        return None
    return {
        "rows": int(len(values)),
        "mean": float(values.mean()),
        "median": float(np.quantile(values, 0.5, method="linear")),
    }


def _check_memory_estimate(
    *,
    rows: int,
    feature_count: int,
    probability_count: int,
    config: FailureAnalysisConfig,
    dataset: Path,
    selected_features: list[str],
    target_name: str,
) -> None:
    parquet = pq.ParquetFile(dataset, pre_buffer=False)
    schema = parquet.schema_arrow
    projected_bytes_per_row = 0
    for name in [*selected_features, target_name]:
        data_type = schema.field(name).type
        if (
            pa.types.is_boolean(data_type)
            or pa.types.is_integer(data_type)
            or pa.types.is_floating(data_type)
            or pa.types.is_decimal(data_type)
        ):
            projected_bytes_per_row += max(8, int(data_type.bit_width / 8))
        else:
            projected_bytes_per_row += 64
    estimate = (
        rows * (256 + feature_count * 64 + probability_count * 16)
        + config.batch_rows * projected_bytes_per_row
        + (feature_count * 12 + 1) * rows
    )
    if estimate > config.memory_bytes:
        raise FailureAnalysisError(
            f"analysis memory estimate {estimate} exceeds configured limit "
            f"{config.memory_bytes}"
        )


def _describe_dimension(dimension: CohortDimension) -> str:
    if dimension.kind == "numeric_range":
        right = "]" if dimension.upper_inclusive else ")"
        return (
            f"{dimension.feature} in [{dimension.lower:.6g}, "
            f"{dimension.upper:.6g}{right}"
        )
    if dimension.kind == "target_range":
        right = "]" if dimension.upper_inclusive else ")"
        return f"target value in [{dimension.lower:.6g}, {dimension.upper:.6g}{right}"
    if dimension.kind == "missing":
        return f"{dimension.feature} is missing"
    if dimension.kind == "other_categories":
        return f"{dimension.feature} is in other categories"
    if dimension.kind == "class_label":
        label = json.dumps(dimension.value, ensure_ascii=False, sort_keys=True)
        return f"true class is {label}"
    if dimension.kind == "unseen_category":
        value = json.dumps(dimension.value, ensure_ascii=False, sort_keys=True)
        return (
            f"{dimension.feature} category {value} is absent from fitted training rows"
        )
    value = json.dumps(dimension.value, ensure_ascii=False, sort_keys=True)
    return f"{dimension.feature} equals {value}"


def _value_key(value: Any) -> bytes:
    return canonical_json_bytes(_json_scalar(value))


def _classification_source_value_matches(
    source_value: Any, evidence_value: Any, class_labels: list[Any]
) -> bool:
    """Compare raw labels with the generated artifact's canonical string labels.

    Generated training encodes class labels as stable strings. The source
    dataset can retain numeric or boolean storage types, so use the same
    ``str(value).strip()`` normalization as ``encode_class_labels`` while
    requiring both values to resolve to a verified manifest class.
    """

    def normalized(value: Any) -> bytes | None:
        if _is_missing(value):
            return None
        return canonical_json_bytes(str(_json_scalar(value)).strip())

    source_key = normalized(source_value)
    evidence_key = normalized(evidence_value)
    allowed_keys = {
        key for label in class_labels if (key := normalized(label)) is not None
    }
    return (
        source_key is not None
        and source_key == evidence_key
        and source_key in allowed_keys
    )


def _json_scalar(value: Any) -> Any:
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        return {"bytes_sha256": hashlib.sha256(value).hexdigest()}
    if isinstance(value, float) and not math.isfinite(value):
        return {"nonfinite": repr(value)}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, np.generic):
        value = value.item()
    return isinstance(value, float) and not math.isfinite(value)


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FailureAnalysisError(
            f"verified package metadata is unreadable: {path.name}"
        ) from exc
    if not isinstance(value, dict):
        raise FailureAnalysisError(f"verified package metadata is invalid: {path.name}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _check_deadline(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise FailureAnalysisError("failure analysis exceeded configured runtime limit")

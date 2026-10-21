"""Paired comparison of two independently verified F1-A model packages.

The module deliberately admits prediction rows only after the normal F1-A
package verifier succeeds.  Training plans and generated source may differ;
the comparison contract instead requires matching evaluation semantics and
either exact validation membership (paired) or explicitly aggregate-only
results.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import struct
import tempfile
import time
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, model_validator

from glassbox.core.staging import publish_file_no_replace
from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.provenance.evaluation import (
    EvaluationEvidenceError,
    EvaluationEvidenceManifest,
    canonical_json_bytes,
    verify_evaluation_evidence,
)
from glassbox.reporting.failure_analysis import (
    CohortDimension,
    CohortFinding,
    FailureAnalysisReport,
)

MODEL_COMPARISON_VERSION: Literal["glassbox.model-comparison/1"] = (
    "glassbox.model-comparison/1"
)
_HASH_PATTERN = r"^[0-9a-f]{64}$"
_SPLIT_HEADER = struct.Struct(">8sQ")
_SPLIT_MAGIC = b"GBXSPLT1"
_MAX_ROWS = 20_000
_MAX_ROW_INDEX_BYTES = 32 * 1024**2
_MAX_ROW_INDEX_LINE_BYTES = 16 * 1024
_Transition = Literal[
    "both_correct",
    "both_incorrect",
    "baseline_correct_candidate_incorrect",
    "baseline_incorrect_candidate_correct",
    "improved",
    "regressed",
    "unchanged",
]


class ModelComparisonError(ValueError):
    """A comparison could not safely admit or analyze its evidence."""


class ModelComparisonConfig(BaseModel):
    """Strict resource and presentation bounds for one comparison."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    max_rows_per_transition: int = Field(default=50, ge=1, le=100)
    regression_unchanged_atol: float = Field(default=1e-12, ge=0.0, le=1e-3)
    regression_unchanged_rtol: float = Field(default=1e-9, ge=0.0, le=1e-3)
    bootstrap_resamples: int = Field(default=500, ge=100, le=2_000)
    bootstrap_seed: int = Field(default=1741, ge=0, le=2**32 - 1)
    max_alignment_rows: int = Field(default=20_000, ge=1, le=_MAX_ROWS)
    max_segment_findings: int = Field(default=10, ge=1, le=10)
    max_segment_features: int = Field(default=64, ge=1, le=256)
    max_source_rows: int = Field(default=5_000_000, ge=1, le=20_000_000)
    max_runtime_seconds: int = Field(default=300, ge=1, le=3_600)
    memory_bytes: int = Field(default=512 * 1024**2, ge=16 * 1024**2)


class ModelEvidenceIdentity(BaseModel):
    """Immutable provenance identities for one side of a comparison."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    experiment_id: str
    training_run_id: str
    training_job_id: str | None
    model_name: str
    estimator_class: str
    task: Literal["binary_classification", "multiclass_classification", "regression"]
    dataset_fingerprint: str = Field(pattern=_HASH_PATTERN)
    schema_fingerprint: str = Field(pattern=_HASH_PATTERN)
    target_name: str
    positive_class: Any | None = None
    approved_plan_identity: str = Field(pattern=_HASH_PATTERN)
    approved_plan_sha256: str = Field(pattern=_HASH_PATTERN)
    model_sha256: str = Field(pattern=_HASH_PATTERN)
    generated_source_sha256: str = Field(pattern=_HASH_PATTERN)
    split_identity: str = Field(pattern=_HASH_PATTERN)
    split_assignments_sha256: str = Field(pattern=_HASH_PATTERN)
    validation_membership_sha256: str = Field(pattern=_HASH_PATTERN)
    package_manifest_sha256: str = Field(pattern=_HASH_PATTERN)
    evaluation_manifest_sha256: str = Field(pattern=_HASH_PATTERN)
    prediction_sha256: str = Field(pattern=_HASH_PATTERN)
    prediction_rows: int = Field(ge=1, le=_MAX_ROWS)
    validation_partition_rows: int = Field(ge=1)
    row_identity_scheme: str
    class_labels: list[Any] = Field(default_factory=list)
    probability_class_labels: list[Any] = Field(default_factory=list)
    split_strategy_sha256: str = Field(pattern=_HASH_PATTERN)


class CompatibilityAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    outcome: Literal[
        "compatible_paired", "compatible_aggregate_only", "incompatible", "unsupported"
    ]
    reason_codes: list[str]
    explanations: list[str]
    baseline_only_rows: int = Field(ge=0)
    candidate_only_rows: int = Field(ge=0)
    aligned_rows: int = Field(ge=0)
    disclosures: list[str] = Field(default_factory=list)


class PairedRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    source_row_id: int = Field(ge=0)
    baseline_evaluation_row_id: str = Field(pattern=_HASH_PATTERN)
    candidate_evaluation_row_id: str = Field(pattern=_HASH_PATTERN)
    baseline_evaluation_position: int = Field(ge=0)
    candidate_evaluation_position: int = Field(ge=0)
    actual: Any
    baseline_prediction: Any
    candidate_prediction: Any
    transition: Literal[
        "both_correct",
        "both_incorrect",
        "baseline_correct_candidate_incorrect",
        "baseline_incorrect_candidate_correct",
        "improved",
        "regressed",
        "unchanged",
    ]
    baseline_probabilities: list[dict[str, Any]] | None = None
    candidate_probabilities: list[dict[str, Any]] | None = None
    baseline_absolute_error: float | None = None
    candidate_absolute_error: float | None = None
    improvement: float | None = None
    residual_delta_candidate_minus_baseline: float | None = None
    segment_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_segment_ids(self) -> PairedRow:
        if self.segment_ids != sorted(set(self.segment_ids)) or any(
            re.fullmatch(_HASH_PATTERN, value) is None for value in self.segment_ids
        ):
            raise ValueError("paired row segment identities must be unique and sorted")
        return self


class ModelComparisonReport(BaseModel):
    """Canonical, content-addressed comparison report."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1]
    version: Literal["glassbox.model-comparison/1"]
    baseline: ModelEvidenceIdentity
    candidate: ModelEvidenceIdentity
    task: Literal[
        "binary_classification", "multiclass_classification", "regression", "mixed"
    ]
    compatibility: CompatibilityAssessment
    analysis_config: ModelComparisonConfig
    analysis_config_sha256: str = Field(pattern=_HASH_PATTERN)
    alignment_sha256: str | None = Field(default=None, pattern=_HASH_PATTERN)
    row_index_sha256: str | None = Field(default=None, pattern=_HASH_PATTERN)
    row_index_rows: int = Field(default=0, ge=0, le=_MAX_ROWS)
    metric_definitions: dict[str, str]
    aggregate_metrics: dict[str, Any] | None
    classification: dict[str, Any] | None
    regression: dict[str, Any] | None
    segments: dict[str, Any]
    rows: list[PairedRow] = Field(default_factory=list)
    limitations: list[str]
    report_sha256: str = Field(pattern=_HASH_PATTERN)

    @model_validator(mode="after")
    def validate_report_shape(self) -> ModelComparisonReport:
        task_value: str = self.task
        if task_value == "mixed":
            if self.baseline.task == self.candidate.task:
                raise ValueError("mixed task requires different evidence task types")
        elif self.baseline.task != task_value or self.candidate.task != task_value:
            raise ValueError("comparison task differs from evidence identities")
        if self.compatibility.outcome != "compatible_paired" and (
            self.alignment_sha256 is not None
            or self.rows
            or self.classification
            or self.regression
        ):
            raise ValueError("unpaired comparison cannot contain paired analysis")
        if self.task == "regression" and self.classification is not None:
            raise ValueError("regression report cannot contain classification analysis")
        if self.task != "regression" and self.regression is not None:
            raise ValueError("classification report cannot contain regression analysis")
        if (self.row_index_sha256 is None) != (self.row_index_rows == 0):
            raise ValueError("comparison row index digest and count must be paired")
        if self.row_index_sha256 is not None and (
            self.compatibility.outcome != "compatible_paired"
            or self.row_index_rows != self.compatibility.aligned_rows
        ):
            raise ValueError("comparison row index differs from verified alignment")
        return self

    def verify_hash(self) -> bool:
        payload = self.model_dump(mode="json", exclude={"report_sha256"})
        return (
            hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
            == self.report_sha256
        )

    def canonical_bytes(self) -> bytes:
        if not self.verify_hash():
            raise ModelComparisonError("model comparison report hash mismatch")
        return canonical_json_bytes(self.model_dump(mode="json"))


class _AdmittedEvidence:
    def __init__(
        self,
        identity: ModelEvidenceIdentity,
        manifest: EvaluationEvidenceManifest,
        table: pa.Table,
        target_semantics_sha256: str,
        feature_contract_sha256: str,
        *,
        dataset_path: Path | None = None,
        inference_features: frozenset[str] = frozenset(),
        excluded_features: frozenset[str] = frozenset(),
    ) -> None:
        self.identity = identity
        self.manifest = manifest
        self.table = table
        self.target_semantics_sha256 = target_semantics_sha256
        self.feature_contract_sha256 = feature_contract_sha256
        self.dataset_path = dataset_path
        self.inference_features = inference_features
        self.excluded_features = excluded_features


def compare_verified_models(
    baseline_package: str | Path,
    candidate_package: str | Path,
    baseline_dataset: str | Path,
    candidate_dataset: str | Path,
    config: ModelComparisonConfig | None = None,
    *,
    expected_baseline_package_manifest_sha256: str | None = None,
    expected_candidate_package_manifest_sha256: str | None = None,
    baseline_failure_report: FailureAnalysisReport | None = None,
    candidate_failure_report: FailureAnalysisReport | None = None,
    row_index_path: str | Path | None = None,
) -> ModelComparisonReport:
    """Verify both F1-A packages and compare only demonstrably compatible rows.

    An aggregate-only result contains each run's standalone metrics but never
    paired deltas or row-level improvement claims. Pairing is allowed only
    when the entire held-out validation membership and exported identity set
    match exactly.
    """
    analysis_config = config or ModelComparisonConfig()
    baseline = _admit_evidence(
        Path(baseline_package),
        Path(baseline_dataset),
        expected_baseline_package_manifest_sha256,
        analysis_config,
    )
    candidate = _admit_evidence(
        Path(candidate_package),
        Path(candidate_dataset),
        expected_candidate_package_manifest_sha256,
        analysis_config,
    )
    return _compare_admitted(
        baseline,
        candidate,
        analysis_config,
        baseline_failure_report,
        candidate_failure_report,
        Path(row_index_path) if row_index_path is not None else None,
    )


def _admit_evidence(
    package: Path,
    dataset: Path,
    expected_package_sha256: str | None,
    config: ModelComparisonConfig,
) -> _AdmittedEvidence:
    started = time.monotonic()
    try:
        verified = verify_evaluation_evidence(
            package,
            expected_package_manifest_sha256=expected_package_sha256,
        )
    except (EvaluationEvidenceError, OSError, ValueError) as exc:
        raise ModelComparisonError(f"F1-A evidence verification failed: {exc}") from exc
    if verified.status != "available" or verified.manifest is None:
        reason = verified.reason or "F1-A evidence is unsupported"
        raise UnsupportedModelComparisonError(reason)
    manifest = verified.manifest
    if manifest.training_mode not in {"IN_MEMORY", "SAMPLED"}:
        raise UnsupportedModelComparisonError(
            f"training mode {manifest.training_mode} has no supported evidence"
        )
    if manifest.predictions is None:
        raise UnsupportedModelComparisonError("F1-A predictions are unavailable")
    if manifest.predictions.rows > config.max_alignment_rows:
        raise ModelComparisonError("prediction rows exceed configured alignment limit")
    if dataset.is_symlink() or not dataset.is_file():
        raise ModelComparisonError("registered dataset must be a regular file")
    try:
        dataset_rows = int(pq.ParquetFile(dataset, pre_buffer=False).metadata.num_rows)
        if dataset_rows > config.max_source_rows:
            raise ModelComparisonError(
                "registered dataset exceeds the configured membership-scan bound"
            )
        data_sha = dataset_hash(dataset)
        data_schema_sha = schema_hash(parquet_schema(dataset))
    except (OSError, pa.ArrowException, ValueError) as exc:
        raise ModelComparisonError(
            f"registered dataset verification failed: {exc}"
        ) from exc
    if (
        data_sha != manifest.dataset_fingerprint
        or data_schema_sha != manifest.schema_fingerprint
    ):
        raise ModelComparisonError("registered dataset or schema identity mismatch")
    if time.monotonic() - started > config.max_runtime_seconds:
        raise ModelComparisonError(
            "comparison evidence admission exceeded its time limit"
        )
    root = package.resolve(strict=True)
    manifest_path = root / "metadata" / "evaluation-evidence.json"
    plan_path = root / "metadata" / "plan.json"
    split_path = root / "metadata" / "split-provenance.json"
    try:
        plan = _read_json(plan_path)
        split = _read_json(split_path)
        configurations = plan.get("resolved_configurations")
        model_config = (
            configurations.get(manifest.model_name)
            if isinstance(configurations, dict)
            else None
        )
        problem = (
            model_config.get("problem") if isinstance(model_config, dict) else None
        )
        preprocessing = (
            model_config.get("preprocessing")
            if isinstance(model_config, dict)
            else None
        )
        if not isinstance(problem, dict) or not isinstance(preprocessing, dict):
            raise ModelComparisonError(
                "approved target and feature contract are unavailable"
            )
        target = problem.get("target")
        if not isinstance(target, str) or not target:
            raise ModelComparisonError("approved target identity is invalid")
        included_columns = preprocessing.get("included_columns")
        if not isinstance(included_columns, list) or any(
            not isinstance(item, str) for item in included_columns
        ):
            raise ModelComparisonError(
                "approved inference feature allowlist is unavailable"
            )
        excluded_columns = _excluded_plan_names(preprocessing.get("excluded_columns"))
        membership_sha = _validation_membership_sha256(
            root / "metadata" / "split-assignments.bin",
            int(split.get("row_count", -1)),
            manifest.predictions.source_partition_rows,
            deadline=started + config.max_runtime_seconds,
        )
        estimated_bytes = (
            manifest.predictions.rows
            * (1_024 + len(manifest.probability_columns) * 16)
            * 2
        )
        if estimated_bytes > config.memory_bytes:
            raise ModelComparisonError(
                "comparison prediction estimate exceeds configured memory budget"
            )
        table = pq.read_table(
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
        if table.num_rows != manifest.predictions.rows:
            raise ModelComparisonError("verified prediction row count changed")
        package_sha = _sha256(root / "manifest.json")
        evidence_sha = _sha256(manifest_path)
        target_semantics = {
            key: problem.get(key)
            for key in ("target", "task", "classes", "positive_class")
            if key in problem
        }
        classes = problem.get("classes")
        if isinstance(classes, list):
            target_semantics["classes"] = sorted(classes, key=_key)
        feature_contract = {
            "included_columns": preprocessing.get("included_columns"),
            "excluded_columns": preprocessing.get("excluded_columns"),
        }
        split_strategy = {
            key: split.get(key)
            for key in ("strategy", "parameters", "seed", "partition_counts")
            if key in split
        }
        identity = ModelEvidenceIdentity(
            experiment_id=manifest.experiment_id,
            training_run_id=manifest.training_run_id,
            training_job_id=manifest.training_job_id,
            model_name=manifest.model_name,
            estimator_class=manifest.estimator_class or "",
            task=manifest.task,
            dataset_fingerprint=manifest.dataset_fingerprint,
            schema_fingerprint=manifest.schema_fingerprint,
            target_name=target,
            positive_class=problem.get("positive_class"),
            approved_plan_identity=manifest.approved_plan_identity or "",
            approved_plan_sha256=manifest.approved_plan_sha256 or "",
            model_sha256=manifest.model_sha256 or "",
            generated_source_sha256=manifest.generated_source_sha256 or "",
            split_identity=manifest.split_identity or "",
            split_assignments_sha256=manifest.split_assignments_sha256 or "",
            validation_membership_sha256=membership_sha,
            package_manifest_sha256=package_sha,
            evaluation_manifest_sha256=evidence_sha,
            prediction_sha256=manifest.predictions.sha256,
            prediction_rows=manifest.predictions.rows,
            validation_partition_rows=manifest.predictions.source_partition_rows,
            row_identity_scheme=manifest.predictions.row_identity_scheme,
            class_labels=manifest.class_labels,
            probability_class_labels=manifest.probability_class_labels,
            split_strategy_sha256=hashlib.sha256(
                canonical_json_bytes(split_strategy)
            ).hexdigest(),
        )
        return _AdmittedEvidence(
            identity,
            manifest,
            table,
            hashlib.sha256(canonical_json_bytes(target_semantics)).hexdigest(),
            hashlib.sha256(canonical_json_bytes(feature_contract)).hexdigest(),
            dataset_path=dataset.resolve(strict=True),
            inference_features=frozenset(included_columns),
            excluded_features=frozenset(excluded_columns),
        )
    except (OSError, pa.ArrowException, json.JSONDecodeError) as exc:
        raise ModelComparisonError(
            "verified model package metadata is unreadable"
        ) from exc


class UnsupportedModelComparisonError(ModelComparisonError):
    """One or both packages do not provide comparison-supported evidence."""


def _compare_admitted(
    baseline: _AdmittedEvidence,
    candidate: _AdmittedEvidence,
    config: ModelComparisonConfig,
    baseline_failure_report: FailureAnalysisReport | None,
    candidate_failure_report: FailureAnalysisReport | None,
    row_index_path: Path | None = None,
) -> ModelComparisonReport:
    left = baseline.identity
    right = candidate.identity
    reason_codes: list[str] = []
    explanations: list[str] = []
    for condition, code, explanation in (
        (
            left.dataset_fingerprint != right.dataset_fingerprint,
            "dataset_mismatch",
            "The logical registered datasets differ.",
        ),
        (
            left.schema_fingerprint != right.schema_fingerprint,
            "schema_mismatch",
            "The registered source schemas differ.",
        ),
        (
            left.target_name != right.target_name
            or baseline.target_semantics_sha256 != candidate.target_semantics_sha256,
            "target_semantics_mismatch",
            "Target identity or approved target semantics differ.",
        ),
        (left.task != right.task, "task_mismatch", "The fitted task types differ."),
        (
            left.row_identity_scheme != right.row_identity_scheme,
            "row_identity_scheme_mismatch",
            "The evaluation-row identity schemes differ.",
        ),
        (
            left.validation_partition_rows != right.validation_partition_rows
            and left.validation_membership_sha256 == right.validation_membership_sha256,
            "partition_count_mismatch",
            "The recorded validation partition counts disagree.",
        ),
    ):
        if condition:
            reason_codes.append(code)
            explanations.append(explanation)
    if left.task != "regression" and right.task != "regression":
        if {_key(item) for item in left.class_labels} != {
            _key(item) for item in right.class_labels
        }:
            reason_codes.append("class_label_mismatch")
            explanations.append("Verified classification label sets differ.")
    baseline_rows = _rows_by_source(baseline.table)
    candidate_rows = _rows_by_source(candidate.table)
    baseline_by_evaluation_id = {
        str(row["evaluation_row_id"]): row for row in baseline_rows.values()
    }
    candidate_by_evaluation_id = {
        str(row["evaluation_row_id"]): row for row in candidate_rows.values()
    }
    share_row_identity_namespace = (
        left.dataset_fingerprint == right.dataset_fingerprint
        and left.schema_fingerprint == right.schema_fingerprint
        and left.row_identity_scheme == right.row_identity_scheme
        and left.target_name == right.target_name
        and baseline.target_semantics_sha256 == candidate.target_semantics_sha256
        and left.task == right.task
    )
    baseline_evaluation_ids = set(baseline_by_evaluation_id)
    candidate_evaluation_ids = set(candidate_by_evaluation_id)
    matched_evaluation_ids = (
        baseline_evaluation_ids & candidate_evaluation_ids
        if share_row_identity_namespace
        else set()
    )
    matched: set[int] = set()
    if share_row_identity_namespace:
        for evaluation_id in sorted(matched_evaluation_ids):
            baseline_row = baseline_by_evaluation_id[evaluation_id]
            candidate_row = candidate_by_evaluation_id[evaluation_id]
            if baseline_row["source_row_id"] != candidate_row["source_row_id"]:
                reason_codes.append("evaluation_row_identity_mismatch")
                explanations.append(
                    "A stable evaluation-row identity maps to different verified "
                    "source positions."
                )
                break
            matched.add(int(baseline_row["source_row_id"]))
    baseline_only = len(baseline_evaluation_ids - matched_evaluation_ids)
    candidate_only = len(candidate_evaluation_ids - matched_evaluation_ids)
    same_eval_population = (
        left.validation_membership_sha256 == right.validation_membership_sha256
        and left.validation_partition_rows == right.validation_partition_rows
        and baseline_evaluation_ids == candidate_evaluation_ids
        and len(matched) == len(baseline_evaluation_ids)
    )
    if not same_eval_population and not reason_codes:
        if left.validation_membership_sha256 != right.validation_membership_sha256:
            reason_codes.append("validation_membership_differs")
            explanations.append(
                "The verified validation memberships differ; only standalone "
                "aggregates are comparable."
            )
        elif baseline_evaluation_ids != candidate_evaluation_ids:
            reason_codes.append("exported_evaluation_rows_differ")
            explanations.append(
                "The bounded exported row sets differ; unmatched rows were not "
                "silently dropped."
            )
        else:
            reason_codes.append("evaluation_population_differs")
            explanations.append("The compared evaluation populations differ.")
    if share_row_identity_namespace:
        for source_id in sorted(matched):
            if _key(baseline_rows[source_id]["actual"]) != _key(
                candidate_rows[source_id]["actual"]
            ):
                reason_codes.append("ground_truth_mismatch")
                explanations.append(
                    "Ground-truth values differ for a matched verified source row."
                )
                break
    incompatible_codes = {
        "dataset_mismatch",
        "schema_mismatch",
        "target_semantics_mismatch",
        "task_mismatch",
        "row_identity_scheme_mismatch",
        "evaluation_row_identity_mismatch",
        "class_label_mismatch",
        "partition_count_mismatch",
        "ground_truth_mismatch",
    }
    if any(code in incompatible_codes for code in reason_codes):
        outcome: Literal[
            "compatible_paired",
            "compatible_aggregate_only",
            "incompatible",
            "unsupported",
        ] = "incompatible"
    elif same_eval_population:
        outcome = "compatible_paired"
    else:
        outcome = "compatible_aggregate_only"
    if not reason_codes:
        reason_codes.append("exact_validation_population")
        explanations.append(
            "Both packages bind the same dataset, target semantics, task, and "
            "exact held-out rows."
        )
    disclosures = []
    if left.approved_plan_identity != right.approved_plan_identity:
        disclosures.append(
            "Approved plans differ; each immutable plan identity is shown."
        )
    if left.generated_source_sha256 != right.generated_source_sha256:
        disclosures.append("Generated training source differs between the runs.")
    if left.split_strategy_sha256 != right.split_strategy_sha256:
        disclosures.append(
            "Split configurations differ; exact validation membership was "
            "checked separately."
        )
    if left.split_identity != right.split_identity:
        disclosures.append(
            "Split identities differ; pairing was admitted only after exact "
            "verified validation membership and row identities matched."
        )
    if left.split_assignments_sha256 != right.split_assignments_sha256:
        disclosures.append(
            "Split-assignment artifacts differ; pairing uses verified source-row "
            "membership in the validation partition."
        )
    if baseline.feature_contract_sha256 != candidate.feature_contract_sha256:
        disclosures.append("Approved preprocessing or feature contracts differ.")
    if left.model_sha256 == right.model_sha256:
        disclosures.append("Both runs reference identical model artifact bytes.")
    assessment = CompatibilityAssessment(
        outcome=outcome,
        reason_codes=reason_codes,
        explanations=explanations,
        baseline_only_rows=baseline_only,
        candidate_only_rows=candidate_only,
        aligned_rows=len(matched) if outcome == "compatible_paired" else 0,
        disclosures=disclosures,
    )
    config_sha = hashlib.sha256(
        canonical_json_bytes(config.model_dump(mode="json"))
    ).hexdigest()
    paired_rows: list[PairedRow] = []
    alignment_sha: str | None = None
    row_index_sha: str | None = None
    row_index_rows = 0
    aggregate_metrics: dict[str, Any] | None = None
    classification: dict[str, Any] | None = None
    regression: dict[str, Any] | None = None
    segments: dict[str, Any] = {
        "status": "unsupported",
        "reason": "No verified F1-B cohort reports were supplied.",
    }
    limitations = [
        "Observed held-out differences do not establish causal superiority.",
        "Uncertainty intervals do not remove bias when evaluation rows "
        "influenced model selection.",
    ]
    if outcome == "compatible_paired":
        source_ids = sorted(matched)
        alignment_payload = {
            "baseline_evaluation_manifest_sha256": left.evaluation_manifest_sha256,
            "candidate_evaluation_manifest_sha256": right.evaluation_manifest_sha256,
            "dataset_fingerprint": left.dataset_fingerprint,
            "partition": "validation",
            "source_row_ids": source_ids,
        }
        alignment_sha = hashlib.sha256(
            canonical_json_bytes(alignment_payload)
        ).hexdigest()
        aggregate_metrics, classification, regression, paired_rows = _paired_metrics(
            baseline,
            candidate,
            source_ids,
            config,
        )
        segment_memberships: dict[int, list[str]] = {}
        segments, segment_memberships = _compare_segments(
            baseline_failure_report,
            candidate_failure_report,
            baseline,
            candidate,
            source_ids,
            config,
        )
        if segments.get("status") == "available":
            limitations.append(
                "Segments came from F1-B outcome-guided searches. They are "
                "exploratory, not independent confirmation."
            )
        paired_rows = [
            row.model_copy(
                update={"segment_ids": segment_memberships.get(row.source_row_id, [])}
            )
            for row in paired_rows
        ]
        if row_index_path is not None:
            row_index_rows = len(paired_rows)
            row_index_sha = _publish_row_index(row_index_path, paired_rows)
        paired_rows = _bounded_rows(paired_rows, config.max_rows_per_transition)
    elif outcome == "compatible_aggregate_only":
        aggregate_metrics = {
            "baseline": _standalone_metrics(baseline),
            "candidate": _standalone_metrics(candidate),
            "paired_deltas": "unsupported",
        }
        limitations.append(
            "Aggregate-only comparisons use different evaluation rows; paired "
            "improvement, regression, and statistical claims are unavailable."
        )
    else:
        aggregate_metrics = None
        limitations.append(
            "The evidence contracts are incompatible; no metrics were combined."
        )
    payload = {
        "schema_version": 1,
        "version": MODEL_COMPARISON_VERSION,
        "baseline": left.model_dump(mode="json"),
        "candidate": right.model_dump(mode="json"),
        "task": left.task if left.task == right.task else "mixed",
        "compatibility": assessment.model_dump(mode="json"),
        "analysis_config": config.model_dump(mode="json"),
        "analysis_config_sha256": config_sha,
        "alignment_sha256": alignment_sha,
        "row_index_sha256": row_index_sha,
        "row_index_rows": row_index_rows,
        "metric_definitions": (
            _metric_definitions(left.task)
            if left.task == right.task
            else {"comparison": "No cross-task metrics are computed."}
        ),
        "aggregate_metrics": aggregate_metrics,
        "classification": classification,
        "regression": regression,
        "segments": segments,
        "rows": [item.model_dump(mode="json") for item in paired_rows],
        "limitations": limitations,
    }
    report_sha = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
    report_task = left.task if left.task == right.task else "mixed"
    return ModelComparisonReport(
        schema_version=1,
        version=MODEL_COMPARISON_VERSION,
        baseline=left,
        candidate=right,
        task=report_task,
        compatibility=assessment,
        analysis_config=config,
        analysis_config_sha256=config_sha,
        alignment_sha256=alignment_sha,
        row_index_sha256=row_index_sha,
        row_index_rows=row_index_rows,
        metric_definitions=_metric_definitions(left.task)
        if left.task == right.task
        else {"comparison": "No cross-task metrics are computed."},
        aggregate_metrics=aggregate_metrics,
        classification=classification,
        regression=regression,
        segments=segments,
        rows=paired_rows,
        limitations=limitations,
        report_sha256=report_sha,
    )


def _paired_metrics(
    baseline: _AdmittedEvidence,
    candidate: _AdmittedEvidence,
    source_ids: list[int],
    config: ModelComparisonConfig,
) -> tuple[
    dict[str, Any], dict[str, Any] | None, dict[str, Any] | None, list[PairedRow]
]:
    left = _rows_by_source(baseline.table)
    right = _rows_by_source(candidate.table)
    rows: list[PairedRow] = []
    seed_bytes = canonical_json_bytes(
        [
            baseline.identity.prediction_sha256,
            candidate.identity.prediction_sha256,
            config.bootstrap_seed,
        ]
    )
    rng = np.random.default_rng(
        int.from_bytes(hashlib.sha256(seed_bytes).digest()[:8], "big")
    )
    if baseline.manifest.task == "regression":
        actual = np.asarray(
            [_number(left[row]["actual"]) for row in source_ids], dtype=np.float64
        )
        pred_a = np.asarray(
            [_number(left[row]["predicted"]) for row in source_ids], dtype=np.float64
        )
        pred_b = np.asarray(
            [_number(right[row]["predicted"]) for row in source_ids], dtype=np.float64
        )
        _require_finite(actual, pred_a, pred_b)
        abs_a, abs_b = np.abs(pred_a - actual), np.abs(pred_b - actual)
        changes = abs_a - abs_b
        threshold = (
            config.regression_unchanged_atol
            + config.regression_unchanged_rtol * np.maximum(abs_a, abs_b)
        )
        group = np.where(
            changes > threshold,
            "improved",
            np.where(changes < -threshold, "regressed", "unchanged"),
        )
        for index, source_id in enumerate(source_ids):
            rows.append(
                _paired_row(
                    left[source_id],
                    right[source_id],
                    source_id,
                    cast(_Transition, str(group[index])),
                    baseline,
                    candidate,
                    change=float(changes[index]),
                    abs_a=float(abs_a[index]),
                    abs_b=float(abs_b[index]),
                    residual_delta=float(
                        (pred_b[index] - actual[index])
                        - (pred_a[index] - actual[index])
                    ),
                )
            )
        delta_mae = float(abs_b.mean() - abs_a.mean())
        delta_rmse = float(
            np.sqrt(np.mean((pred_b - actual) ** 2))
            - np.sqrt(np.mean((pred_a - actual) ** 2))
        )
        r2_a, r2_b = _r2(actual, pred_a), _r2(actual, pred_b)
        metrics_a = _regression_metrics(actual, pred_a)
        metrics_b = _regression_metrics(actual, pred_b)
        boot = np.empty(config.bootstrap_resamples, dtype=np.float64)
        n = len(actual)
        for index in range(config.bootstrap_resamples):
            sample = rng.integers(0, n, size=n)
            boot[index] = float(abs_a[sample].mean() - abs_b[sample].mean())
        regression = {
            "baseline": metrics_a,
            "candidate": metrics_b,
            "mae_delta_candidate_minus_baseline": delta_mae,
            "rmse_delta_candidate_minus_baseline": delta_rmse,
            "r2_delta_candidate_minus_baseline": r2_b - r2_a
            if r2_a is not None and r2_b is not None
            else None,
            "improvement_sign_convention": (
                "baseline_absolute_error - candidate_absolute_error; positive "
                "means candidate improved"
            ),
            "row_counts": {
                name: int(np.count_nonzero(group == name))
                for name in ("improved", "regressed", "unchanged")
            },
            "improvement_interval_95": [
                float(np.quantile(boot, 0.025)),
                float(np.quantile(boot, 0.975)),
            ],
            "bootstrap": {
                "method": "paired percentile bootstrap over held-out rows",
                "seed": config.bootstrap_seed,
                "resamples": config.bootstrap_resamples,
            },
            "unchanged_threshold": {
                "atol": config.regression_unchanged_atol,
                "rtol": config.regression_unchanged_rtol,
            },
            "largest_improvements": _rank_regression_rows(
                rows, "improved", descending=True, limit=config.max_rows_per_transition
            ),
            "largest_degradations": _rank_regression_rows(
                rows,
                "regressed",
                descending=False,
                limit=config.max_rows_per_transition,
            ),
            "residual_delta_candidate_minus_baseline_quantiles": {
                str(q): float(
                    np.quantile(
                        (pred_b - actual) - (pred_a - actual),
                        q,
                        method="linear",
                    )
                )
                for q in (0.0, 0.5, 0.9, 0.95, 0.99, 1.0)
            },
        }
        return (
            {
                "aligned_rows": n,
                "baseline_metric": "MAE",
                "candidate_metric": "MAE",
                "baseline_mae": metrics_a["mae"],
                "candidate_mae": metrics_b["mae"],
                "mae_delta_candidate_minus_baseline": delta_mae,
                "baseline_rmse": metrics_a["rmse"],
                "candidate_rmse": metrics_b["rmse"],
                "rmse_delta_candidate_minus_baseline": delta_rmse,
                "r2_delta_candidate_minus_baseline": regression[
                    "r2_delta_candidate_minus_baseline"
                ],
                "delta_sign": "candidate - baseline; negative is better",
            },
            None,
            regression,
            rows,
        )
    labels = baseline.manifest.class_labels
    classification_actual = [left[row]["actual"] for row in source_ids]
    classification_pred_a = [left[row]["predicted"] for row in source_ids]
    classification_pred_b = [right[row]["predicted"] for row in source_ids]
    correct_a = np.array(
        [
            _key(y) == _key(p)
            for y, p in zip(classification_actual, classification_pred_a, strict=True)
        ],
        dtype=np.bool_,
    )
    correct_b = np.array(
        [
            _key(y) == _key(p)
            for y, p in zip(classification_actual, classification_pred_b, strict=True)
        ],
        dtype=np.bool_,
    )
    transitions = np.where(
        correct_a & correct_b,
        "both_correct",
        np.where(
            ~correct_a & ~correct_b,
            "both_incorrect",
            np.where(
                correct_a,
                "baseline_correct_candidate_incorrect",
                "baseline_incorrect_candidate_correct",
            ),
        ),
    )
    for index, source_id in enumerate(source_ids):
        rows.append(
            _paired_row(
                left[source_id],
                right[source_id],
                source_id,
                cast(_Transition, str(transitions[index])),
                baseline,
                candidate,
            )
        )
    matrix_a = _confusion(labels, classification_actual, classification_pred_a)
    matrix_b = _confusion(labels, classification_actual, classification_pred_b)
    summary_a, summary_b = (
        _class_metrics(labels, matrix_a),
        _class_metrics(labels, matrix_b),
    )
    b_to_a = int(np.count_nonzero(correct_a & ~correct_b))
    a_to_b = int(np.count_nonzero(~correct_a & correct_b))
    p_value = _exact_mcnemar_p_value(a_to_b, b_to_a + a_to_b)
    boot = np.empty(config.bootstrap_resamples, dtype=np.float64)
    n = len(source_ids)
    for index in range(config.bootstrap_resamples):
        sample = rng.integers(0, n, size=n)
        boot[index] = float(correct_b[sample].mean() - correct_a[sample].mean())

    def rate(matrix: list[list[int]]) -> float:
        total = sum(map(sum, matrix))
        return sum(matrix[i][i] for i in range(len(matrix))) / total

    class_deltas = []
    for label, a, b in zip(labels, summary_a, summary_b, strict=True):
        class_mask = np.asarray(
            [_key(actual) == _key(label) for actual in classification_actual],
            dtype=np.bool_,
        )
        class_transitions = {
            name: int(np.count_nonzero(transitions[class_mask] == name))
            for name in (
                "both_correct",
                "both_incorrect",
                "baseline_correct_candidate_incorrect",
                "baseline_incorrect_candidate_correct",
            )
        }
        class_deltas.append(
            {
                "label": label,
                "baseline": a,
                "candidate": b,
                "precision_delta": _difference(b["precision"], a["precision"]),
                "recall_delta": _difference(b["recall"], a["recall"]),
                "f1_delta": _difference(b["f1"], a["f1"]),
                "paired_correctness_transitions": class_transitions,
            }
        )
    classification = {
        "label_order": labels,
        "baseline_confusion_actual_rows_predicted_columns": matrix_a,
        "candidate_confusion_actual_rows_predicted_columns": matrix_b,
        "class_metrics": class_deltas,
        "paired_correctness_transitions": {
            name: int(np.count_nonzero(transitions == name))
            for name in (
                "both_correct",
                "both_incorrect",
                "baseline_correct_candidate_incorrect",
                "baseline_incorrect_candidate_correct",
            )
        },
        "mcnemar": {
            "baseline_correct_candidate_wrong": b_to_a,
            "baseline_wrong_candidate_correct": a_to_b,
            "exact_two_sided_p_value": p_value,
            "method": "exact binomial test on discordant paired correctness outcomes"
            if p_value is not None
            else "undefined: zero discordant pairs",
        },
        "accuracy_difference_candidate_minus_baseline": rate(matrix_b) - rate(matrix_a),
        "accuracy_difference_interval_95": [
            float(np.quantile(boot, 0.025)),
            float(np.quantile(boot, 0.975)),
        ],
        "interval_method": (
            f"paired percentile bootstrap over {n} aligned held-out rows; "
            f"{config.bootstrap_resamples} resamples"
        ),
    }
    _attach_probability_summaries(classification, baseline, candidate, source_ids)
    aggregate = {
        "aligned_rows": n,
        "baseline_accuracy": rate(matrix_a),
        "candidate_accuracy": rate(matrix_b),
        "accuracy_delta_candidate_minus_baseline": rate(matrix_b) - rate(matrix_a),
        "delta_sign": "candidate - baseline; positive is better",
    }
    return aggregate, classification, None, rows


def _rows_by_source(table: pa.Table) -> dict[int, dict[str, Any]]:
    columns = {name: table[name].to_pylist() for name in table.column_names}
    source_ids = columns["source_row_id"]
    if len(source_ids) != len(set(source_ids)):
        raise ModelComparisonError("duplicate verified source row identities")
    evaluation_ids = columns["evaluation_row_id"]
    if len(evaluation_ids) != len(set(evaluation_ids)):
        raise ModelComparisonError("duplicate verified evaluation row identities")
    result: dict[int, dict[str, Any]] = {}
    for index, source_id in enumerate(source_ids):
        result[int(source_id)] = {
            name: values[index] for name, values in columns.items()
        }
    return result


def _paired_row(
    left: dict[str, Any],
    right: dict[str, Any],
    source_id: int,
    transition: _Transition,
    baseline: _AdmittedEvidence,
    candidate: _AdmittedEvidence,
    *,
    change: float | None = None,
    abs_a: float | None = None,
    abs_b: float | None = None,
    residual_delta: float | None = None,
) -> PairedRow:
    baseline_probabilities = _row_probabilities(left, baseline.manifest)
    candidate_probabilities = _row_probabilities(right, candidate.manifest)
    return PairedRow(
        source_row_id=source_id,
        baseline_evaluation_row_id=left["evaluation_row_id"],
        candidate_evaluation_row_id=right["evaluation_row_id"],
        baseline_evaluation_position=int(left["evaluation_position"]),
        candidate_evaluation_position=int(right["evaluation_position"]),
        actual=left["actual"],
        baseline_prediction=left["predicted"],
        candidate_prediction=right["predicted"],
        transition=transition,
        baseline_probabilities=baseline_probabilities,
        candidate_probabilities=candidate_probabilities,
        baseline_absolute_error=abs_a,
        candidate_absolute_error=abs_b,
        improvement=change,
        residual_delta_candidate_minus_baseline=residual_delta,
    )


def _row_probabilities(
    row: dict[str, Any], manifest: EvaluationEvidenceManifest
) -> list[dict[str, Any]] | None:
    if not manifest.probability_columns:
        return None
    return [
        {"label": label, "probability": _number(row[column])}
        for label, column in zip(
            manifest.probability_class_labels,
            manifest.probability_columns,
            strict=True,
        )
    ]


def _bounded_rows(rows: list[PairedRow], limit: int) -> list[PairedRow]:
    """Retain deterministic per-transition drill-down without copying all rows."""
    transitions = sorted({row.transition for row in rows})
    result: list[PairedRow] = []
    for transition in transitions:
        group = [row for row in rows if row.transition == transition]
        if transition == "improved":
            group.sort(key=lambda row: (-(row.improvement or 0.0), row.source_row_id))
        elif transition == "regressed":
            group.sort(key=lambda row: (row.improvement or 0.0, row.source_row_id))
        else:
            group.sort(key=lambda row: row.source_row_id)
        result.extend(group[:limit])
    return result


def _attach_probability_summaries(
    classification: dict[str, Any],
    baseline: _AdmittedEvidence,
    candidate: _AdmittedEvidence,
    source_ids: list[int],
) -> None:
    for side, evidence in (("baseline", baseline), ("candidate", candidate)):
        if not evidence.manifest.probability_columns:
            classification[f"{side}_probability_analysis"] = {
                "status": "unsupported",
                "reason": (
                    "Verified F1-A evidence contains no model-produced probabilities."
                ),
            }
            continue
        rows = _rows_by_source(evidence.table)
        label_order = evidence.manifest.probability_class_labels
        matrix = np.asarray(
            [
                [
                    float(rows[row][column])
                    for column in evidence.manifest.probability_columns
                ]
                for row in source_ids
            ],
            dtype=np.float64,
        )
        if (
            matrix.shape != (len(source_ids), len(label_order))
            or not np.isfinite(matrix).all()
            or np.any(matrix < 0)
            or np.any(matrix > 1)
            or not np.allclose(matrix.sum(axis=1), 1.0, rtol=0, atol=1e-6)
        ):
            raise ModelComparisonError(
                f"{side} probability evidence violates its verified class contract"
            )
        class_index = {_key(label): index for index, label in enumerate(label_order)}
        predicted_index = np.asarray(
            [class_index[_key(rows[row]["predicted"])] for row in source_ids],
            dtype=np.int64,
        )
        selected_confidence = matrix[np.arange(len(matrix)), predicted_index]
        high_confidence_mistakes = [
            {
                "source_row_id": row,
                "evaluation_row_id": rows[row]["evaluation_row_id"],
                "evaluation_position": int(rows[row]["evaluation_position"]),
                "actual": rows[row]["actual"],
                "predicted": rows[row]["predicted"],
                "predicted_class_confidence": float(selected_confidence[index]),
            }
            for index, row in enumerate(source_ids)
            if selected_confidence[index] >= 0.9
            and _key(rows[row]["predicted"]) != _key(rows[row]["actual"])
        ]
        high_confidence_mistakes.sort(
            key=lambda item: (
                -float(item["predicted_class_confidence"]),
                int(item["source_row_id"]),
            )
        )
        if len(label_order) == 2:
            positive = evidence.identity.positive_class
            if positive is None or _key(positive) not in class_index:
                classification[f"{side}_probability_analysis"] = {
                    "status": "unsupported",
                    "reason": "The approved binary positive class is unavailable.",
                }
                continue
            positive_index = class_index[_key(positive)]
            actual_binary = np.asarray(
                [_key(rows[row]["actual"]) == _key(positive) for row in source_ids],
                dtype=np.float64,
            )
            brier = float(np.mean(np.square(matrix[:, positive_index] - actual_binary)))
            brier_method = f"binary Brier score for positive label {positive!r}"
        else:
            actual_index = {
                _key(label): index for index, label in enumerate(label_order)
            }
            brier = _multiclass_brier(
                matrix,
                [actual_index[_key(rows[row]["actual"])] for row in source_ids],
            )
            brier_method = "multiclass sum-of-squared-probability Brier score"
        classification[f"{side}_probability_analysis"] = {
            "status": "available",
            "class_order": label_order,
            "mean_predicted_class_probability": float(selected_confidence.mean()),
            "brier_score": brier,
            "brier_method": brier_method,
            "high_confidence_errors_at_0_9": int(len(high_confidence_mistakes)),
            "high_confidence_threshold": 0.9,
            "high_confidence_mistakes": high_confidence_mistakes[:50],
            "high_confidence_examples_limit": 50,
            "confidence_source": (
                "Verified model-produced predicted-class probabilities; "
                "summary is descriptive."
            ),
        }


def _multiclass_brier(probabilities: np.ndarray[Any, Any], actual: list[int]) -> float:
    target = np.zeros_like(probabilities)
    target[np.arange(len(actual)), actual] = 1.0
    return float(np.mean(np.sum(np.square(probabilities - target), axis=1)))


def _compare_segments(
    baseline_report: FailureAnalysisReport | None,
    candidate_report: FailureAnalysisReport | None,
    baseline: _AdmittedEvidence,
    candidate: _AdmittedEvidence,
    source_ids: list[int],
    config: ModelComparisonConfig,
) -> tuple[dict[str, Any], dict[int, list[str]]]:
    if baseline_report is None or candidate_report is None:
        return (
            {
                "status": "unsupported",
                "reason": (
                    "Both verified F1-B reports are required for segment comparison."
                ),
            },
            {},
        )
    if not baseline_report.verify_hash() or not candidate_report.verify_hash():
        raise ModelComparisonError("F1-B segment report hash verification failed")
    for report, evidence in (
        (baseline_report, baseline),
        (candidate_report, candidate),
    ):
        identity = evidence.identity
        evidence_identity = report.evidence_identity
        expected = {
            "package_manifest_sha256": identity.package_manifest_sha256,
            "evaluation_manifest_sha256": identity.evaluation_manifest_sha256,
            "prediction_sha256": identity.prediction_sha256,
            "dataset_fingerprint": identity.dataset_fingerprint,
            "schema_fingerprint": identity.schema_fingerprint,
            "approved_plan_identity": identity.approved_plan_identity,
            "approved_plan_sha256": identity.approved_plan_sha256,
            "model_sha256": identity.model_sha256,
            "generated_source_sha256": identity.generated_source_sha256,
            "split_identity": identity.split_identity,
            "split_assignments_sha256": identity.split_assignments_sha256,
            "experiment_id": identity.experiment_id,
            "model_name": identity.model_name,
            "estimator_class": identity.estimator_class,
            "task": identity.task,
        }
        if any(
            getattr(evidence_identity, key) != value for key, value in expected.items()
        ):
            raise ModelComparisonError(
                "F1-B segment report is bound to different comparison evidence"
            )
    left = {
        _dimension_signature(finding): finding
        for finding in baseline_report.cohort_findings
        if finding.metric in {"error_rate", "mean_absolute_error"}
    }
    right = {
        _dimension_signature(finding): finding
        for finding in candidate_report.cohort_findings
        if finding.metric in {"error_rate", "mean_absolute_error"}
    }
    common = sorted(set(left) | set(right))
    candidates: list[tuple[bytes, CohortFinding | None, CohortFinding | None]] = []
    shared_features = (baseline.inference_features & candidate.inference_features) - (
        baseline.excluded_features
        | candidate.excluded_features
        | {baseline.identity.target_name, candidate.identity.target_name}
    )
    supported_kinds = {"numeric_range", "category", "missing", "unseen_category"}
    for signature in common:
        a, b = left.get(signature), right.get(signature)
        finding = a or b
        if finding is None:
            continue
        if not finding.dimensions or any(
            item.kind not in supported_kinds or item.feature not in shared_features
            for item in finding.dimensions
        ):
            return (
                {
                    "status": "unsupported",
                    "reason": (
                        "A shared F1-B segment dimension is not an inference-time "
                        "feature approved by both immutable plans."
                    ),
                },
                {},
            )
        if a is not None and b is not None and a.cohort_rows != b.cohort_rows:
            raise ModelComparisonError(
                "matching F1-B segment definitions have inconsistent support"
            )
        candidates.append((signature, a, b))
    candidates = candidates[: config.max_segment_findings]
    if (
        len(
            {
                dimension.feature
                for _, baseline_finding, candidate_finding in candidates
                for finding in (baseline_finding or candidate_finding,)
                if finding is not None
                for dimension in finding.dimensions
            }
        )
        > config.max_segment_features
    ):
        raise ModelComparisonError(
            "verified segment dimensions exceed the configured feature bound"
        )
    if not candidates:
        return (
            {
                "status": "available",
                "matching_segment_count": 0,
                "items": [],
                "limit": config.max_segment_findings,
            },
            {},
        )
    if baseline.dataset_path is None or candidate.dataset_path is None:
        return (
            {
                "status": "unsupported",
                "reason": (
                    "Raw registered dataset access is required for paired segments."
                ),
            },
            {},
        )
    # Each registered path was independently fingerprint-verified during
    # admission. Scanning the baseline copy is safe because the content hashes
    # and schemas must match exactly.
    feature_names = sorted(
        {
            dimension.feature
            for _, baseline_finding, candidate_finding in candidates
            for finding in (baseline_finding or candidate_finding,)
            if finding is not None
            for dimension in finding.dimensions
        }
    )
    source_index = {source_id: index for index, source_id in enumerate(source_ids)}
    membership = np.zeros((len(candidates), len(source_ids)), dtype=np.bool_)
    parquet = pq.ParquetFile(baseline.dataset_path, pre_buffer=False)
    row_offset = 0
    found = 0
    deadline = time.monotonic() + config.max_runtime_seconds
    for batch in parquet.iter_batches(columns=feature_names, batch_size=4_096):
        if time.monotonic() > deadline:
            raise ModelComparisonError("segment scan exceeded its time limit")
        feature_values = batch.to_pydict()
        for local_offset in range(batch.num_rows):
            source_id = row_offset + local_offset
            paired_index = source_index.get(source_id)
            if paired_index is None:
                continue
            found += 1
            for segment_index, (_, baseline_finding, candidate_finding) in enumerate(
                candidates
            ):
                finding = baseline_finding or candidate_finding
                if finding is None:
                    continue
                membership[segment_index, paired_index] = all(
                    _dimension_matches(
                        feature_values[dimension.feature][local_offset], dimension
                    )
                    for dimension in finding.dimensions
                )
        row_offset += batch.num_rows
    if found != len(source_ids):
        raise ModelComparisonError(
            "one or more paired source positions are absent from the verified dataset"
        )

    baseline_rows = _rows_by_source(baseline.table)
    candidate_rows = _rows_by_source(candidate.table)
    segments = []
    segment_ids: list[str] = []
    for segment_index, (signature, a, b) in enumerate(candidates):
        finding = a or b
        if finding is None:
            continue
        segment_id = hashlib.sha256(signature).hexdigest()
        segment_ids.append(segment_id)
        selected = membership[segment_index]
        support = int(np.count_nonzero(selected))
        if (a is not None and support != a.cohort_rows) or (
            b is not None and support != b.cohort_rows
        ):
            raise ModelComparisonError(
                "F1-B cohort support does not reconcile to paired raw source rows"
            )
        complement = ~selected
        if finding.metric == "error_rate":
            loss_a = np.asarray(
                [
                    _key(baseline_rows[source_id]["actual"])
                    != _key(baseline_rows[source_id]["predicted"])
                    for source_id in source_ids
                ],
                dtype=np.float64,
            )
            loss_b = np.asarray(
                [
                    _key(candidate_rows[source_id]["actual"])
                    != _key(candidate_rows[source_id]["predicted"])
                    for source_id in source_ids
                ],
                dtype=np.float64,
            )
            improved = int(np.count_nonzero(selected & (loss_b < loss_a)))
            regressed = int(np.count_nonzero(selected & (loss_b > loss_a)))
        else:
            loss_a = np.asarray(
                [
                    abs(
                        _number(baseline_rows[source_id]["predicted"])
                        - _number(baseline_rows[source_id]["actual"])
                    )
                    for source_id in source_ids
                ],
                dtype=np.float64,
            )
            loss_b = np.asarray(
                [
                    abs(
                        _number(candidate_rows[source_id]["predicted"])
                        - _number(candidate_rows[source_id]["actual"])
                    )
                    for source_id in source_ids
                ],
                dtype=np.float64,
            )
            improvement = loss_a - loss_b
            tolerance = (
                config.regression_unchanged_atol
                + config.regression_unchanged_rtol * np.maximum(loss_a, loss_b)
            )
            improved = int(np.count_nonzero(selected & (improvement > tolerance)))
            regressed = int(np.count_nonzero(selected & (improvement < -tolerance)))
        delta = loss_b - loss_a
        uncertainty: dict[str, Any]
        selected_delta = delta[selected]
        if support < 20:
            uncertainty = {
                "status": "unsupported",
                "reason": "Paired interval requires at least 20 segment rows.",
                "method": "paired percentile bootstrap",
            }
        else:
            rng = np.random.default_rng(config.bootstrap_seed + segment_index)
            bootstrap = np.empty(config.bootstrap_resamples, dtype=np.float64)
            for resample_index in range(config.bootstrap_resamples):
                sample = rng.integers(0, support, size=support)
                bootstrap[resample_index] = float(selected_delta[sample].mean())
            uncertainty = {
                "status": "available",
                "confidence_level": 0.95,
                "interval": [
                    float(np.quantile(bootstrap, 0.025)),
                    float(np.quantile(bootstrap, 0.975)),
                ],
                "method": (
                    "paired percentile bootstrap of candidate-minus-baseline "
                    "per-row loss"
                ),
                "seed": config.bootstrap_seed + segment_index,
                "resamples": config.bootstrap_resamples,
            }
        complement_rows = int(np.count_nonzero(complement))
        overall_a = float(loss_a.mean())
        overall_b = float(loss_b.mean())
        metric_a = float(loss_a[selected].mean())
        metric_b = float(loss_b[selected].mean())
        segments.append(
            {
                "segment_id": segment_id,
                "dimensions": [
                    item.model_dump(mode="json") for item in finding.dimensions
                ],
                "metric": finding.metric,
                "support": support,
                "evaluation_fraction": support / len(source_ids),
                "complement_support": complement_rows,
                "baseline": metric_a,
                "candidate": metric_b,
                "delta_candidate_minus_baseline": metric_b - metric_a,
                "baseline_complement": float(loss_a[complement].mean())
                if complement_rows
                else None,
                "candidate_complement": float(loss_b[complement].mean())
                if complement_rows
                else None,
                "overall_comparison": {
                    "baseline": overall_a,
                    "candidate": overall_b,
                    "delta_candidate_minus_baseline": overall_b - overall_a,
                },
                "paired_row_counts": {
                    "improved": improved,
                    "regressed": regressed,
                    "unchanged": support - improved - regressed,
                },
                "paired_loss_difference_mean_candidate_minus_baseline": float(
                    selected_delta.mean()
                ),
                "paired_uncertainty": uncertainty,
                "baseline_interval_95": (
                    a.performance_interval_95 if a is not None else None
                ),
                "candidate_interval_95": (
                    b.performance_interval_95 if b is not None else None
                ),
                "discovered_by": [
                    name
                    for name, item in (("baseline", a), ("candidate", b))
                    if item is not None
                ],
                "exploratory": True,
                "selection_disclosure": (
                    "Selected by separate F1-B evaluation-outcome searches; "
                    "exploratory association, not independent confirmation or "
                    "causation."
                ),
            }
        )
    row_memberships = {
        source_id: sorted(
            segment_ids[segment_index]
            for segment_index in range(len(segment_ids))
            if membership[segment_index, paired_index]
        )
        for paired_index, source_id in enumerate(source_ids)
    }
    return (
        {
            "status": "available",
            "matching_segment_count": len(segments),
            "items": segments,
            "limit": config.max_segment_findings,
        },
        row_memberships,
    )


def _dimension_matches(value: Any, dimension: CohortDimension) -> bool:
    if dimension.kind == "missing":
        return value is None or (isinstance(value, float) and math.isnan(value))
    if dimension.kind in {"category", "unseen_category"}:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return False
        return _key(value) == _key(dimension.value)
    if dimension.kind != "numeric_range" or isinstance(value, bool):
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(number):
        return False
    if dimension.lower is not None and number < dimension.lower:
        return False
    if dimension.upper is not None and (
        number > dimension.upper
        or (number == dimension.upper and not dimension.upper_inclusive)
    ):
        return False
    return True


def _excluded_plan_names(value: Any) -> set[str]:
    if value is None:
        return set()
    if not isinstance(value, list):
        raise ModelComparisonError("approved excluded-feature list is invalid")
    names: set[str] = set()
    for item in value:
        if isinstance(item, str):
            names.add(item)
        elif isinstance(item, dict) and isinstance(item.get("name"), str):
            names.add(item["name"])
        else:
            raise ModelComparisonError("approved excluded-feature entry is invalid")
    return names


def _dimension_signature(finding: CohortFinding) -> bytes:
    return canonical_json_bytes(
        {
            "dimensions": [item.model_dump(mode="json") for item in finding.dimensions],
            "metric": finding.metric,
        }
    )


def _standalone_metrics(evidence: _AdmittedEvidence) -> dict[str, Any]:
    rows = _rows_by_source(evidence.table)
    if evidence.manifest.task == "regression":
        actual = np.asarray(
            [_number(row["actual"]) for row in rows.values()], dtype=np.float64
        )
        predicted = np.asarray(
            [_number(row["predicted"]) for row in rows.values()], dtype=np.float64
        )
        _require_finite(actual, predicted)
        return _regression_metrics(actual, predicted)
    correct = sum(
        _key(row["actual"]) == _key(row["predicted"]) for row in rows.values()
    )
    classification_actual = [row["actual"] for row in rows.values()]
    classification_predicted = [row["predicted"] for row in rows.values()]
    matrix = _confusion(
        evidence.manifest.class_labels,
        classification_actual,
        classification_predicted,
    )
    return {
        "evaluation_rows": len(rows),
        "accuracy": correct / len(rows),
        "errors": len(rows) - correct,
        "label_order": evidence.manifest.class_labels,
        "confusion_actual_rows_predicted_columns": matrix,
        "class_metrics": _class_metrics(evidence.manifest.class_labels, matrix),
    }


def _regression_metrics(
    actual: np.ndarray[Any, Any], predicted: np.ndarray[Any, Any]
) -> dict[str, Any]:
    residual = predicted - actual
    absolute = np.abs(residual)
    return {
        "evaluation_rows": len(actual),
        "mae": float(absolute.mean()),
        "rmse": float(np.sqrt(np.mean(residual**2))),
        "r2": _r2(actual, predicted),
        "residual_bias_predicted_minus_actual": float(residual.mean()),
        "residual_quantiles": {
            str(q): float(np.quantile(residual, q, method="linear"))
            for q in (0.0, 0.5, 0.9, 0.95, 0.99, 1.0)
        },
        "absolute_error_quantiles": {
            str(q): float(np.quantile(absolute, q, method="linear"))
            for q in (0.0, 0.5, 0.9, 0.95, 0.99, 1.0)
        },
    }


def _r2(actual: np.ndarray[Any, Any], predicted: np.ndarray[Any, Any]) -> float | None:
    total = float(np.sum((actual - actual.mean()) ** 2))
    if total == 0.0:
        return None
    return float(1.0 - np.sum((actual - predicted) ** 2) / total)


def _confusion(
    labels: list[Any], actual: list[Any], predicted: list[Any]
) -> list[list[int]]:
    index = {_key(label): i for i, label in enumerate(labels)}
    matrix = [[0 for _ in labels] for _ in labels]
    for y, p in zip(actual, predicted, strict=True):
        if _key(y) not in index or _key(p) not in index:
            raise ModelComparisonError(
                "prediction label is outside the verified class mapping"
            )
        matrix[index[_key(y)]][index[_key(p)]] += 1
    return matrix


def _class_metrics(labels: list[Any], matrix: list[list[int]]) -> list[dict[str, Any]]:
    result = []
    for index, label in enumerate(labels):
        support = sum(matrix[index])
        predicted = sum(row[index] for row in matrix)
        tp = matrix[index][index]
        precision = tp / predicted if predicted else None
        recall = tp / support if support else None
        f1 = (
            (2 * precision * recall / (precision + recall))
            if precision is not None and recall is not None and precision + recall > 0
            else (0.0 if precision is not None and recall is not None else None)
        )
        result.append(
            {
                "label": label,
                "support": support,
                "precision": precision,
                "recall": recall,
                "f1": f1,
            }
        )
    return result


def _exact_mcnemar_p_value(candidate_wins: int, discordant_pairs: int) -> float | None:
    """Two-sided exact binomial p-value for McNemar discordant counts."""
    if discordant_pairs == 0:
        return None
    observed_tail = min(candidate_wins, discordant_pairs - candidate_wins)
    log_factorial_n = math.lgamma(discordant_pairs + 1)
    log_half = -discordant_pairs * math.log(2.0)
    observed_log_probability = (
        log_factorial_n
        - math.lgamma(observed_tail + 1)
        - math.lgamma(discordant_pairs - observed_tail + 1)
        + log_half
    )
    probability = 0.0
    for successes in range(discordant_pairs + 1):
        log_probability = (
            log_factorial_n
            - math.lgamma(successes + 1)
            - math.lgamma(discordant_pairs - successes + 1)
            + log_half
        )
        if log_probability <= observed_log_probability + 1e-12:
            probability += math.exp(log_probability)
    return min(1.0, probability)


def _rank_regression_rows(
    rows: list[PairedRow], transition: str, *, descending: bool, limit: int
) -> list[dict[str, Any]]:
    candidates = [row for row in rows if row.transition == transition]
    candidates.sort(
        key=lambda row: (
            -(row.improvement or 0.0) if descending else (row.improvement or 0.0),
            row.source_row_id,
        )
    )
    return [row.model_dump(mode="json") for row in candidates[:limit]]


def _publish_row_index(path: Path, rows: list[PairedRow]) -> str:
    """Atomically publish the bounded, feature-free full paired-row index."""
    destination = path.absolute()
    if destination.exists() or destination.is_symlink():
        raise ModelComparisonError("comparison row index already exists")
    if not destination.parent.is_dir():
        raise ModelComparisonError("comparison row index directory is unavailable")
    temporary: str | None = None
    digest = hashlib.sha256()
    total_bytes = 0
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=destination.parent,
            prefix=".comparison-rows-",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = stream.name
            for row in rows:
                line = canonical_json_bytes(row.model_dump(mode="json")) + b"\n"
                if len(line) > _MAX_ROW_INDEX_LINE_BYTES:
                    raise ModelComparisonError(
                        "comparison row index entry exceeds its size limit"
                    )
                total_bytes += len(line)
                if total_bytes > _MAX_ROW_INDEX_BYTES:
                    raise ModelComparisonError(
                        "comparison row index exceeds its size limit"
                    )
                stream.write(line)
                digest.update(line)
            stream.flush()
            os.fsync(stream.fileno())
        publish_file_no_replace(temporary, destination)
        Path(temporary).unlink(missing_ok=True)
        temporary = None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
    return digest.hexdigest()


def _rows_for_probability(rows: list[PairedRow], side: str) -> None:
    # Kept as a seam for the bounded row endpoint; report rows never contain
    # source feature values and probabilities remain optional evidence.
    return None


def _validation_membership_sha256(
    path: Path,
    expected_rows: int,
    expected_validation: int,
    *,
    deadline: float,
) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            header = stream.read(_SPLIT_HEADER.size)
            if len(header) != _SPLIT_HEADER.size:
                raise ModelComparisonError("split-assignment header is truncated")
            magic, rows = _SPLIT_HEADER.unpack(header)
            if magic != _SPLIT_MAGIC or rows != expected_rows:
                raise ModelComparisonError(
                    "split-assignment header does not match verified provenance"
                )
            count = 0
            while chunk := stream.read(1024 * 1024):
                if time.monotonic() > deadline:
                    raise ModelComparisonError(
                        "comparison split alignment exceeded its time limit"
                    )
                membership = bytes(1 if code == 2 else 0 for code in chunk)
                count += membership.count(1)
                digest.update(membership)
            if (
                count != expected_validation
                or path.stat().st_size != _SPLIT_HEADER.size + expected_rows
            ):
                raise ModelComparisonError(
                    "split-assignment validation membership is inconsistent"
                )
    except OSError as exc:
        raise ModelComparisonError("split-assignment artifact is unavailable") from exc
    return digest.hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ModelComparisonError(f"{path.name} must contain a JSON object")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _key(value: Any) -> bytes:
    return canonical_json_bytes(value)


def _number(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ModelComparisonError(
            "regression evidence contains non-numeric values"
        ) from exc
    if not math.isfinite(number):
        raise ModelComparisonError("prediction evidence contains non-finite values")
    return number


def _require_finite(*arrays: np.ndarray[Any, Any]) -> None:
    if any(not np.isfinite(value).all() for value in arrays):
        raise ModelComparisonError("prediction evidence contains non-finite values")


def _difference(candidate: float | None, baseline: float | None) -> float | None:
    return (
        candidate - baseline if candidate is not None and baseline is not None else None
    )


def _metric_definitions(task: str) -> dict[str, str]:
    if task == "regression":
        return {
            "mae_delta_candidate_minus_baseline": (
                "Candidate MAE minus baseline MAE; negative is better."
            ),
            "rmse_delta_candidate_minus_baseline": (
                "Candidate RMSE minus baseline RMSE; negative is better."
            ),
            "improvement": (
                "Baseline absolute error minus candidate absolute error; "
                "positive is better."
            ),
        }
    return {
        "accuracy_delta_candidate_minus_baseline": (
            "Candidate accuracy minus baseline accuracy; positive is better."
        ),
        "per_class_deltas": (
            "Candidate metric minus baseline metric, using verified label "
            "identities rather than array position."
        ),
    }


__all__ = [
    "CompatibilityAssessment",
    "ModelComparisonConfig",
    "ModelComparisonError",
    "ModelComparisonReport",
    "UnsupportedModelComparisonError",
    "compare_verified_models",
]

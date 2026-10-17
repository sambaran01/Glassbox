"""Analysis-only, resource-bounded Parquet leakage scanner."""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.leakage.contamination import audit_cross_partition
from glassbox.leakage.identity import (
    Candidate,
    PrecisionLimit,
    discover_candidates,
    identity_findings,
    verify_candidates,
)
from glassbox.leakage.models import LeakageFinding, ScanLimits
from glassbox.leakage.pipeline import VerifiedPipelineEvidence, audit_pipeline
from glassbox.leakage.scan_models import (
    CheckStatus,
    DetectorCoverage,
    LeakageScanResult,
    PartitionAssignment,
    PipelineEvidence,
)
from glassbox.leakage.temporal import audit_temporal_split


def _sample(
    path: Path, columns: list[str], rows: int, cap: int, deadline: float
) -> tuple[dict[str, list[Any]], bool]:
    """Deterministic spaced sample, projected and retained under the byte cap."""
    data: dict[str, list[Any]] = {name: [] for name in columns}
    if rows == 0:
        return data, True
    selected = min(rows, cap)
    wanted = set(np.linspace(0, rows - 1, selected, dtype=np.int64).tolist())
    offset = 0
    complete = True
    for batch in pq.ParquetFile(path, pre_buffer=False).iter_batches(
        batch_size=4096, columns=columns, use_threads=False
    ):
        if time.monotonic() >= deadline:
            complete = False
            break
        indices = [index for index in range(batch.num_rows) if offset + index in wanted]
        if indices:
            selected_batch = batch.take(pa.array(indices, type=pa.int32()))
            for index, name in enumerate(columns):
                data[name].extend(selected_batch.column(index).to_pylist())
        offset += batch.num_rows
    return data, complete


def _advisory_findings(
    sample: dict[str, list[Any]],
    *,
    target: str,
    task: str,
    dataset_fingerprint: str,
    schema_fingerprint: str,
    schema: pa.Schema,
    excluded: set[str],
    split: PartitionAssignment | None,
    sample_ordinals: list[int],
) -> list[LeakageFinding]:
    findings: list[LeakageFinding] = []
    sample_size = len(sample[target])
    if sample_size < 20:
        return findings
    train_mask = np.ones(sample_size, dtype=bool)
    if split is not None:
        train_mask = np.array(
            [split.labels[index] == "train" for index in sample_ordinals]
        )
    train_rows = int(train_mask.sum())
    if train_rows < 20:
        return findings
    target_values = sample[target]
    for name in sample:
        if name == target:
            continue
        values = sample[name]
        valid = [
            (values[i], target_values[i])
            for i in range(sample_size)
            if train_mask[i] and values[i] is not None and target_values[i] is not None
        ]
        if len(valid) < 20:
            continue
        typed = schema.field(name).type
        distinct = len({str(value) for value, _ in valid})
        unique_ratio = distinct / len(valid)
        if unique_ratio >= 0.98:
            numeric = []
            for value, _ in valid:
                try:
                    numeric.append(float(value))
                except (TypeError, ValueError):
                    numeric = []
                    break
            sequential = len(numeric) > 1 and all(
                numeric[i + 1] - numeric[i] == 1 for i in range(len(numeric) - 1)
            )
            id_like_name = name.casefold() in {
                "id",
                "index",
                "instant",
            } or name.casefold().endswith("_id")
            if sequential or id_like_name or pa.types.is_string(typed):
                findings.append(
                    LeakageFinding.create(
                        dataset_fingerprint=dataset_fingerprint,
                        schema_fingerprint=schema_fingerprint,
                        target=target,
                        task=task,
                        detector="identifier_shortcut",
                        detector_version="1",
                        status="requires_domain_review",
                        severity="medium",
                        columns=(name,),
                        evidence={
                            "distinct_values": distinct,
                            "non_null_rows": len(valid),
                            "uniqueness_ratio": unique_ratio,
                            "sequential_in_sample": sequential,
                            "active_predictor": name not in excluded,
                        },
                        sampling_strategy="deterministic_spaced_training_rows",
                        sample_size=train_rows,
                        verification_scope="bounded_sample",
                        rows_checked=len(valid),
                        limitations=(
                            "Uniqueness does not establish leakage or deployment "
                            "availability.",
                        ),
                        explanation=(
                            "This high-cardinality feature may allow memorization; "
                            "review whether values recur at prediction time."
                        ),
                        suggested_actions=("review_identifier_semantics",),
                    )
                )
        if (
            pa.types.is_timestamp(typed)
            or pa.types.is_date(typed)
            or any(
                token in name.casefold()
                for token in ("duration", "completed", "result", "outcome")
            )
        ):
            findings.append(
                LeakageFinding.create(
                    dataset_fingerprint=dataset_fingerprint,
                    schema_fingerprint=schema_fingerprint,
                    target=target,
                    task=task,
                    detector="temporal_availability",
                    detector_version="1",
                    status="requires_domain_review",
                    severity="medium",
                    columns=(name,),
                    evidence={
                        "logical_type": str(typed),
                        "name_heuristic": name,
                        "active_predictor": name not in excluded,
                    },
                    sampling_strategy="schema_metadata",
                    sample_size=sample_size,
                    verification_scope="metadata_only",
                    rows_checked=0,
                    limitations=(
                        "Column names and types do not establish the prediction "
                        "moment.",
                    ),
                    explanation=(
                        "Confirm this feature is observed before the outcome "
                        "at the intended prediction moment."
                    ),
                    suggested_actions=("review_prediction_time_availability",),
                )
            )
        if name in excluded or (task != "regression" and unique_ratio > 0.2):
            continue
        if task == "regression":
            try:
                x = np.array([float(a) for a, _ in valid], dtype=float)
                y = np.array([float(b) for _, b in valid], dtype=float)
            except (TypeError, ValueError):
                continue
            finite = np.isfinite(x) & np.isfinite(y)
            if finite.sum() < 20 or np.std(x[finite]) == 0 or np.std(y[finite]) == 0:
                continue
            correlation = float(np.corrcoef(x[finite], y[finite])[0, 1])
            if not math.isfinite(correlation) or abs(correlation) < 0.98:
                continue
            evidence = {
                "pearson_r": correlation,
                "eligible_train_sample_rows": int(finite.sum()),
                "threshold": 0.98,
            }
        else:
            counts: dict[str, dict[str, int]] = {}
            for value, label in valid:
                cell = counts.setdefault(str(value), {})
                key = str(label)
                cell[key] = cell.get(key, 0) + 1
            supported = [cell for cell in counts.values() if sum(cell.values()) >= 5]
            coverage = sum(sum(cell.values()) for cell in supported)
            if coverage < 20 or coverage / len(valid) < 0.8:
                continue
            purity = sum(max(cell.values()) for cell in supported) / coverage
            if purity < 0.98:
                continue
            evidence = {
                "supported_categories": len(supported),
                "minimum_category_support": 5,
                "covered_rows": coverage,
                "category_purity": purity,
                "threshold": 0.98,
            }
        findings.append(
            LeakageFinding.create(
                dataset_fingerprint=dataset_fingerprint,
                schema_fingerprint=schema_fingerprint,
                target=target,
                task=task,
                detector="suspicious_proxy",
                detector_version="1",
                status="strongly_suspected",
                severity="medium",
                columns=(name,),
                evidence=evidence,
                sampling_strategy="deterministic_spaced_training_rows",
                sample_size=train_rows,
                verification_scope="bounded_sample",
                rows_checked=len(valid),
                limitations=(
                    "Association does not prove target derivation or leakage.",
                ),
                explanation=(
                    "This feature has a strong target association in the training "
                    "sample; review its provenance and availability."
                ),
                suggested_actions=("review_feature_provenance",),
            )
        )
    return findings


def scan_leakage(
    dataset: Path,
    *,
    target: str,
    task: str,
    dataset_fingerprint: str,
    schema_fingerprint: str,
    split: PartitionAssignment | None = None,
    excluded_predictors: tuple[str, ...] = (),
    limits: ScanLimits | None = None,
    pipeline_evidence: PipelineEvidence | VerifiedPipelineEvidence | None = None,
) -> LeakageScanResult:
    """Analyze registered Parquet data without changing data, splits, or plans."""
    chosen = limits or ScanLimits()
    started = time.monotonic()
    deadline = started + chosen.time_seconds
    parquet = pq.ParquetFile(dataset, pre_buffer=False)
    schema = parquet.schema_arrow
    names = schema.names
    if target not in names or len(set(names)) != len(names):
        raise ValueError("target must occur exactly once in the Parquet schema")
    if schema_hash(parquet_schema(dataset)) != schema_fingerprint:
        raise ValueError("schema fingerprint does not match the dataset")
    fingerprint_memory_estimate = len(names) * 65_536 * 128
    if fingerprint_memory_estimate > chosen.memory_bytes // 2:
        return LeakageScanResult(
            dataset_fingerprint=dataset_fingerprint,
            schema_fingerprint=schema_fingerprint,
            target=target,
            task=task,
            split_identity=split.split_identity if split else None,
            limits=chosen,
            findings=(),
            coverage=tuple(
                DetectorCoverage(
                    detector=name,
                    detector_version="1",
                    status=CheckStatus.INCOMPLETE,
                    rows_examined=0,
                    columns_examined=0,
                    reason="schema-wide fingerprint pass exceeds memory admission",
                )
                for name in (
                    "target_arithmetic_identity",
                    "suspicious_proxy",
                    "identifier_shortcut",
                    "temporal_availability",
                    "cross_partition_contamination",
                    "pipeline_audit",
                )
            ),
            measurements={
                "dataset_rows": parquet.metadata.num_rows,
                "fingerprint_verified": False,
                "fingerprint_memory_estimate_bytes": fingerprint_memory_estimate,
            },
        )
    if dataset_hash(dataset) != dataset_fingerprint:
        raise ValueError("dataset fingerprint does not match Parquet content")
    if task not in {
        "regression",
        "binary_classification",
        "multiclass_classification",
        "classification",
    }:
        raise ValueError("unsupported task")
    rows = parquet.metadata.num_rows
    if split is not None and len(split.labels) != rows:
        raise ValueError("persisted partition assignment length differs from dataset")
    excluded = set(excluded_predictors)
    if target in excluded or excluded - set(names):
        raise ValueError("excluded predictors must be known non-target columns")
    columns = [name for name in names if name != target and name not in excluded]
    selected = columns[: chosen.max_columns]
    sample_cap = min(
        chosen.sample_rows, max(1, chosen.memory_bytes // (max(len(selected), 1) * 128))
    )
    sample, complete_sample = _sample(
        dataset, [target, *selected], rows, sample_cap, deadline
    )
    sample_size = len(sample[target])
    ordinals = (
        np.linspace(0, rows - 1, min(rows, sample_cap), dtype=np.int64).tolist()
        if rows
        else []
    )
    ordinals = ordinals[:sample_size]
    findings: list[LeakageFinding] = []
    coverage: list[DetectorCoverage] = []
    candidates: list[Candidate] = []
    pairs = 0
    if complete_sample and sample_size >= 3:
        try:
            candidates, pairs = discover_candidates(sample, target, limits=chosen)
            verify_limit = min(len(candidates), chosen.max_findings)
            verified, checked, complete_verify = verify_candidates(
                str(dataset),
                candidates[:verify_limit],
                target,
                limits=chosen,
                deadline=deadline,
            )
        except PrecisionLimit:
            coverage.append(
                DetectorCoverage(
                    detector="target_arithmetic_identity",
                    detector_version="1",
                    status=CheckStatus.INCOMPLETE,
                    rows_examined=0,
                    columns_examined=len(selected),
                    reason="integer values exceed exact float64 screening range",
                )
            )
        except Exception as exc:
            coverage.append(
                DetectorCoverage(
                    detector="target_arithmetic_identity",
                    detector_version="1",
                    status=CheckStatus.FAILED,
                    rows_examined=0,
                    columns_examined=len(selected),
                    reason=f"identity detector failed: {type(exc).__name__}",
                )
            )
        else:
            findings.extend(
                identity_findings(
                    candidates[:verify_limit],
                    verified,
                    target=target,
                    task=task,
                    dataset_fingerprint=dataset_fingerprint,
                    schema_fingerprint=schema_fingerprint,
                    sample_size=sample_size,
                    complete=complete_verify,
                    limits=chosen,
                )
            )
            incomplete = (
                not complete_verify
                or len(candidates) > verify_limit
                or len(columns) > len(selected)
                or (
                    chosen.max_pairs > 0
                    and pairs >= chosen.max_pairs
                    and len(selected) * (len(selected) - 1) // 2 > chosen.max_pairs
                )
                or (chosen.max_pairs == 0 and len(selected) > 1)
            )
            coverage.append(
                DetectorCoverage(
                    detector="target_arithmetic_identity",
                    detector_version="1",
                    status=CheckStatus.INCOMPLETE
                    if incomplete
                    else CheckStatus.FINDINGS
                    if any(f.detector == "target_arithmetic_identity" for f in findings)
                    else CheckStatus.PASSED,
                    rows_examined=checked,
                    columns_examined=len(selected),
                    candidates_examined=len(candidates),
                    reason="candidate, column, or time cap prevented verification"
                    if incomplete
                    else None,
                    measurements={"candidate_pairs": pairs, "sample_rows": sample_size},
                )
            )
    else:
        coverage.append(
            DetectorCoverage(
                detector="target_arithmetic_identity",
                detector_version="1",
                status=CheckStatus.INCOMPLETE,
                rows_examined=sample_size,
                columns_examined=len(selected),
                reason="sample incomplete or too small",
            )
        )
    if complete_sample:
        advisory_failure: str | None
        try:
            advisory = _advisory_findings(
                sample,
                target=target,
                task=task,
                dataset_fingerprint=dataset_fingerprint,
                schema_fingerprint=schema_fingerprint,
                schema=schema,
                excluded=excluded,
                split=split,
                sample_ordinals=ordinals,
            )
        except Exception as exc:
            advisory = []
            advisory_failure = type(exc).__name__
        else:
            advisory_failure = None
        for detector in (
            "suspicious_proxy",
            "identifier_shortcut",
            "temporal_availability",
        ):
            subset = [item for item in advisory if item.detector == detector]
            findings.extend(subset)
            coverage.append(
                DetectorCoverage(
                    detector=detector,
                    detector_version="1",
                    status=CheckStatus.FAILED
                    if advisory_failure
                    else CheckStatus.INCOMPLETE
                    if len(columns) > len(selected)
                    else CheckStatus.FINDINGS
                    if subset
                    else CheckStatus.PASSED,
                    rows_examined=sample_size,
                    columns_examined=len(selected),
                    reason=(
                        f"advisory detector failed: {advisory_failure}"
                        if advisory_failure
                        else "column cap excluded some predictors"
                        if len(columns) > len(selected)
                        else None
                    ),
                )
            )
    else:
        for detector in (
            "suspicious_proxy",
            "identifier_shortcut",
            "temporal_availability",
        ):
            coverage.append(
                DetectorCoverage(
                    detector=detector,
                    detector_version="1",
                    status=CheckStatus.INCOMPLETE,
                    rows_examined=sample_size,
                    columns_examined=len(selected),
                    reason="sample scan timed out",
                )
            )
    if split is None:
        coverage.append(
            DetectorCoverage(
                detector="cross_partition_contamination",
                detector_version="1",
                status=CheckStatus.UNSUPPORTED,
                rows_examined=0,
                columns_examined=0,
                reason="no persisted split supplied",
            )
        )
    elif time.monotonic() >= deadline:
        coverage.append(
            DetectorCoverage(
                detector="cross_partition_contamination",
                detector_version="1",
                status=CheckStatus.INCOMPLETE,
                rows_examined=0,
                columns_examined=0,
                reason="scan time limit reached before contamination audit",
            )
        )
    else:
        try:
            overlap_findings, overlap_coverage = audit_cross_partition(
                dataset,
                target=target,
                task=task,
                columns=selected,
                full_row_complete=set(selected) == set(names) - {target},
                dataset_fingerprint=dataset_fingerprint,
                schema_fingerprint=schema_fingerprint,
                split=split,
                limits=chosen,
                deadline=deadline,
            )
        except Exception as exc:
            overlap_findings = []
            overlap_coverage = DetectorCoverage(
                detector="cross_partition_contamination",
                detector_version="1",
                status=CheckStatus.FAILED,
                rows_examined=0,
                columns_examined=len(selected),
                reason=f"contamination detector failed: {type(exc).__name__}",
            )
        findings.extend(overlap_findings)
        if len(columns) > len(selected) and overlap_coverage.status in {
            CheckStatus.PASSED,
            CheckStatus.FINDINGS,
        }:
            overlap_coverage = overlap_coverage.model_copy(
                update={
                    "status": CheckStatus.INCOMPLETE,
                    "reason": "column cap excluded predictors from overlap comparison",
                }
            )
        coverage.append(overlap_coverage)
    try:
        pipeline_findings, pipeline_coverage = audit_pipeline(
            pipeline_evidence,
            target=target,
            task=task,
            dataset_fingerprint=dataset_fingerprint,
            schema_fingerprint=schema_fingerprint,
        )
    except Exception as exc:
        pipeline_findings = []
        pipeline_coverage = DetectorCoverage(
            detector="pipeline_audit",
            detector_version="1",
            status=CheckStatus.FAILED,
            rows_examined=0,
            columns_examined=0,
            reason=f"pipeline audit failed: {type(exc).__name__}",
        )
    findings.extend(pipeline_findings)
    coverage.append(pipeline_coverage)
    if split is not None:
        try:
            temporal_findings, temporal_coverage = audit_temporal_split(
                dataset,
                split=split,
                target=target,
                task=task,
                dataset_fingerprint=dataset_fingerprint,
                schema_fingerprint=schema_fingerprint,
                limits=chosen,
                deadline=deadline,
            )
        except Exception as exc:
            temporal_findings = []
            temporal_coverage = DetectorCoverage(
                detector="temporal_split",
                detector_version="1",
                status=CheckStatus.FAILED,
                rows_examined=0,
                columns_examined=0,
                reason=f"temporal detector failed: {type(exc).__name__}",
            )
        findings.extend(temporal_findings)
        coverage.append(temporal_coverage)
    findings = sorted(
        findings, key=lambda item: (item.detector, item.columns, item.finding_id)
    )
    if len(findings) > chosen.max_findings:
        findings = findings[: chosen.max_findings]
        coverage = [
            item.model_copy(
                update={
                    "status": CheckStatus.INCOMPLETE,
                    "reason": "finding cap reached",
                }
            )
            if item.status == CheckStatus.FINDINGS
            else item
            for item in coverage
        ]
    return LeakageScanResult(
        dataset_fingerprint=dataset_fingerprint,
        schema_fingerprint=schema_fingerprint,
        target=target,
        task=task,
        split_identity=split.split_identity if split else None,
        limits=chosen,
        findings=tuple(findings),
        coverage=tuple(coverage),
        measurements={
            "dataset_rows": rows,
            "sample_rows": sample_size,
            "candidate_pairs": pairs,
            "wall_seconds": round(time.monotonic() - started, 6),
            "rss_at_completion_bytes": psutil.Process().memory_info().rss,
        },
    )

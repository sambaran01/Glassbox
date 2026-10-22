"""Evidence-backed trust history for immutable training artifacts."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any

from glassbox.leakage.models import canonical_bytes

_STATUS_RANK = {"Verified": 1, "Superseded": 2, "Invalidated": 3}
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def build_trust_event(
    *,
    training_job_id: str,
    status: str,
    reason_code: str,
    dataset_fingerprint: str,
    plan_identity: str,
    package_manifest_sha256: str,
    evidence: Mapping[str, object],
    project_id: str | None = None,
) -> dict[str, object]:
    """Create an immutable, content-addressed event for the metadata store."""
    if not _HEX32.fullmatch(training_job_id):
        raise ValueError("training job identity must be lowercase UUID hex")
    if status not in _STATUS_RANK:
        raise ValueError("unsupported artifact trust status")
    if not reason_code or len(reason_code) > 100:
        raise ValueError("artifact trust reason code is invalid")
    for name, value in (
        ("dataset fingerprint", dataset_fingerprint),
        ("plan identity", plan_identity),
        ("package manifest checksum", package_manifest_sha256),
    ):
        if not _HEX64.fullmatch(value):
            raise ValueError(f"{name} must be a lowercase SHA-256 digest")
    if project_id is not None and not _HEX32.fullmatch(project_id):
        raise ValueError("project identity must be lowercase UUID hex")
    if not evidence:
        raise ValueError("artifact trust events require evidence")
    evidence_document = dict(evidence)
    evidence_bytes = canonical_bytes(evidence_document)
    body: dict[str, object] = {
        "schema_version": 1,
        "training_job_id": training_job_id,
        "project_id": project_id,
        "status": status,
        "reason_code": reason_code,
        "dataset_fingerprint": dataset_fingerprint,
        "plan_identity": plan_identity,
        "package_manifest_sha256": package_manifest_sha256,
        "evidence": evidence_document,
        "evidence_sha256": hashlib.sha256(evidence_bytes).hexdigest(),
    }
    body["event_id"] = hashlib.sha256(canonical_bytes(body)).hexdigest()
    return body


def resolve_trust_status(events: Iterable[Mapping[str, Any]]) -> dict[str, object]:
    """Resolve current status without changing append-only historical events."""
    history = []
    for event in events:
        document = dict(event)
        created_at = document.get("created_at")
        if isinstance(created_at, (date, datetime)):
            document["created_at"] = created_at.isoformat()
        history.append(document)
    integrity_valid = all(_event_is_valid(event) for event in history)
    statuses = {event.get("status") for event in history}
    status = (
        max(
            (item for item in _STATUS_RANK if item in statuses),
            key=_STATUS_RANK.__getitem__,
            default="Unverified",
        )
        if integrity_valid
        else "Unverified"
    )
    return {
        "status": status,
        "eligible_for_analysis": integrity_valid and status != "Invalidated",
        "evidence_integrity": (
            "invalid" if not integrity_valid else "present" if history else "absent"
        ),
        "events": history,
        "evidence_sha256": [
            event["evidence_sha256"]
            for event in history
            if isinstance(event.get("evidence_sha256"), str)
        ],
    }


def _event_is_valid(event: Mapping[str, Any]) -> bool:
    event_id = event.get("event_id")
    evidence = event.get("evidence")
    evidence_sha256 = event.get("evidence_sha256")
    fields = (
        "schema_version",
        "training_job_id",
        "project_id",
        "status",
        "reason_code",
        "dataset_fingerprint",
        "plan_identity",
        "package_manifest_sha256",
        "evidence",
        "evidence_sha256",
    )
    if (
        not isinstance(event_id, str)
        or not _HEX64.fullmatch(event_id)
        or not isinstance(evidence, Mapping)
        or not isinstance(evidence_sha256, str)
        or not _HEX64.fullmatch(evidence_sha256)
        or event.get("status") not in _STATUS_RANK
    ):
        return False
    body = {field: event.get(field) for field in fields}
    try:
        evidence_digest = hashlib.sha256(canonical_bytes(evidence)).hexdigest()
        event_digest = hashlib.sha256(canonical_bytes(body)).hexdigest()
    except (TypeError, ValueError):
        return False
    return evidence_digest == evidence_sha256 and event_digest == event_id


def confirmed_leakage_evidence(
    *,
    findings: Iterable[Mapping[str, Any]],
    provenance: Mapping[str, Any],
    expected_training_job_id: str,
    expected_plan_identity: str,
    expected_dataset_fingerprint: str,
    expected_split_identity: str,
    expected_package_manifest_sha256: str,
    included_features: set[str],
    scan_manifest_sha256: str,
) -> dict[str, object] | None:
    """Return invalidation evidence only for confirmed, exactly bound leakage.

    The scan must carry verified execution provenance for the selected training
    job, plan, dataset, and package. Only confirmed findings intersecting
    predictors actually included by that approved plan invalidate the model.
    """
    execution = provenance.get("execution_evidence")
    if not isinstance(execution, Mapping):
        return None
    if (
        provenance.get("plan_identity") != expected_plan_identity
        or provenance.get("dataset_fingerprint") != expected_dataset_fingerprint
        or provenance.get("split_identity") != expected_split_identity
        or execution.get("status") != "verified_execution"
        or execution.get("training_job_id") != expected_training_job_id
        or execution.get("package_manifest_sha256") != expected_package_manifest_sha256
        or not _HEX64.fullmatch(scan_manifest_sha256)
    ):
        return None

    matched: list[dict[str, object]] = []
    for finding in findings:
        if finding.get("status") != "confirmed":
            continue
        raw_columns = finding.get("columns")
        if not isinstance(raw_columns, (list, tuple)):
            continue
        included = sorted(
            column
            for column in raw_columns
            if isinstance(column, str) and column in included_features
        )
        finding_id = finding.get("finding_id")
        if included and isinstance(finding_id, str) and _HEX64.fullmatch(finding_id):
            matched.append(
                {
                    "finding_id": finding_id,
                    "detector": finding.get("detector"),
                    "included_columns": included,
                }
            )
    if not matched:
        return None
    return {
        "training_job_id": expected_training_job_id,
        "plan_identity": expected_plan_identity,
        "dataset_fingerprint": expected_dataset_fingerprint,
        "split_identity": expected_split_identity,
        "package_manifest_sha256": expected_package_manifest_sha256,
        "scan_manifest_sha256": scan_manifest_sha256,
        "confirmed_findings": matched,
        "confirmed_finding_ids": sorted(str(item["finding_id"]) for item in matched),
        "included_columns": sorted(
            {str(column) for item in matched for column in item["included_columns"]}
        ),
    }

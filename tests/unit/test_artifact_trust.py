"""Evidence semantics for persistent training artifact trust."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest

from glassbox.orchestration.artifact_trust import (
    build_trust_event,
    confirmed_leakage_evidence,
    resolve_trust_status,
)


def _event(status: str, marker: str) -> dict[str, object]:
    return build_trust_event(
        training_job_id="a" * 32,
        status=status,
        reason_code=f"test_{marker}",
        dataset_fingerprint="b" * 64,
        plan_identity="c" * 64,
        package_manifest_sha256="d" * 64,
        evidence={"marker": marker},
        project_id="e" * 32,
    )


def test_trust_event_is_content_addressed_and_evidence_hashed() -> None:
    first = _event("Verified", "run")
    again = _event("Verified", "run")
    changed = _event("Verified", "different")

    assert first["event_id"] == again["event_id"]
    assert first["evidence_sha256"] == hashlib.sha256(b'{"marker":"run"}').hexdigest()
    assert first["event_id"] != changed["event_id"]


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([], "Unverified"),
        (["Verified"], "Verified"),
        (["Verified", "Superseded"], "Superseded"),
        (["Verified", "Superseded", "Invalidated"], "Invalidated"),
    ],
)
def test_status_is_derived_from_append_only_history(
    statuses: list[str], expected: str
) -> None:
    events = [_event(status, str(index)) for index, status in enumerate(statuses)]
    before = [dict(event) for event in events]

    document = resolve_trust_status(events)

    assert document["status"] == expected
    assert document["events"] == before
    assert document["eligible_for_analysis"] is (expected != "Invalidated")
    assert document["evidence_integrity"] == ("present" if events else "absent")


def test_tampered_trust_event_is_unverified_and_ineligible() -> None:
    event = _event("Verified", "run")
    tampered = {**event, "status": "Invalidated"}

    document = resolve_trust_status([tampered])

    assert document["status"] == "Unverified"
    assert document["evidence_integrity"] == "invalid"
    assert document["eligible_for_analysis"] is False


def test_trust_history_serializes_database_timestamps_for_export() -> None:
    event = {**_event("Verified", "run"), "created_at": datetime.now(UTC)}

    document = resolve_trust_status([event])

    assert document["status"] == "Verified"
    assert isinstance(document["events"][0]["created_at"], str)  # type: ignore[index]


def test_confirmed_leakage_requires_exact_run_plan_and_included_feature_binding() -> (
    None
):
    evidence = confirmed_leakage_evidence(
        findings=[
            {
                "finding_id": "f" * 64,
                "status": "confirmed",
                "columns": ["duration", "other"],
                "detector": "target_proxy",
            }
        ],
        provenance={
            "plan_identity": "c" * 64,
            "dataset_fingerprint": "b" * 64,
            "split_identity": "6" * 64,
            "execution_evidence": {
                "status": "verified_execution",
                "training_job_id": "a" * 32,
                "package_manifest_sha256": "d" * 64,
            },
        },
        expected_training_job_id="a" * 32,
        expected_plan_identity="c" * 64,
        expected_dataset_fingerprint="b" * 64,
        expected_split_identity="6" * 64,
        expected_package_manifest_sha256="d" * 64,
        included_features={"duration", "age"},
        scan_manifest_sha256="1" * 64,
    )

    assert evidence is not None
    assert evidence["confirmed_finding_ids"] == ["f" * 64]
    assert evidence["included_columns"] == ["duration"]
    assert evidence["scan_manifest_sha256"] == "1" * 64


@pytest.mark.parametrize(
    "change",
    [
        {"expected_training_job_id": "9" * 32},
        {"expected_plan_identity": "9" * 64},
        {"expected_split_identity": "9" * 64},
        {"expected_package_manifest_sha256": "9" * 64},
        {"included_features": {"age"}},
    ],
)
def test_confirmed_leakage_fails_closed_when_binding_or_features_do_not_match(
    change: dict[str, object],
) -> None:
    arguments: dict[str, object] = {
        "findings": [
            {
                "finding_id": "f" * 64,
                "status": "confirmed",
                "columns": ["duration"],
                "detector": "target_proxy",
            }
        ],
        "provenance": {
            "plan_identity": "c" * 64,
            "dataset_fingerprint": "b" * 64,
            "split_identity": "6" * 64,
            "execution_evidence": {
                "status": "verified_execution",
                "training_job_id": "a" * 32,
                "package_manifest_sha256": "d" * 64,
            },
        },
        "expected_training_job_id": "a" * 32,
        "expected_plan_identity": "c" * 64,
        "expected_dataset_fingerprint": "b" * 64,
        "expected_split_identity": "6" * 64,
        "expected_package_manifest_sha256": "d" * 64,
        "included_features": {"duration"},
        "scan_manifest_sha256": "1" * 64,
    }
    arguments.update(change)

    assert confirmed_leakage_evidence(**arguments) is None  # type: ignore[arg-type]


def test_sampled_or_unconfirmed_findings_do_not_invalidate_artifact() -> None:
    evidence = confirmed_leakage_evidence(
        findings=[
            {
                "finding_id": "f" * 64,
                "status": "strongly_suspected",
                "columns": ["feature"],
                "detector": "single_feature_probe",
            }
        ],
        provenance={
            "plan_identity": "c" * 64,
            "dataset_fingerprint": "b" * 64,
            "split_identity": "6" * 64,
            "execution_evidence": {
                "status": "verified_execution",
                "training_job_id": "a" * 32,
                "package_manifest_sha256": "d" * 64,
            },
        },
        expected_training_job_id="a" * 32,
        expected_plan_identity="c" * 64,
        expected_dataset_fingerprint="b" * 64,
        expected_split_identity="6" * 64,
        expected_package_manifest_sha256="d" * 64,
        included_features={"feature"},
        scan_manifest_sha256="1" * 64,
    )

    assert evidence is None

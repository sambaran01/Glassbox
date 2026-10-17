"""L1 evidence contracts reject misleading certainty and coverage."""

import pytest
from pydantic import ValidationError

from glassbox.leakage.models import LeakageFinding, ScanLimits
from glassbox.modeling.failure_lab import DiagnosticProvenance, FailureLabLimits


def _finding(**changes: object) -> dict[str, object]:
    values: dict[str, object] = {
        "dataset_fingerprint": "a" * 64,
        "schema_fingerprint": "b" * 64,
        "target": "cnt",
        "task": "regression",
        "detector": "target_arithmetic_identity",
        "detector_version": "1",
        "status": "confirmed",
        "severity": "critical",
        "columns": ("casual", "registered"),
        "evidence": {"expression": "cnt = casual + registered", "rows_matching": 17379},
        "sampling_strategy": "deterministic_candidate_sample_then_full_verification",
        "sample_size": 2000,
        "verification_scope": "full_dataset",
        "rows_checked": 17379,
        "explanation": "These features reconstruct the target.",
        "suggested_actions": ("exclude_features",),
    }
    values.update(changes)
    return values


def test_finding_identity_is_stable_and_tamper_evident() -> None:
    first = LeakageFinding.create(**_finding())
    second = LeakageFinding.create(**_finding())
    assert first.finding_id == second.finding_id
    assert first.model_dump_json() == second.model_dump_json()
    with pytest.raises(ValidationError, match="identity"):
        LeakageFinding.model_validate(
            {**first.model_dump(mode="json"), "evidence": {"rows_matching": 2}}
        )


@pytest.mark.parametrize("scope", ["bounded_sample", "metadata_only"])
def test_sample_or_metadata_cannot_confirm(scope: str) -> None:
    with pytest.raises(ValidationError, match="cannot confirm"):
        LeakageFinding.create(**_finding(verification_scope=scope))


def test_domain_review_can_use_metadata_only() -> None:
    finding = LeakageFinding.create(
        **_finding(
            status="requires_domain_review",
            severity="medium",
            verification_scope="metadata_only",
            rows_checked=0,
            evidence={"name": "call_duration"},
        )
    )
    assert finding.status == "requires_domain_review"


def test_limits_reject_unbounded_requests() -> None:
    with pytest.raises(ValidationError):
        ScanLimits(max_pairs=1_000_000)
    with pytest.raises(ValidationError):
        FailureLabLimits(max_query_rows=10_000)


def test_exact_diagnostic_coverage_requires_all_rows() -> None:
    values = {
        "experiment_id": "EXP-2026-00001",
        "dataset_fingerprint": "a" * 64,
        "schema_fingerprint": "b" * 64,
        "model_identity": "model-a",
        "split_identity": "split-a",
        "partition": "validation",
        "coverage": "exact_partition",
        "source_partition_rows": 100,
        "rows_analyzed": 99,
        "sampling_method": "none",
        "metric_definition": "classification_accuracy_v1",
        "artifact_sha256": "c" * 64,
    }
    with pytest.raises(ValidationError, match="exact coverage"):
        DiagnosticProvenance.model_validate(values)
    sample = DiagnosticProvenance.model_validate(
        {**values, "coverage": "deterministic_sample"}
    )
    assert sample.rows_analyzed == 99

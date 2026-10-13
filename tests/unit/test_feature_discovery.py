"""Correctness and safety tests for advisory feature discovery."""

from __future__ import annotations

import hashlib
import json

import pytest
from pydantic import ValidationError

from glassbox.core.budget import ResourceBudget
from glassbox.eda.models import (
    AnalysisBundle,
    AnalysisMode,
    AnalysisResult,
    AnalysisStatus,
    Finding,
    Severity,
)
from glassbox.features import (
    DiscoveryConfig,
    discover_features,
    verify_artifact_identity,
)
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.profiling.models import ColumnClassification, ColumnRole

DATASET_HASH = hashlib.sha256(b"dataset").hexdigest()
SCHEMA_HASH = hashlib.sha256(b"schema").hexdigest()


def _classification(
    name: str, role: ColumnRole, *, excluded: bool = False
) -> dict[str, object]:
    return ColumnClassification(
        name=name,
        role=role,
        confidence=0.9,
        reasons=["fixture classification"],
        evidence={"dtype": "DOUBLE" if role == ColumnRole.NUMERICAL else "VARCHAR"},
        recommend_exclude=excluded,
    ).model_dump(mode="json")


def _evidence() -> dict[str, object]:
    bundle = AnalysisBundle(
        dataset_hash=DATASET_HASH,
        config_hash=hashlib.sha256(b"config").hexdigest(),
        results=[
            AnalysisResult(
                analyzer="numerical",
                version="1",
                status=AnalysisStatus.SUCCESS,
                mode=AnalysisMode.EXACT,
                columns={
                    "amount": {
                        "skewness": 3.2,
                        "null_pct": 0.1,
                        "outliers_1_5_iqr": {"share": 0.02},
                    },
                    "left": {"skewness": 0.1, "null_pct": 0.0},
                    "right": {"skewness": -0.1, "null_pct": 0.0},
                    "outcome_copy": {"skewness": 0.0, "null_pct": 0.0},
                },
            ),
            AnalysisResult(
                analyzer="categorical",
                version="1",
                status=AnalysisStatus.SUCCESS,
                mode=AnalysisMode.EXACT,
                columns={
                    "category": {
                        "distinct_count": 4,
                        "distinct_is_exact": True,
                        "rare_row_share": 0.03,
                    },
                    "many_levels": {
                        "distinct_count": 5000,
                        "distinct_is_exact": True,
                        "rare_row_share": 0.0,
                    },
                },
            ),
            AnalysisResult(
                analyzer="datetime",
                version="1",
                status=AnalysisStatus.SUCCESS,
                mode=AnalysisMode.SAMPLED,
                columns={
                    "opened": {
                        "ambiguous_format": False,
                        "sample_rows": 500,
                        "timezone_policy": (
                            "aware timestamps normalized to UTC; naive remain naive"
                        ),
                    }
                },
            ),
            AnalysisResult(
                analyzer="leakage",
                version="1",
                status=AnalysisStatus.WARNING,
                mode=AnalysisMode.SAMPLED,
                findings=[
                    Finding(
                        severity=Severity.WARNING,
                        code="suspected_leakage",
                        message="Possible post-outcome field",
                        columns=["outcome_copy"],
                        evidence={"tier": 1},
                        recommendation="Review the field",
                    )
                ],
            ),
            AnalysisResult(
                analyzer="correlation",
                version="1",
                status=AnalysisStatus.SUCCESS,
                mode=AnalysisMode.SAMPLED,
                columns={
                    "associations": {
                        "items": [
                            {
                                "left": "left",
                                "right": "right",
                                "measure": "pearson",
                                "value": 0.4,
                                "pairwise_rows": 400,
                                "mode": "SAMPLED",
                            }
                        ]
                    }
                },
            ),
        ],
    )
    return {
        **bundle.model_dump(mode="json"),
        "schema_fingerprint": SCHEMA_HASH,
        "target": "label",
        "dataset_profile": {"rows": 1000, "columns": 8},
        "classifications": {
            "amount": _classification("amount", ColumnRole.NUMERICAL),
            "left": _classification("left", ColumnRole.NUMERICAL),
            "right": _classification("right", ColumnRole.NUMERICAL),
            "outcome_copy": _classification("outcome_copy", ColumnRole.NUMERICAL),
            "category": _classification("category", ColumnRole.CATEGORICAL),
            "many_levels": _classification("many_levels", ColumnRole.HIGH_CARDINALITY),
            "opened": _classification("opened", ColumnRole.DATETIME),
            "label": _classification("label", ColumnRole.TARGET),
        },
        "ledger": [],
    }


def _discover(evidence: dict[str, object] | None = None, **kwargs: object):
    return discover_features(
        evidence or _evidence(),
        dataset_fingerprint=DATASET_HASH,
        schema_fingerprint=SCHEMA_HASH,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        **kwargs,
    )


def test_recommendations_are_deterministic_bounded_and_advisory() -> None:
    evidence = _evidence()
    first = _discover(evidence)
    second = _discover(evidence)
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.recommendations
    assert first.provenance["models_trained"] is False
    assert first.provenance["transforms_fitted"] is False
    assert first.provenance["validation_or_test_accessed"] is False
    assert first.source_partition == "dataset_wide_exploratory"
    assert len(first.recommendations) <= 100
    assert all(item.approval_required for item in first.recommendations)
    assert all(
        "ranking_score" in item.ranking_factors
        for item in [*first.recommendations, *first.rejected_candidates]
    )
    assert any(item.transformation == "signed_log1p" for item in first.recommendations)
    assert any(
        item.transformation == "one_hot_encoding" for item in first.recommendations
    )
    assert any(
        item.transformation == "datetime_components" for item in first.recommendations
    )
    assert any(
        item.transformation == "numeric_product_interaction"
        for item in first.recommendations
    )
    assert not any(
        item.transformation == "ordinal_encoding"
        for item in [*first.recommendations, *first.rejected_candidates]
    )
    assert verify_artifact_identity(first)
    assert not verify_artifact_identity(
        first.model_copy(update={"rows": first.rows + 1})
    )


def test_every_accepted_and_rejected_candidate_is_ledgered() -> None:
    evidence = _evidence()
    ledger = Ledger(InMemoryLedgerStore(), "feature-discovery-test")
    artifact = discover_features(
        evidence,
        dataset_fingerprint=DATASET_HASH,
        schema_fingerprint=SCHEMA_HASH,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        config=DiscoveryConfig(max_generated_width=2),
        ledger=ledger,
    )
    recorded = ledger.query(stage="feature_discovery", include_superseded=True)
    assert len(recorded) == len(artifact.recommendations) + len(
        artifact.rejected_candidates
    )
    assert {item.subject for item in recorded} == {
        item.recommendation_id
        for item in [*artifact.recommendations, *artifact.rejected_candidates]
    }


def test_target_cannot_be_a_candidate_and_leakage_propagates() -> None:
    artifact = _discover()
    assert all("label" not in item.source_columns for item in artifact.recommendations)
    derived = [
        item
        for item in artifact.recommendations
        if "outcome_copy" in item.source_columns
    ]
    assert derived
    assert all(item.leakage_risk.value == "inherited" for item in derived)
    assert all(item.status.value == "requires_review" for item in derived)
    assert all(item.leakage_evidence for item in derived)


def test_excluded_feature_cannot_reenter_as_derived_feature() -> None:
    evidence = _evidence()
    classifications = evidence["classifications"]
    assert isinstance(classifications, dict)
    classifications["amount"] = _classification(
        "amount", ColumnRole.NUMERICAL, excluded=True
    )
    artifact = _discover(evidence)
    assert not any("amount" in item.source_columns for item in artifact.recommendations)
    assert any("amount" in item.source_columns for item in artifact.rejected_candidates)


def test_fingerprint_mismatch_and_invalid_evidence_are_rejected() -> None:
    with pytest.raises(ValueError, match="dataset fingerprint"):
        discover_features(
            _evidence(),
            dataset_fingerprint=hashlib.sha256(b"other").hexdigest(),
            schema_fingerprint=SCHEMA_HASH,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )
    with pytest.raises(ValueError, match="schema fingerprint"):
        discover_features(
            _evidence(),
            dataset_fingerprint=DATASET_HASH,
            schema_fingerprint=hashlib.sha256(b"other-schema").hexdigest(),
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )
    invalid = {**_evidence(), "unexpected": True}
    # Outer evidence extensions are accepted; recommendation models reject extras.
    assert _discover(invalid).recommendations
    artifact = _discover()
    with pytest.raises(ValidationError):
        type(artifact).model_validate(
            {**artifact.model_dump(mode="json"), "unrecognized": "value"}
        )


def test_high_cardinality_encoding_has_a_fixed_expansion_cap() -> None:
    artifact = _discover()
    hash_candidates = [
        item
        for item in [*artifact.recommendations, *artifact.rejected_candidates]
        if item.transformation == "bounded_hashing_encoding"
    ]
    assert hash_candidates
    assert all(item.dimensionality == 256 for item in hash_candidates)


def test_resource_caps_reject_expansive_candidates() -> None:
    artifact = _discover(
        config=DiscoveryConfig(
            max_recommendations=100,
            max_interactions=10,
            max_generated_width=2,
            max_additional_memory_mb=1,
        )
    )
    assert artifact.rejected_candidates
    assert any(item.rejection_reason for item in artifact.rejected_candidates)


def test_configuration_identity_binds_resource_budget() -> None:
    evidence = _evidence()
    first = discover_features(
        evidence,
        dataset_fingerprint=DATASET_HASH,
        schema_fingerprint=SCHEMA_HASH,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
    )
    second = discover_features(
        evidence,
        dataset_fingerprint=DATASET_HASH,
        schema_fingerprint=SCHEMA_HASH,
        budget=ResourceBudget(memory_gb=3, threads=1, time_minutes=1),
    )
    assert first.configuration_identity != second.configuration_identity


def test_large_untrusted_column_name_is_bounded_in_outputs() -> None:
    evidence = _evidence()
    classifications = evidence["classifications"]
    numerical_result = next(
        item for item in evidence["results"] if item["analyzer"] == "numerical"
    )
    long_name = "<script>alert(1)</script>" * 40
    assert isinstance(classifications, dict)
    classifications[long_name] = _classification(long_name, ColumnRole.NUMERICAL)
    numerical_result["columns"][long_name] = {"skewness": 3.5, "null_pct": 0.0}
    artifact = _discover(evidence)
    encoded = json.dumps(artifact.model_dump(mode="json"))
    assert "<script>" not in next(
        item.output_features[0]
        for item in artifact.recommendations
        if long_name in item.source_columns
    )
    assert len(encoded) < 1_000_000

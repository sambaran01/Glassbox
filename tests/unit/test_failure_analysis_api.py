from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from glassbox.api import failure_analysis as api_failure_analysis
from glassbox.api.failure_analysis import (
    FailureAnalysisSubmission,
    build_server_analysis_config,
    ensure_report_features_eligible,
    failure_analysis_eligibility,
)


def _approved_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    package = tmp_path / "package"
    metadata = package / "metadata"
    metadata.mkdir(parents=True)
    (metadata / "plan.json").write_text(
        json.dumps(
            {
                "dataset_fingerprint": "c" * 64,
                "schema_fingerprint": "d" * 64,
                "dataset": {
                    "columns": [
                        "age",
                        "region",
                        "customerEmail",
                        "signal",
                        "target",
                        "record_id",
                        "post_outcome",
                    ]
                },
                "resolved_configurations": {
                    "logistic": {
                        "problem": {"target": "target"},
                        "preprocessing": {
                            "included_columns": [
                                "age",
                                "region",
                                "customerEmail",
                                "signal",
                                "target",
                                "record_id",
                                "post_outcome",
                            ],
                            "excluded_columns": [{"name": "post_outcome"}],
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    manifest = SimpleNamespace(
        experiment_id="EXP-2026-00001",
        training_job_id="a" * 32,
        model_name="logistic",
        estimator_class="sklearn.linear_model.LogisticRegression",
        task="binary_classification",
        dataset_fingerprint="c" * 64,
        schema_fingerprint="d" * 64,
        approved_plan_sha256="e" * 64,
        model_sha256="f" * 64,
        split_identity="1" * 64,
        split_assignments_sha256="2" * 64,
        evaluation_partition="validation",
        predictions=SimpleNamespace(rows=2, source_partition_rows=5),
    )
    monkeypatch.setattr(
        api_failure_analysis,
        "verify_evaluation_evidence",
        lambda *_args, **_kwargs: SimpleNamespace(
            status="available", manifest=manifest, reason=None
        ),
    )
    return package


def test_server_policy_filters_plan_features_and_operator_blocklist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = _approved_package(tmp_path, monkeypatch)

    options = failure_analysis_eligibility(
        package,
        expected_package_manifest_sha256="b" * 64,
        server_blocked_features=["region"],
    )

    assert options["eligible_features"] == ["signal"]
    assert options["excluded_feature_count"] == 6
    assert options["_analysis_exclusions"] == [
        "age",
        "customerEmail",
        "post_outcome",
        "record_id",
        "region",
        "target",
    ]
    assert options["policy_version"] == "glassbox.failure-feature-eligibility/1"
    assert options["estimator_class"] == ("sklearn.linear_model.LogisticRegression")
    assert options["prediction_rows"] == 2
    assert options["validation_partition_rows"] == 5


def test_browser_cannot_reenable_sensitive_or_server_blocked_features(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = _approved_package(tmp_path, monkeypatch)
    options = failure_analysis_eligibility(
        package,
        expected_package_manifest_sha256="b" * 64,
        server_blocked_features=["region"],
    )
    submission = FailureAnalysisSubmission(
        training_job_id="a" * 32,
        selected_features=["signal"],
    )

    config = build_server_analysis_config(options, submission)

    assert config.max_features == 1
    assert config.excluded_features == [
        "age",
        "customerEmail",
        "post_outcome",
        "record_id",
        "region",
        "target",
    ]
    for ineligible in (
        "age",
        "customerEmail",
        "region",
        "target",
        "not_in_plan",
    ):
        forged = FailureAnalysisSubmission(
            training_job_id="a" * 32,
            selected_features=[ineligible],
        )
        with pytest.raises(ValueError, match="ineligible feature"):
            build_server_analysis_config(options, forged)


@pytest.mark.parametrize(
    "column",
    [
        "email_address",
        "customerEmail",
        "first_name",
        "phone_number",
        "account_id",
        "recordIndex",
        "row_uuid",
        "birth_date",
        "race",
        "gender",
        "sexual_orientation",
        "medical_history",
        "veteran_status",
    ],
)
def test_server_policy_recognizes_sensitive_and_identifier_names(column: str) -> None:
    assert api_failure_analysis._is_server_blocked_feature(column, set())


def test_report_read_rejects_cohorts_blocked_by_current_server_policy() -> None:
    with pytest.raises(ValueError, match="no longer allowed"):
        ensure_report_features_eligible(["region", "age"], {"region"})

    ensure_report_features_eligible(["region"], {"region"})
    ensure_report_features_eligible(["actual_class"], set())


def test_report_read_accepts_only_approved_plan_target_derived_dimensions() -> None:
    source_features = api_failure_analysis.report_source_feature_names(
        [
            ("actual_class", "class_label"),
            ("target_value", "target_range"),
            ("signal", "numeric_range"),
        ],
        task="regression",
    )
    assert source_features == {"signal"}
    ensure_report_features_eligible(source_features, {"signal"})

    with pytest.raises(ValueError, match="target-range dimension is not supported"):
        api_failure_analysis.report_source_feature_names(
            [("age", "target_range")],
            task="regression",
        )
    with pytest.raises(ValueError, match="target-range dimension is not supported"):
        api_failure_analysis.report_source_feature_names(
            [("target_value", "target_range")],
            task="binary_classification",
        )


def test_server_policy_requires_plan_fingerprints_to_match_verified_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = _approved_package(tmp_path, monkeypatch)
    path = package / "metadata" / "plan.json"
    plan = json.loads(path.read_text(encoding="utf-8"))
    plan["schema_fingerprint"] = "e" * 64
    path.write_text(json.dumps(plan), encoding="utf-8")

    with pytest.raises(ValueError, match="verified evidence schema"):
        failure_analysis_eligibility(
            package,
            expected_package_manifest_sha256="b" * 64,
        )

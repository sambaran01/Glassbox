"""Typed API and idempotency boundaries for model comparisons."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from glassbox.api.model_comparison import (
    ModelComparisonSubmission,
    model_comparison_idempotency_key,
)
from glassbox.orchestration.worker import validate_job_payload
from glassbox.reporting.model_comparison import ModelComparisonConfig

BASELINE_JOB = "a" * 32
CANDIDATE_JOB = "b" * 32
BASELINE_PACKAGE = "1" * 64
CANDIDATE_PACKAGE = "2" * 64


def _worker_payload(config: ModelComparisonConfig | None = None) -> dict[str, object]:
    return {
        "schema_version": 1,
        "baseline_experiment_id": "EXP-2026-00001",
        "candidate_experiment_id": "EXP-2026-00002",
        "baseline_training_job_id": BASELINE_JOB,
        "candidate_training_job_id": CANDIDATE_JOB,
        "baseline_package_path": "C:/glassbox/packages/base",
        "candidate_package_path": "C:/glassbox/packages/candidate",
        "baseline_dataset_path": "C:/glassbox/datasets/data-a.parquet",
        "candidate_dataset_path": "C:/glassbox/datasets/data-b.parquet",
        "expected_baseline_package_manifest_sha256": BASELINE_PACKAGE,
        "expected_candidate_package_manifest_sha256": CANDIDATE_PACKAGE,
        "comparison_config": (config or ModelComparisonConfig()).model_dump(
            mode="json"
        ),
        "baseline_failure_report_path": None,
        "baseline_failure_report_sha256": None,
        "candidate_failure_report_path": None,
        "candidate_failure_report_sha256": None,
    }


def test_public_submission_has_no_client_controlled_paths_and_distinct_runs() -> None:
    request = ModelComparisonSubmission(
        baseline_training_job_id=BASELINE_JOB,
        candidate_training_job_id=CANDIDATE_JOB,
    )
    assert request.baseline_training_job_id == BASELINE_JOB
    with pytest.raises(ValidationError):
        ModelComparisonSubmission(
            baseline_training_job_id=BASELINE_JOB,
            candidate_training_job_id=BASELINE_JOB,
        )
    with pytest.raises(ValidationError):
        ModelComparisonSubmission(
            baseline_training_job_id=BASELINE_JOB,
            candidate_training_job_id=CANDIDATE_JOB,
            baseline_package_path="C:/client/controlled/path",
        )

    configured = ModelComparisonSubmission(
        baseline_training_job_id=BASELINE_JOB,
        candidate_training_job_id=CANDIDATE_JOB,
        comparison_config=ModelComparisonConfig(bootstrap_seed=918),
    )
    assert configured.comparison_config.bootstrap_seed == 918
    with pytest.raises(ValidationError):
        ModelComparisonSubmission(
            baseline_training_job_id=BASELINE_JOB,
            candidate_training_job_id=CANDIDATE_JOB,
            comparison_config={"max_alignment_rows": 20_001},  # type: ignore[arg-type]
        )


def test_deduplication_identity_is_stable_and_configuration_bound() -> None:
    default = ModelComparisonConfig()
    key = model_comparison_idempotency_key(
        BASELINE_JOB,
        CANDIDATE_JOB,
        BASELINE_PACKAGE,
        CANDIDATE_PACKAGE,
        default,
    )
    assert key == model_comparison_idempotency_key(
        BASELINE_JOB,
        CANDIDATE_JOB,
        BASELINE_PACKAGE,
        CANDIDATE_PACKAGE,
        default,
    )
    assert key != model_comparison_idempotency_key(
        BASELINE_JOB,
        CANDIDATE_JOB,
        BASELINE_PACKAGE,
        CANDIDATE_PACKAGE,
        ModelComparisonConfig(bootstrap_seed=1742),
    )
    failure_report_key = model_comparison_idempotency_key(
        BASELINE_JOB,
        CANDIDATE_JOB,
        BASELINE_PACKAGE,
        CANDIDATE_PACKAGE,
        default,
        baseline_failure_report_sha256="3" * 64,
        candidate_failure_report_sha256="4" * 64,
    )
    assert failure_report_key == model_comparison_idempotency_key(
        BASELINE_JOB,
        CANDIDATE_JOB,
        BASELINE_PACKAGE,
        CANDIDATE_PACKAGE,
        default,
        baseline_failure_report_sha256="3" * 64,
        candidate_failure_report_sha256="4" * 64,
    )
    assert failure_report_key != model_comparison_idempotency_key(
        BASELINE_JOB,
        CANDIDATE_JOB,
        BASELINE_PACKAGE,
        CANDIDATE_PACKAGE,
        default,
        baseline_failure_report_sha256="5" * 64,
        candidate_failure_report_sha256="4" * 64,
    )
    assert (
        validate_job_payload("model_comparison", _worker_payload())[
            "baseline_training_job_id"
        ]
        == BASELINE_JOB
    )
    payload = validate_job_payload("model_comparison", _worker_payload())
    assert payload["baseline_experiment_id"] == "EXP-2026-00001"
    assert payload["candidate_experiment_id"] == "EXP-2026-00002"
    with pytest.raises(ValidationError):
        validate_job_payload(
            "model_comparison",
            _worker_payload() | {"baseline_training_job_id": CANDIDATE_JOB},
        )

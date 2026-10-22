"""HTTP orchestration executes the same allowlisted worker/core workflows."""

from __future__ import annotations

import asyncio
import hashlib
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import httpx
import numpy as np
import pyarrow.parquet as pq
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from glassbox.api.app import create_app
from glassbox.api.config import ServiceConfig
from glassbox.core.settings import Settings
from glassbox.orchestration.artifact_trust import build_trust_event
from glassbox.orchestration.jobs import JobStatus
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.sqlite_jobs import SQLiteJobQueue
from glassbox.orchestration.worker import WorkerRuntime
from glassbox.reporting.failure_analysis import FailureAnalysisReport


def _request(app: FastAPI, method: str, path: str, **kwargs: object) -> httpx.Response:
    async def send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def _request_concurrently(
    app: FastAPI,
    method: str,
    path: str,
    *,
    count: int = 2,
    **kwargs: object,
) -> list[httpx.Response]:
    async def send() -> list[httpx.Response]:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return list(
                await asyncio.gather(
                    *(client.request(method, path, **kwargs) for _ in range(count))
                )
            )

    return asyncio.run(send())


@pytest.mark.slow
@pytest.mark.parametrize(
    "task",
    [
        "binary_classification",
        "multiclass_classification",
        "regression",
        "regression_advisor",
        "underperforming_classification",
    ],
)
def test_http_upload_to_approved_training_and_prediction(
    tmp_path: Path, task: str
) -> None:
    home = tmp_path / "home"
    settings = Settings(
        home=home,
        memory_gb=2,
        threads=1,
        time_minutes=5,
        worker_lease_seconds=30,
        worker_heartbeat_seconds=5,
    )
    metadata = SQLiteMetadataStore(home / "glassbox.db")
    jobs = SQLiteJobQueue(metadata.engine)
    app = create_app(ServiceConfig(settings=settings), queue=jobs, metadata=metadata)
    worker = WorkerRuntime(jobs, settings, worker_id="api-e2e-worker")
    rows = (
        8_000
        if task == "regression_advisor"
        else 4_000
        if task == "underperforming_classification"
        else 80
    )
    csv_rows = ["signal,target\n"]
    known_signal: np.ndarray | None = None
    random_pocket_label: np.ndarray | None = None
    if task in {"underperforming_classification", "regression_advisor"}:
        rng = np.random.default_rng(41729)
        known_signal = rng.uniform(0.0, 100.0, size=rows)
        if task == "underperforming_classification":
            random_pocket_label = rng.integers(0, 2, size=rows)
    for index in range(rows):
        signal = (
            float(known_signal[index]) if known_signal is not None else float(index % 5)
        )
        if task == "binary_classification":
            target = "yes" if signal in {2, 3} else "no"
        elif task == "multiclass_classification":
            target = (
                "class_a" if signal < 2 else "class_b" if signal == 2 else "class_c"
            )
        elif task == "underperforming_classification":
            assert random_pocket_label is not None
            positive = signal >= 80.0 or (
                40.0 <= signal < 50.0 and bool(random_pocket_label[index])
            )
            target = "positive" if positive else "negative"
        elif task == "regression_advisor":
            # A linear relationship with a deterministic nonlinear region.
            # Ridge cannot represent this step; the held-out upper signal
            # cohort should therefore have concentrated absolute residuals.
            noise = np.random.default_rng(9000 + index).normal(0.0, 0.5)
            target = f"{0.5 * signal + (25.0 if signal >= 80.0 else 0.0) + noise:.8f}"
        else:
            target = f"{signal * 2.0 + (index % 3) * 0.1:.1f}"
        csv_rows.append(f"{signal:.8f},{target}\n")
    csv_bytes = "".join(csv_rows).encode()

    uploaded = _request(
        app,
        "POST",
        "/api/v1/datasets/upload",
        files={"file": ("fixture.csv", csv_bytes, "text/csv")},
    )
    assert uploaded.status_code == 202
    first = uploaded.json()
    ingest_id = first["ingestion_job"]["id"]
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    assert (
        _request(app, "GET", f"/api/v1/jobs/{ingest_id}").json()["status"]
        == "SUCCEEDED"
    )
    ingestion_result = _request(app, "GET", f"/api/v1/jobs/{ingest_id}/result")
    assert ingestion_result.status_code == 200
    assert ingestion_result.json()["dataset"]["rows"] == rows
    assert ingestion_result.json()["dataset"]["columns"] == 2
    assert ingestion_result.json()["dataset"]["name"] == "fixture.csv"
    assert ingestion_result.json()["dataset"]["format"] == "csv"
    assert ingestion_result.json()["dataset"]["schema"]
    assert str(home) not in ingestion_result.text
    dataset = _request(app, "GET", "/api/v1/datasets").json()[0]
    dataset_prefix = dataset["dataset_hash"][:12]

    eda = _request(
        app,
        "POST",
        "/api/v1/jobs",
        json={
            "kind": "eda",
            "payload": {
                "schema_version": 1,
                "dataset_prefix": dataset_prefix,
                "analyzers": ["numerical", "quality"],
                "memory_gb": 2,
                "threads": 1,
                "time_minutes": 3,
            },
        },
    ).json()
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    assert _request(app, "GET", f"/api/v1/results/eda/{eda['id']}").status_code == 200
    eda_artifacts = _request(app, "GET", f"/api/v1/jobs/{eda['id']}/artifacts").json()
    assert [item["id"] for item in eda_artifacts["artifacts"]] == ["eda-report"]
    eda_download = _request(
        app, "GET", f"/api/v1/jobs/{eda['id']}/artifacts/eda-report"
    )
    assert eda_download.status_code == 200
    assert b'"results"' in eda_download.content
    assert (
        "event: succeeded"
        in _request(app, "GET", f"/api/v1/jobs/{eda['id']}/events").text
    )

    plan_job = _request(
        app,
        "POST",
        "/api/v1/plans",
        json={"dataset_prefix": dataset_prefix, "target": "target"},
    ).json()
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    plan_id = plan_job["id"]
    plan_info = _request(app, "GET", f"/api/v1/plans/{plan_id}").json()
    assert _request(app, "POST", f"/api/v1/plans/{plan_id}/training").status_code == 409
    assert (
        _request(
            app,
            "POST",
            f"/api/v1/plans/{plan_id}/approve",
            json={"plan_identity": "0" * 64},
        ).status_code
        == 409
    )
    validation_job = _request(app, "POST", f"/api/v1/plans/{plan_id}/validate").json()
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    assert (
        _request(app, "GET", f"/api/v1/jobs/{validation_job['id']}").json()["status"]
        == "SUCCEEDED"
    )

    approval_job = _request(
        app,
        "POST",
        f"/api/v1/plans/{plan_id}/approve",
        json={"plan_identity": plan_info["plan_identity"]},
    ).json()
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    assert (
        _request(app, "GET", f"/api/v1/jobs/{approval_job['id']}").json()["status"]
        == "SUCCEEDED"
    )
    assert (
        _request(app, "GET", f"/api/v1/plans/{plan_id}").json()["approval_status"]
        == "approved"
    )

    training_job = _request(app, "POST", f"/api/v1/plans/{plan_id}/training").json()
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    assert (
        _request(
            app, "GET", f"/api/v1/results/training/{training_job['id']}"
        ).status_code
        == 200
    )
    experiments = _request(app, "GET", "/api/v1/experiments").json()
    assert experiments
    experiment_id = experiments[-1]["id"]
    assert (
        _request(app, "GET", f"/api/v1/experiments/{experiment_id}").status_code == 200
    )
    assert _request(app, "GET", f"/api/v1/experiments/{experiment_id}/runs").json()
    experiment_jobs = _request(app, "GET", f"/api/v1/experiments/{experiment_id}/jobs")
    assert experiment_jobs.status_code == 200
    assert training_job["id"] in {item["id"] for item in experiment_jobs.json()}

    cross_experiment_access = _request(
        app,
        "GET",
        "/api/v1/experiments/EXP-2099-99999/failure-analysis/options",
        params={"training_job_id": training_job["id"]},
    )
    assert cross_experiment_access.status_code == 404
    assert cross_experiment_access.json()["error"]["code"] == "experiment_not_found"

    eligibility = _request(
        app,
        "GET",
        f"/api/v1/experiments/{experiment_id}/failure-analysis/options",
        params={"training_job_id": training_job["id"]},
    )
    assert eligibility.status_code == 200, eligibility.text
    # The synthetic target is learnable from signal, so this exercises real
    # server-approved cohort analysis instead of a no-feature DummyClassifier.
    assert eligibility.json()["eligible_features"] == ["signal"]
    independent_band_error: float | None = None
    independent_complement_error: float | None = None
    if task in {"underperforming_classification", "regression_advisor"}:
        assert known_signal is not None
        training_record = jobs.get(training_job["id"])
        assert training_record is not None and training_record.result is not None
        prediction_table = pq.read_table(
            Path(str(training_record.result["package_path"]))
            / "metadata"
            / "evaluation-predictions.parquet"
        )
        heldout_positions = np.asarray(
            prediction_table["source_row_id"].to_pylist(), dtype=np.int64
        )
        heldout_signal = known_signal[heldout_positions]
        if task == "underperforming_classification":
            heldout_errors = np.asarray(
                prediction_table["actual"].to_pylist()
            ) != np.asarray(prediction_table["predicted"].to_pylist())
            known_band = (heldout_signal >= 40.0) & (heldout_signal < 50.0)
            assert int(known_band.sum()) >= 30
            independent_band_error = float(heldout_errors[known_band].mean())
            independent_complement_error = float(heldout_errors[~known_band].mean())
            assert independent_band_error >= 0.3
            assert independent_band_error > independent_complement_error + 0.2
        else:
            heldout_actual = np.asarray(prediction_table["actual"].to_pylist())
            heldout_prediction = np.asarray(
                prediction_table["predicted"].to_pylist(), dtype=float
            )
            heldout_ae = np.abs(heldout_actual - heldout_prediction)
            known_band = heldout_signal >= 80.0
            assert int(known_band.sum()) >= 30
            independent_band_error = float(heldout_ae[known_band].mean())
            independent_complement_error = float(heldout_ae[~known_band].mean())
            assert independent_band_error > independent_complement_error + 2.0
    analysis_request = {
        "training_job_id": training_job["id"],
        "selected_features": ["signal"],
        "controls": {
            "min_cohort_rows": (
                30
                if task in {"underperforming_classification", "regression_advisor"}
                else 2
            ),
            "max_findings": 5,
            "max_numeric_bins": (10 if task == "underperforming_classification" else 5),
            "max_pairwise_intersections": 0,
        },
    }
    analysis_responses = _request_concurrently(
        app,
        "POST",
        f"/api/v1/experiments/{experiment_id}/failure-analysis",
        headers={"Idempotency-Key": "failure-analysis-acceptance"},
        json=analysis_request,
    )
    assert all(response.status_code == 202 for response in analysis_responses), [
        response.text for response in analysis_responses
    ]
    analysis_job_id = analysis_responses[0].json()["id"]
    assert {response.json()["id"] for response in analysis_responses} == {
        analysis_job_id
    }
    queued_analyses = _request(
        app,
        "GET",
        f"/api/v1/experiments/{experiment_id}/failure-analysis/jobs",
        params={"training_job_id": training_job["id"]},
    ).json()
    assert queued_analyses["total"] == 1
    assert [item["id"] for item in queued_analyses["items"]] == [analysis_job_id]
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    analysis_job_record = jobs.get(analysis_job_id)
    assert analysis_job_record is not None and analysis_job_record.result is not None
    persisted_report_path = Path(
        str(analysis_job_record.result["failure_analysis_report"])
    )
    report_bytes_before_reads = persisted_report_path.read_bytes()
    analysis_results = _request_concurrently(
        app, "GET", f"/api/v1/results/failure-analysis/{analysis_job_id}"
    )
    assert all(result.status_code == 200 for result in analysis_results)
    assert all(
        result.json()["artifact"]["report_hash"]
        == analysis_results[0].json()["artifact"]["report_hash"]
        for result in analysis_results
    )
    assert persisted_report_path.read_bytes() == report_bytes_before_reads
    analysis_report = FailureAnalysisReport.model_validate(
        analysis_results[0].json()["artifact"]
    )
    training_record = jobs.get(training_job["id"])
    assert training_record is not None and training_record.result is not None
    assert analysis_report.verify_hash()
    assert analysis_report.evidence_identity.experiment_id == experiment_id
    if task == "underperforming_classification":
        expected_task = "binary_classification"
    elif task == "regression_advisor":
        expected_task = "regression"
    else:
        expected_task = task
    assert analysis_report.task == expected_task
    if task in {"regression", "regression_advisor"}:
        assert analysis_report.evidence_identity.estimator_class.endswith(".Ridge")
    else:
        assert analysis_report.evidence_identity.estimator_class.endswith(
            ".LogisticRegression"
        )
    if task == "binary_classification":
        assert analysis_report.cohort_findings
        assert any(
            any(dimension.feature == "signal" for dimension in finding.dimensions)
            for finding in analysis_report.cohort_findings
        )
        assert any(
            finding.representative_evaluation_row_ids
            for finding in analysis_report.cohort_findings
        )
    if task == "underperforming_classification":
        assert independent_band_error is not None
        assert independent_complement_error is not None
        band_findings = [
            finding
            for finding in analysis_report.cohort_findings
            if finding.metric == "error_rate"
            and any(
                dimension.feature == "signal"
                and dimension.kind == "numeric_range"
                and dimension.lower is not None
                and dimension.upper is not None
                and 35.0 <= dimension.lower <= 45.0
                and 45.0 <= dimension.upper <= 55.0
                for dimension in finding.dimensions
            )
        ]
        assert band_findings
        assert band_findings[0].minimum_support_met
        assert band_findings[0].performance >= 0.3
        assert (
            band_findings[0].performance > band_findings[0].complement_performance + 0.2
        )
    if task == "regression_advisor":
        assert independent_band_error is not None
        assert independent_complement_error is not None
        supported_signal_findings = [
            finding
            for finding in analysis_report.cohort_findings
            if finding.metric == "mean_absolute_error"
            and finding.minimum_support_met
            and finding.statistical_status != "insufficient_support"
            and any(
                dimension.feature == "signal"
                and dimension.kind == "numeric_range"
                and dimension.lower is not None
                and dimension.lower >= 75.0
                for dimension in finding.dimensions
            )
        ]
        assert supported_signal_findings
        assert supported_signal_findings[0].cohort_rows >= 30
        assert supported_signal_findings[0].absolute_difference > 2.0
        advice_request = _request(
            app,
            "POST",
            f"/api/v1/experiments/{experiment_id}/improvement-advice",
            json={
                "training_job_id": training_job["id"],
                "failure_analysis_job_id": analysis_job_id,
            },
        )
        assert advice_request.status_code == 202, advice_request.text
        advice_job = advice_request.json()
        assert worker.once()["status"] == JobStatus.SUCCEEDED.value
        advice_job_status = _request(app, "GET", f"/api/v1/jobs/{advice_job['id']}")
        assert advice_job_status.json()["status"] == "SUCCEEDED"
        advice_response = _request(app, "GET", advice_job["report_url"])
        assert advice_response.status_code == 200, advice_response.text
        advice = advice_response.json()["artifact"]
        assert advice["status"] == "available"
        assert any(
            recommendation["rule_id"] == "F1E-REGRESSION-001"
            for recommendation in advice["recommendations"]
        )
        assert advice["evidence_identity"]["training_job_id"] == training_job["id"]
        assert (
            advice["evidence_identity"]["failure_report_sha256"]
            == analysis_report.report_hash
        )
        assert (
            advice["approved_plan_identity"]
            == analysis_report.evidence_identity.approved_plan_identity
        )
        # Viewing advice has no training side effect; the plan remains approved.
        assert jobs.get(training_job["id"]) is not None
        assert (
            _request(app, "GET", f"/api/v1/plans/{plan_id}").json()["approval_status"]
            == "approved"
        )
    assert (
        analysis_report.evidence_identity.package_manifest_sha256
        == (training_record.result["package_manifest_sha256"])
    )

    assert (
        _request(
            app,
            "POST",
            f"/api/v1/jobs/{training_job['id']}/verify",
            json={"tier": "T2"},
        ).status_code
        == 422
    )

    verification_job = _request(
        app, "POST", f"/api/v1/jobs/{training_job['id']}/verify"
    ).json()
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    assert (
        _request(
            app, "GET", f"/api/v1/results/verification/{verification_job['id']}"
        ).status_code
        == 200
    )
    verification_download = _request(
        app,
        "GET",
        f"/api/v1/jobs/{verification_job['id']}/artifacts/verification-report",
    )
    assert verification_download.status_code == 200
    assert b"integrity" in verification_download.content

    prediction_job = _request(
        app,
        "POST",
        f"/api/v1/jobs/{training_job['id']}/predict",
        headers={"X-Glassbox-Upload-ID": first["upload_id"]},
    ).json()
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    predictions = _request(
        app, "GET", f"/api/v1/results/prediction/{prediction_job['id']}"
    )
    assert predictions.status_code == 200
    prediction_artifact = predictions.json()["artifact"]
    assert len(prediction_artifact["rows"]) == min(rows, 100)
    assert prediction_artifact["truncated"] is (rows > 100)
    prediction_download = _request(
        app,
        "GET",
        f"/api/v1/jobs/{prediction_job['id']}/artifacts/predictions",
    )
    assert prediction_download.status_code == 200
    assert prediction_download.headers["content-type"].startswith("text/csv")
    assert (
        "event: succeeded"
        in _request(app, "GET", f"/api/v1/jobs/{prediction_job['id']}/events").text
    )

    artifacts = _request(app, "GET", f"/api/v1/jobs/{training_job['id']}/artifacts")
    assert artifacts.status_code == 200
    artifact_document = artifacts.json()
    assert artifact_document["artifact_trust"]["status"] == "Verified"
    artifact_ids = {item["id"] for item in artifact_document["artifacts"]}
    assert {
        "training-script",
        "model-package",
        "manifest",
        "metrics",
        "configuration",
        "decision-ledger",
        "diagnostics",
        "approved-plan",
    } <= artifact_ids
    assert artifact_document["pickle_export"]["available"] is False
    queue_training = jobs.get(training_job["id"])
    assert queue_training is not None and queue_training.result is not None
    package = Path(str(queue_training.result["package_path"]))
    expected_script = (package / "source" / "training.py").read_bytes()
    script_response = _request(
        app,
        "GET",
        f"/api/v1/jobs/{training_job['id']}/artifacts/training-script",
    )
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    diagnostics_response = _request(
        app,
        "GET",
        f"/api/v1/jobs/{training_job['id']}/artifacts/diagnostics",
    )
    assert diagnostics_response.status_code == 200
    diagnostics_document = diagnostics_response.json()
    assert diagnostics_document["schema_version"] == 1
    assert diagnostics_document["provenance"]["approved_plan_identity"]
    assert diagnostics_document["partitions"]["test"]["status"] == "exact"
    assert (
        diagnostics_response.headers["x-glassbox-artifact-identity"]
        == manifest["files"]["metadata/diagnostics.json"]["sha256"]
    )
    assert script_response.status_code == 200
    assert script_response.content == expected_script
    assert script_response.headers["content-disposition"].endswith(
        'filename="training.py"'
    )
    assert (
        script_response.headers["x-glassbox-artifact-identity"]
        == manifest["files"]["source/training.py"]["sha256"]
    )

    assert training_record.result is not None
    invalidation = build_trust_event(
        training_job_id=training_job["id"],
        status="Invalidated",
        reason_code="confirmed_leakage_included_predictor",
        dataset_fingerprint=str(training_record.result["dataset_fingerprint"]),
        plan_identity=str(training_record.result["plan_identity"]),
        package_manifest_sha256=str(training_record.result["package_manifest_sha256"]),
        evidence={"confirmed_finding_ids": ["a" * 64]},
    )
    metadata.append_artifact_trust_event(invalidation)
    invalidated_artifacts = _request(
        app, "GET", f"/api/v1/jobs/{training_job['id']}/artifacts"
    ).json()
    assert invalidated_artifacts["artifact_trust"]["status"] == "Invalidated"
    options_after_invalidation = _request(
        app,
        "GET",
        f"/api/v1/experiments/{experiment_id}/failure-analysis/options",
        params={"training_job_id": training_job["id"]},
    )
    assert options_after_invalidation.status_code == 409
    assert (
        options_after_invalidation.json()["error"]["code"]
        == "training_artifact_invalidated"
    )
    comparison_runs = _request(app, "GET", "/api/v1/model-comparison-runs").json()
    assert (
        next(
            item
            for item in comparison_runs["items"]
            if item["id"] == training_job["id"]
        )["artifact_trust"]["status"]
        == "Invalidated"
    )
    archive_response = _request(
        app,
        "GET",
        f"/api/v1/jobs/{training_job['id']}/artifacts/model-package",
    )
    assert archive_response.status_code == 200
    assert archive_response.headers["x-glassbox-artifact-trust"] == "Invalidated"
    with ZipFile(BytesIO(archive_response.content)) as archive:
        assert archive.read("source/training.py") == expected_script
        assert "manifest.json" in archive.namelist()
        assert json.loads(archive.read("glassbox-artifact-trust.json"))["status"] == (
            "Invalidated"
        )
    with metadata.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE artifact_trust_events SET evidence_json = :evidence "
                "WHERE event_id = :event_id"
            ),
            {
                "evidence": '{"confirmed_finding_ids":[]}',
                "event_id": invalidation["event_id"],
            },
        )
    corrupted_history = _request(
        app, "GET", f"/api/v1/jobs/{training_job['id']}/artifacts"
    ).json()["artifact_trust"]
    assert corrupted_history["status"] == "Unverified"
    assert corrupted_history["evidence_integrity"] == "invalid"
    assert corrupted_history["eligible_for_analysis"] is False
    corrupted_options = _request(
        app,
        "GET",
        f"/api/v1/experiments/{experiment_id}/failure-analysis/options",
        params={"training_job_id": training_job["id"]},
    )
    assert corrupted_options.status_code == 409
    assert corrupted_options.json()["error"]["code"] == (
        "training_artifact_trust_invalid"
    )
    assert (
        _request(
            app,
            "GET",
            f"/api/v1/jobs/{training_job['id']}/artifacts/not-an-artifact",
        ).status_code
        == 404
    )
    script_path = package / "source" / "training.py"
    try:
        script_path.unlink()
        missing = _request(
            app,
            "GET",
            f"/api/v1/jobs/{training_job['id']}/artifacts/training-script",
        )
        assert missing.status_code == 409
        assert missing.json()["error"]["code"] == "package_integrity_failure"
        script_path.write_bytes(expected_script + b"# changed\n")
        corrupted = _request(
            app,
            "GET",
            f"/api/v1/jobs/{training_job['id']}/artifacts/training-script",
        )
        assert corrupted.status_code == 409
        assert corrupted.json()["error"]["code"] == "package_integrity_failure"
    finally:
        script_path.write_bytes(expected_script)
    assert (
        hashlib.sha256(expected_script).hexdigest()
        == manifest["files"]["source/training.py"]["sha256"]
    )
    metadata.close()

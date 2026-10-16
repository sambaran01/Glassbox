"""HTTP orchestration executes the same allowlisted worker/core workflows."""

from __future__ import annotations

import asyncio
import hashlib
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest
from fastapi import FastAPI

from glassbox.api.app import create_app
from glassbox.api.config import ServiceConfig
from glassbox.core.settings import Settings
from glassbox.orchestration.jobs import JobStatus
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.sqlite_jobs import SQLiteJobQueue
from glassbox.orchestration.worker import WorkerRuntime


def _request(app: FastAPI, method: str, path: str, **kwargs: object) -> httpx.Response:
    async def send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


@pytest.mark.slow
def test_http_upload_to_approved_training_and_prediction(tmp_path: Path) -> None:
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
    csv_bytes = (
        "feature,target\n" + "".join(f"{index},{index % 2}\n" for index in range(80))
    ).encode()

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
    assert ingestion_result.json()["dataset"]["rows"] == 80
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
    assert len(predictions.json()["artifact"]["rows"]) == 80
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
    archive_response = _request(
        app,
        "GET",
        f"/api/v1/jobs/{training_job['id']}/artifacts/model-package",
    )
    assert archive_response.status_code == 200
    with ZipFile(BytesIO(archive_response.content)) as archive:
        assert archive.read("source/training.py") == expected_script
        assert "manifest.json" in archive.namelist()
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

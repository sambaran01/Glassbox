"""HTTP orchestration executes the same allowlisted worker/core workflows."""

from __future__ import annotations

import asyncio
from pathlib import Path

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
    assert (
        "event: succeeded"
        in _request(app, "GET", f"/api/v1/jobs/{prediction_job['id']}/events").text
    )
    metadata.close()

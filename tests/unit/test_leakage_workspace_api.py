from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from tests.unit.test_leakage_decisions import _workflow

from glassbox.api.app import create_app
from glassbox.api.config import ServiceConfig
from glassbox.core.settings import Settings
from glassbox.orchestration.jobs import JobQueue, JobStatus
from glassbox.orchestration.worker import WorkerRuntime
from glassbox.plans.schema import load_plan, plan_identity


def _request(app: FastAPI, method: str, path: str, **kwargs: Any) -> httpx.Response:
    async def send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def _register_generated_plan_job(
    *, home: Path, queue: JobQueue, dataset_fingerprint: str, plan_path: Path
) -> str:
    submitted = queue.submit(
        "plan",
        {"schema_version": 1, "dataset_prefix": dataset_fingerprint[:12]},
    )
    claimed = queue.claim("test-plan-generator", lease_seconds=30)
    assert claimed is not None and claimed.id == submitted.id
    queue.complete(submitted.id, "test-plan-generator", {})
    destination = home / "plans" / f"{submitted.id}.yaml"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(plan_path, destination)
    return submitted.id


def test_project_plan_scan_review_and_existing_approval_workflow(
    tmp_path: Path,
) -> None:
    home, metadata, queue, project_id, _, fixture_plan_id = _workflow(tmp_path)
    original_plan_path = home / "plans" / f"{fixture_plan_id}.yaml"
    original_plan_bytes = original_plan_path.read_bytes()
    base_plan = load_plan(original_plan_path)
    selected_plan_id = _register_generated_plan_job(
        home=home,
        queue=queue,
        dataset_fingerprint=base_plan.dataset.fingerprint,
        plan_path=original_plan_path,
    )
    app = create_app(
        ServiceConfig(settings=Settings(home=home, _env_file=None)),
        queue=queue,
        metadata=metadata,
    )
    root = f"/api/v1/projects/{project_id}"

    plans = _request(app, "GET", f"{root}/plans")
    assert plans.status_code == 200
    option = next(
        item for item in plans.json()["items"] if item["plan_id"] == selected_plan_id
    )
    selected = _request(
        app,
        "POST",
        f"{root}/plans/select",
        json={
            "plan_id": selected_plan_id,
            "plan_identity": option["plan_identity"],
            "expected_current_identity": None,
        },
    )
    assert selected.status_code == 200, selected.text
    assert selected.json()["current_plan_id"] == selected_plan_id

    training_runs = _request(app, "GET", f"{root}/leakage/training-runs")
    assert training_runs.status_code == 200, training_runs.text
    assert training_runs.json()["items"] == []
    assert training_runs.json()["results_limited"] is False
    assert training_runs.json()["candidate_limit"] == 100
    fabricated_run = _request(
        app,
        "POST",
        f"{root}/leakage/scans",
        json={"training_job_id": "9" * 32},
    )
    assert fabricated_run.status_code == 409
    assert (
        fabricated_run.json()["error"]["code"] == "execution_provenance_unavailable"
    ), fabricated_run.text

    submitted = _request(
        app,
        "POST",
        f"{root}/leakage/scans",
        headers={"Idempotency-Key": "workspace-scan-1"},
        json={},
    )
    assert submitted.status_code == 202, submitted.text
    scan_id = submitted.json()["id"]
    outcome = WorkerRuntime(
        queue,
        Settings(home=home, memory_gb=2, threads=1, time_minutes=2, _env_file=None),
    ).once()
    assert outcome["status"] == JobStatus.SUCCEEDED.value, outcome

    summary = _request(app, "GET", f"{root}/leakage/scans/{scan_id}")
    assert summary.status_code == 200, summary.text
    assert summary.json()["coverage_complete"] is False
    assert (
        summary.json()["verification_provenance"]["execution_evidence"]["status"]
        == "unsupported"
    )
    findings = _request(app, "GET", f"{root}/leakage/scans/{scan_id}/findings")
    assert findings.status_code == 200, findings.text
    finding = next(
        item
        for item in findings.json()["items"]
        if item["detector"] == "target_arithmetic_identity"
        and set(item["columns"]) == {"left", "right"}
    )

    preview = _request(
        app,
        "POST",
        f"{root}/leakage/scans/{scan_id}/plan-preview",
        json={
            "finding_id": finding["finding_id"],
            "decision": "exclude_features",
            "selected_columns": ["left", "right"],
        },
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["requires_approval"] is True
    assert preview.json()["base_plan_identity"] == plan_identity(base_plan)
    assert any(
        change["path"].endswith(
            "configurations.random_forest.preprocessing.included_columns"
        )
        for change in preview.json()["changes"]
    )

    decision_response = _request(
        app,
        "POST",
        f"{root}/leakage/scans/{scan_id}/decisions",
        headers={"Idempotency-Key": "workspace-decision-1"},
        json={
            "finding_id": finding["finding_id"],
            "decision": "exclude_features",
            "selected_columns": ["left", "right"],
            "reason": "The prediction service does not receive these inputs.",
        },
    )
    assert decision_response.status_code == 201, decision_response.text
    decision = decision_response.json()
    assert original_plan_path.read_bytes() == original_plan_bytes
    revision_response = _request(
        app, "GET", f"{root}/leakage/decisions/{decision['decision_id']}/plan"
    )
    assert revision_response.status_code == 200, revision_response.text
    revision = revision_response.json()
    assert revision["approval_status"] == "pending"
    assert revision["plan"]["approval"]["status"] == "pending"
    active = revision["plan"]["configurations"]["random_forest"]["preprocessing"][
        "included_columns"
    ]
    assert "left" not in active and "right" not in active
    assert "context" in active

    approval = _request(
        app,
        "POST",
        f"{root}/leakage/decisions/{decision['decision_id']}/approve",
        json={"plan_identity": revision["plan_identity"]},
    )
    assert approval.status_code == 202, approval.text
    approval_job = queue.get(approval.json()["id"])
    assert approval_job is not None and approval_job.kind == "plan_approval"
    approved = WorkerRuntime(
        queue,
        Settings(home=home, memory_gb=2, threads=1, time_minutes=2, _env_file=None),
    ).once()
    assert approved["status"] == JobStatus.SUCCEEDED.value, approved
    refreshed = _request(
        app, "GET", f"{root}/leakage/decisions/{decision['decision_id']}/plan"
    )
    assert refreshed.json()["approval_status"] == "approved"
    history = _request(app, "GET", f"{root}/leakage/decisions")
    assert history.status_code == 200
    assert history.json()["items"][0]["decision_id"] == decision["decision_id"]
    assert history.json()["items"][0]["ledger_run_id"] == scan_id
    assert original_plan_path.read_bytes() == original_plan_bytes
    metadata.close()


def test_plan_selection_rejects_stale_identity_and_unregistered_plan(
    tmp_path: Path,
) -> None:
    home, metadata, queue, project_id, _, fixture_plan_id = _workflow(tmp_path)
    plan_path = home / "plans" / f"{fixture_plan_id}.yaml"
    plan = load_plan(plan_path)
    registered_plan_id = _register_generated_plan_job(
        home=home,
        queue=queue,
        dataset_fingerprint=plan.dataset.fingerprint,
        plan_path=plan_path,
    )
    app = create_app(
        ServiceConfig(settings=Settings(home=home, _env_file=None)),
        queue=queue,
        metadata=metadata,
    )
    root = f"/api/v1/projects/{project_id}"
    stale = _request(
        app,
        "POST",
        f"{root}/plans/select",
        json={
            "plan_id": registered_plan_id,
            "plan_identity": "0" * 64,
            "expected_current_identity": None,
        },
    )
    assert stale.status_code == 409
    second_plan_id = _register_generated_plan_job(
        home=home,
        queue=queue,
        dataset_fingerprint=plan.dataset.fingerprint,
        plan_path=plan_path,
    )
    first_selection = _request(
        app,
        "POST",
        f"{root}/plans/select",
        json={
            "plan_id": registered_plan_id,
            "plan_identity": plan_identity(plan),
            "expected_current_identity": None,
        },
    )
    assert first_selection.status_code == 200, first_selection.text
    competing = _request(
        app,
        "POST",
        f"{root}/plans/select",
        json={
            "plan_id": second_plan_id,
            "plan_identity": plan_identity(plan),
            "expected_current_identity": None,
        },
    )
    assert competing.status_code == 409
    explicit_switch = _request(
        app,
        "POST",
        f"{root}/plans/select",
        json={
            "plan_id": second_plan_id,
            "plan_identity": plan_identity(plan),
            "expected_current_identity": plan_identity(plan),
        },
    )
    assert explicit_switch.status_code == 200, explicit_switch.text
    unknown = _request(
        app,
        "POST",
        f"{root}/plans/select",
        json={
            "plan_id": "f" * 32,
            "plan_identity": plan_identity(plan),
            "expected_current_identity": None,
        },
    )
    assert unknown.status_code == 422
    metadata.close()

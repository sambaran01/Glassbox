from __future__ import annotations

from pathlib import Path

import pytest
from tests.integration import test_postgres_jobs
from tests.unit.test_leakage_decisions import _workflow
from tests.unit.test_leakage_workspace_api import _register_generated_plan_job

from glassbox.api.app import create_app
from glassbox.api.config import ServiceConfig
from glassbox.core.settings import Settings
from glassbox.orchestration.jobs import JobStatus
from glassbox.orchestration.postgres_jobs import PostgreSQLJobQueue
from glassbox.orchestration.worker import WorkerRuntime
from glassbox.plans.schema import load_plan

pytestmark = pytest.mark.postgresql
_api_request = test_postgres_jobs._api_request
postgres_url = test_postgres_jobs.postgres_url


def test_postgres_queue_runs_project_leakage_correction_api(
    tmp_path: Path, postgres_url: str
) -> None:
    queue = PostgreSQLJobQueue.connect(postgres_url)
    home, metadata, _, project_id, _, fixture_plan_id = _workflow(tmp_path, queue=queue)
    source_plan_path = home / "plans" / f"{fixture_plan_id}.yaml"
    source_plan = load_plan(source_plan_path)
    base_bytes = source_plan_path.read_bytes()
    plan_id = _register_generated_plan_job(
        home=home,
        queue=queue,
        dataset_fingerprint=source_plan.dataset.fingerprint,
        plan_path=source_plan_path,
    )
    app = create_app(
        ServiceConfig(
            settings=Settings(
                home=home,
                job_backend="postgresql",
                database_url=postgres_url,
                memory_gb=2,
                threads=1,
                time_minutes=2,
                _env_file=None,
            )
        ),
        queue=queue,
        metadata=metadata,
    )
    root = f"/api/v1/projects/{project_id}"
    options = _api_request(app, "GET", f"{root}/plans").json()["items"]
    plan_option = next(item for item in options if item["plan_id"] == plan_id)
    selection = _api_request(
        app,
        "POST",
        f"{root}/plans/select",
        json={
            "plan_id": plan_id,
            "plan_identity": plan_option["plan_identity"],
            "expected_current_identity": None,
        },
    )
    assert selection.status_code == 200, selection.text

    scan_job = _api_request(
        app,
        "POST",
        f"{root}/leakage/scans",
        headers={"Idempotency-Key": "postgres-project-scan"},
        json={},
    )
    assert scan_job.status_code == 202, scan_job.text
    scan_id = scan_job.json()["id"]
    outcome = WorkerRuntime(
        queue,
        Settings(
            home=home,
            job_backend="postgresql",
            database_url=postgres_url,
            memory_gb=2,
            threads=1,
            time_minutes=2,
            _env_file=None,
        ),
    ).once()
    assert outcome["status"] == JobStatus.SUCCEEDED.value, outcome
    detail = _api_request(app, "GET", f"{root}/leakage/scans/{scan_id}")
    assert detail.status_code == 200, detail.text
    finding_response = _api_request(
        app, "GET", f"{root}/leakage/scans/{scan_id}/findings"
    )
    assert finding_response.status_code == 200, finding_response.text
    finding = next(
        row
        for row in finding_response.json()["items"]
        if row["detector"] == "target_arithmetic_identity"
        and set(row["columns"]) == {"left", "right"}
    )
    preview = _api_request(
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
    decision = _api_request(
        app,
        "POST",
        f"{root}/leakage/scans/{scan_id}/decisions",
        headers={"Idempotency-Key": "postgres-project-exclusion"},
        json={
            "finding_id": finding["finding_id"],
            "decision": "exclude_features",
            "selected_columns": ["left", "right"],
        },
    )
    assert decision.status_code == 201, decision.text
    decision_id = decision.json()["decision_id"]
    revision = _api_request(app, "GET", f"{root}/leakage/decisions/{decision_id}/plan")
    assert revision.status_code == 200, revision.text
    assert revision.json()["approval_status"] == "pending"
    assert source_plan_path.read_bytes() == base_bytes
    approval = _api_request(
        app,
        "POST",
        f"{root}/leakage/decisions/{decision_id}/approve",
        json={"plan_identity": preview.json()["proposed_plan_identity"]},
    )
    assert approval.status_code == 202, approval.text
    completed = WorkerRuntime(
        queue,
        Settings(
            home=home,
            job_backend="postgresql",
            database_url=postgres_url,
            memory_gb=2,
            threads=1,
            time_minutes=2,
            _env_file=None,
        ),
    ).once()
    assert completed["status"] == JobStatus.SUCCEEDED.value, completed
    final = _api_request(app, "GET", f"{root}/leakage/decisions/{decision_id}/plan")
    assert final.json()["approval_status"] == "approved"
    decisions = _api_request(app, "GET", f"{root}/leakage/decisions")
    assert decisions.json()["items"][0]["decision_id"] == decision_id
    assert source_plan_path.read_bytes() == base_bytes
    metadata.close()
    queue.close()

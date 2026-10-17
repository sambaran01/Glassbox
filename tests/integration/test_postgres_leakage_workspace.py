from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from tests.integration import test_postgres_jobs
from tests.unit.test_leakage_decisions import _workflow
from tests.unit.test_leakage_workspace_api import _register_generated_plan_job

from glassbox.api.app import create_app
from glassbox.api.config import ServiceConfig
from glassbox.core.settings import Settings
from glassbox.orchestration import leakage_decisions as leakage_decisions_module
from glassbox.orchestration.jobs import JobStatus
from glassbox.orchestration.leakage_decisions import (
    LeakageDecisionRequest,
    record_leakage_decision,
)
from glassbox.orchestration.leakage_workspace import current_project_plan
from glassbox.orchestration.metadata.migration import (
    migrate_sqlite_metadata_to_postgresql,
)
from glassbox.orchestration.postgres_jobs import PostgreSQLJobQueue
from glassbox.orchestration.worker import WorkerRuntime
from glassbox.plans.schema import load_plan

pytestmark = pytest.mark.postgresql
_api_request = test_postgres_jobs._api_request
postgres_url = test_postgres_jobs.postgres_url


def test_postgres_queue_runs_project_leakage_correction_api(
    tmp_path: Path, postgres_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue = PostgreSQLJobQueue.connect(postgres_url)
    home, sqlite_metadata, _, project_id, _, fixture_plan_id = _workflow(
        tmp_path, queue=queue
    )
    sqlite_metadata.close()
    migrated = migrate_sqlite_metadata_to_postgresql(
        sqlite_path=home / "glassbox.db", database_url=postgres_url, apply=True
    )
    assert sum(table.rows_to_copy for table in migrated.tables) > 0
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
    )
    metadata = app.state.metadata
    root = f"/api/v1/projects/{project_id}"
    options = _api_request(app, "GET", f"{root}/plans").json()["items"]
    plan_option = next(item for item in options if item["plan_id"] == plan_id)

    def select_plan(_: int):
        return _api_request(
            app,
            "POST",
            f"{root}/plans/select",
            json={
                "plan_id": plan_id,
                "plan_identity": plan_option["plan_identity"],
                "expected_current_identity": None,
            },
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        selections = list(executor.map(select_plan, range(2)))
    assert [selection.status_code for selection in selections] == [200, 200]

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
    rollback_request = LeakageDecisionRequest(
        project_id=project_id,
        scan_id=scan_id,
        finding_id=str(finding["finding_id"]),
        base_plan_id=plan_id,
        base_plan_identity=str(plan_option["plan_identity"]),
        decision="exclude_features",
        selected_columns=("left", "right"),
        idempotency_key="postgres-rollback-injection",
    )

    def fail_revision_publication(*args: object, **kwargs: object) -> bool:
        raise RuntimeError("injected plan publication failure")

    with monkeypatch.context() as patch:
        patch.setattr(
            leakage_decisions_module,
            "_publish_proposed_plan",
            fail_revision_publication,
        )
        with pytest.raises(RuntimeError, match="injected plan publication failure"):
            record_leakage_decision(
                home=home,
                jobs=queue,
                metadata=metadata,
                request=rollback_request,
            )
    assert current_project_plan(metadata, project_id) == {
        "plan_id": plan_id,
        "plan_identity": plan_option["plan_identity"],
        "revision_id": None,
    }
    assert metadata.get_run(scan_id) is None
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
    retry_request = LeakageDecisionRequest(
        project_id=project_id,
        scan_id=scan_id,
        finding_id=str(finding["finding_id"]),
        base_plan_id=plan_id,
        base_plan_identity=str(plan_option["plan_identity"]),
        decision="exclude_features",
        selected_columns=("left", "right"),
        idempotency_key="postgres-project-exclusion",
    )

    def retry_decision(_: int):
        return record_leakage_decision(
            home=home,
            jobs=queue,
            metadata=metadata,
            request=retry_request,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        retries = list(executor.map(retry_decision, range(2)))
    assert [result.decision_id for result in retries] == [decision_id, decision_id]
    with pytest.raises(
        ValueError, match="idempotency key belongs to a different request"
    ):
        record_leakage_decision(
            home=home,
            jobs=queue,
            metadata=metadata,
            request=retry_request.model_copy(update={"reason": "changed payload"}),
        )
    stale_decision = _api_request(
        app,
        "POST",
        f"{root}/leakage/scans/{scan_id}/decisions",
        headers={"Idempotency-Key": "postgres-stale-correction"},
        json={
            "finding_id": finding["finding_id"],
            "decision": "exclude_features",
            "selected_columns": ["left", "right"],
        },
    )
    assert stale_decision.status_code == 409
    assert stale_decision.json()["error"]["code"] == "stale_scan_conflict"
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

    restarted_app = create_app(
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
    )
    restarted_project = _api_request(
        restarted_app, "GET", f"/api/v1/projects/{project_id}"
    )
    assert restarted_project.status_code == 200, restarted_project.text
    restarted_decisions = _api_request(
        restarted_app, "GET", f"/api/v1/projects/{project_id}/leakage/decisions"
    )
    assert restarted_decisions.json()["items"][0]["decision_id"] == decision_id
    restarted_app.state.metadata.close()
    queue.close()

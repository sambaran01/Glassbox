from __future__ import annotations

import asyncio
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import FastAPI
from starlette.requests import Request

from glassbox.api.app import create_app
from glassbox.api.config import ServiceConfig
from glassbox.core.settings import Settings
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.sqlite_jobs import SQLiteJobQueue
from glassbox.orchestration.worker import validate_job_payload

_PUBLIC_DEMO_HEADERS = {
    "X-Glassbox-Authenticated-User": "invite-one",
    "X-Glassbox-Expected-Origin": "https://glassbox.test",
    "Origin": "https://glassbox.test",
}


@pytest.fixture
def api_client(tmp_path: Path) -> Iterator[tuple[FastAPI, Path]]:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    queue = SQLiteJobQueue(metadata.engine)
    app = create_app(
        ServiceConfig(settings=settings, sse_poll_seconds=0.1),
        queue=queue,
        metadata=metadata,
    )
    yield app, settings.home
    metadata.close()


def _request(app: FastAPI, method: str, path: str, **kwargs: object) -> httpx.Response:
    async def send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def _sse_first_frame(app: FastAPI, job_id: str) -> str:
    async def read_frame() -> str:
        route = next(
            route for route in app.routes if getattr(route, "name", "") == "job_events"
        )

        async def receive() -> dict[str, object]:
            return {"type": "http.request", "body": b"", "more_body": False}

        request = Request(
            {
                "type": "http",
                "method": "GET",
                "path": f"/api/v1/jobs/{job_id}/events",
                "headers": [],
                "app": app,
            },
            receive,
        )
        response = await route.endpoint(job_id, request, None)
        frame = await response.body_iterator.__anext__()
        await response.body_iterator.aclose()
        return str(frame)

    return asyncio.run(read_frame())


def test_health_readiness_and_job_lifecycle(
    api_client: tuple[FastAPI, Path],
) -> None:
    app, home = api_client
    assert _request(app, "GET", "/api/v1/health").json() == {
        "status": "ok",
        "service": "glassbox",
    }
    assert _request(app, "GET", "/api/v1/ready").status_code == 200
    source = home / "uploads" / "input.csv"
    source.write_text("x,y\n1,0\n2,1\n", encoding="utf-8")
    created = _request(
        app,
        "POST",
        "/api/v1/jobs",
        headers={"Idempotency-Key": "same-input"},
        json={
            "kind": "ingest",
            "payload": {"schema_version": 1, "input_path": str(source)},
        },
    )
    assert created.status_code == 202
    job_id = created.json()["id"]
    assert created.json()["status_url"] == f"/api/v1/jobs/{job_id}"
    duplicate = _request(
        app,
        "POST",
        "/api/v1/jobs",
        headers={"Idempotency-Key": "same-input"},
        json={
            "kind": "ingest",
            "payload": {"schema_version": 1, "input_path": str(source)},
        },
    )
    assert duplicate.json()["id"] == job_id
    conflicting = _request(
        app,
        "POST",
        "/api/v1/jobs",
        headers={"Idempotency-Key": "same-input"},
        json={
            "kind": "ingest",
            "payload": {
                "schema_version": 1,
                "input_path": str(home / "uploads" / "different.csv"),
            },
        },
    )
    assert conflicting.status_code == 409
    assert conflicting.json()["error"]["code"] == "idempotency_conflict"
    assert _request(app, "GET", "/api/v1/jobs").json()[0]["id"] == job_id
    assert _request(app, "GET", f"/api/v1/jobs/{job_id}").status_code == 200
    queue = app.state.queue
    claimed = queue.claim("api-test-worker")
    assert claimed is not None and claimed.id == job_id
    queue.heartbeat(
        job_id,
        "api-test-worker",
        {"schema_version": 1, "stage": "ingest", "status": "running", "attempt": 1},
    )
    progress_event = _sse_first_frame(app, job_id)
    assert "event: snapshot" in progress_event
    assert '"stage":"ingest"' in progress_event
    assert (
        _request(app, "POST", f"/api/v1/jobs/{job_id}/cancel").json()["status"]
        == "RUNNING"
    )
    queue.acknowledge_cancellation(job_id, "api-test-worker")
    events = _request(app, "GET", f"/api/v1/jobs/{job_id}/events")
    assert "event: cancelled" in events.text
    event_id = events.text.splitlines()[0].removeprefix("id: ")
    replay = _request(
        app, "GET", f"/api/v1/jobs/{job_id}/events", headers={"Last-Event-ID": event_id}
    )
    assert "event: cancelled" not in replay.text
    assert ": heartbeat" in replay.text
    assert _request(app, "GET", f"/api/v1/jobs/{'0' * 32}").status_code == 404
    restarted_metadata = SQLiteMetadataStore(home / "glassbox.db")
    restarted_app = create_app(
        ServiceConfig(settings=Settings(home=home)),
        queue=SQLiteJobQueue(restarted_metadata.engine),
        metadata=restarted_metadata,
    )
    assert (
        _request(restarted_app, "GET", f"/api/v1/jobs/{job_id}").json()["status"]
        == "CANCELLED"
    )
    restarted_metadata.close()


def test_submission_validation_and_home_boundary(
    api_client: tuple[FastAPI, Path],
) -> None:
    app, home = api_client
    bad_kind = _request(
        app,
        "POST",
        "/api/v1/jobs",
        json={"kind": "shell", "payload": {"schema_version": 1}},
    )
    assert bad_kind.status_code == 422
    assert bad_kind.json()["error"]["code"] == "invalid_job_payload"
    outside = _request(
        app,
        "POST",
        "/api/v1/jobs",
        json={
            "kind": "ingest",
            "payload": {
                "schema_version": 1,
                "input_path": str(home.parent / "outside.csv"),
            },
        },
    )
    assert outside.status_code == 422
    assert _request(app, "GET", "/api/v1/ready").status_code == 200


def test_csv_upload_is_bounded_and_queues_ingestion(
    tmp_path: Path,
) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    queue = SQLiteJobQueue(metadata.engine)
    app = create_app(
        ServiceConfig(settings=settings, upload_limit_bytes=64),
        queue=queue,
        metadata=metadata,
    )
    response = _request(
        app,
        "POST",
        "/api/v1/datasets/upload",
        files={"file": ("..\\..\\small.csv", b"x,y\n1,0\n2,1\n", "text/csv")},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["size_bytes"] == len(b"x,y\n1,0\n2,1\n")
    assert len(body["sha256"]) == 64
    stored = list((settings.home / "uploads").iterdir())
    assert len(stored) == 1
    assert stored[0].name.endswith(".csv")
    assert ".." not in stored[0].name

    too_large = _request(
        app,
        "POST",
        "/api/v1/datasets/upload",
        files={"file": ("big.csv", b"x" * 100, "text/csv")},
    )
    assert too_large.status_code == 413
    assert len(list((settings.home / "uploads").iterdir())) == 1
    unsupported = _request(
        app,
        "POST",
        "/api/v1/datasets/upload",
        files={"file": ("input.exe", b"x", "application/octet-stream")},
    )
    assert unsupported.status_code == 422
    metadata.close()


def test_parquet_upload_is_accepted_and_published(tmp_path: Path) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    queue = SQLiteJobQueue(metadata.engine)
    app = create_app(
        ServiceConfig(settings=settings, upload_limit_bytes=1024 * 1024),
        queue=queue,
        metadata=metadata,
    )
    stream = BytesIO()
    pq.write_table(pa.table({"feature": [1, 2, 3]}), stream)
    response = _request(
        app,
        "POST",
        "/api/v1/datasets/upload",
        files={"file": ("data.parquet", stream.getvalue(), "application/octet-stream")},
    )
    assert response.status_code == 202
    files = list((settings.home / "uploads").glob("*.parquet"))
    assert len(files) == 1
    assert response.json()["ingestion_job"]["kind"] == "ingest"
    metadata.close()


def test_public_demo_requires_proxy_identity_and_keeps_health_private_mode_safe(
    tmp_path: Path,
) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    queue = SQLiteJobQueue(metadata.engine)
    app = create_app(
        ServiceConfig(settings=settings, public_demo_mode=True),
        queue=queue,
        metadata=metadata,
    )

    assert _request(app, "GET", "/api/v1/health").status_code == 200
    assert _request(app, "GET", "/api/v1/ready").status_code == 200
    assert _request(app, "GET", "/api/v1/jobs").status_code == 401
    assert (
        _request(
            app,
            "GET",
            "/api/v1/jobs",
            headers=_PUBLIC_DEMO_HEADERS,
        ).status_code
        == 200
    )
    metadata.close()


def test_public_demo_rejects_generated_execution_and_pickle_workflows(
    tmp_path: Path,
) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    app = create_app(
        ServiceConfig(settings=settings, public_demo_mode=True),
        queue=SQLiteJobQueue(metadata.engine),
        metadata=metadata,
    )
    headers = _PUBLIC_DEMO_HEADERS
    blocked_requests = [
        (
            "POST",
            "/api/v1/jobs",
            {"json": {"kind": "training", "payload": {"schema_version": 1}}},
        ),
        ("POST", f"/api/v1/plans/{'a' * 32}/training", {}),
        (
            "POST",
            f"/api/v1/jobs/{'b' * 32}/verify",
            {"json": {"execute_generated_code": True}},
        ),
        ("POST", f"/api/v1/jobs/{'c' * 32}/predict", {}),
        ("POST", "/api/v1/experiments/demo/failure-analysis/jobs", {}),
    ]

    for method, path, kwargs in blocked_requests:
        response = _request(app, method, path, headers=headers, **kwargs)
        assert response.status_code == 403, path
        assert response.json()["error"]["code"] == "public_demo_execution_disabled"
    metadata.close()


def test_public_demo_denies_unlisted_write_endpoints(
    tmp_path: Path,
) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    app = create_app(
        ServiceConfig(settings=settings, public_demo_mode=True),
        queue=SQLiteJobQueue(metadata.engine),
        metadata=metadata,
    )
    headers = _PUBLIC_DEMO_HEADERS

    for path in (
        f"/api/v1/projects/{'a' * 32}/leakage/scans",
        "/api/v1/experiments/demo/model-comparisons",
        "/api/v1/experiments/demo/improvement-advice",
    ):
        response = _request(app, "POST", path, headers=headers, json={})
        assert response.status_code == 403, path
        assert response.json()["error"]["code"] == "public_demo_execution_disabled"
    metadata.close()


def test_public_demo_rejects_cross_origin_writes(tmp_path: Path) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    app = create_app(
        ServiceConfig(settings=settings, public_demo_mode=True),
        queue=SQLiteJobQueue(metadata.engine),
        metadata=metadata,
    )

    response = _request(
        app,
        "POST",
        "/api/v1/projects",
        headers={**_PUBLIC_DEMO_HEADERS, "Origin": "https://attacker.example"},
        json={},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "public_demo_origin_rejected"
    metadata.close()


def test_public_demo_rate_limits_requests_per_allowlisted_user(
    tmp_path: Path,
) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    app = create_app(
        ServiceConfig(
            settings=settings,
            public_demo_mode=True,
            public_demo_requests_per_minute=2,
        ),
        queue=SQLiteJobQueue(metadata.engine),
        metadata=metadata,
    )
    headers = _PUBLIC_DEMO_HEADERS

    assert _request(app, "GET", "/api/v1/jobs", headers=headers).status_code == 200
    assert _request(app, "GET", "/api/v1/jobs", headers=headers).status_code == 200
    limited = _request(app, "GET", "/api/v1/jobs", headers=headers)
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"
    metadata.close()


def test_public_demo_admits_only_one_active_background_job(
    tmp_path: Path,
) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    queue = SQLiteJobQueue(metadata.engine)
    app = create_app(
        ServiceConfig(settings=settings, public_demo_mode=True),
        queue=queue,
        metadata=metadata,
    )
    headers = _PUBLIC_DEMO_HEADERS
    first_path = settings.home / "uploads" / "first.csv"
    second_path = settings.home / "uploads" / "second.csv"
    first_path.write_text("x,y\n1,0\n", encoding="utf-8")
    second_path.write_text("x,y\n2,1\n", encoding="utf-8")

    first = _request(
        app,
        "POST",
        "/api/v1/jobs",
        headers=headers,
        json={
            "kind": "ingest",
            "payload": {"schema_version": 1, "input_path": str(first_path)},
        },
    )
    second = _request(
        app,
        "POST",
        "/api/v1/jobs",
        headers=headers,
        json={
            "kind": "ingest",
            "payload": {"schema_version": 1, "input_path": str(second_path)},
        },
    )

    assert first.status_code == 202
    assert second.status_code == 429
    assert len(queue.list(limit=10)) == 1
    metadata.close()


def test_public_demo_rejects_eda_budget_above_worker_limits(tmp_path: Path) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    app = create_app(
        ServiceConfig(settings=settings, public_demo_mode=True),
        queue=SQLiteJobQueue(metadata.engine),
        metadata=metadata,
    )

    response = _request(
        app,
        "POST",
        "/api/v1/jobs",
        headers=_PUBLIC_DEMO_HEADERS,
        json={
            "kind": "eda",
            "payload": {
                "schema_version": 1,
                "dataset_prefix": "a" * 8,
                "analyzers": ["numeric_univariate"],
                "memory_gb": 8,
                "threads": 8,
                "time_minutes": 120,
            },
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "public_demo_resource_limit"
    metadata.close()


def test_public_demo_rejects_csv_above_row_limit_before_ingest(
    tmp_path: Path,
) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    queue = SQLiteJobQueue(metadata.engine)
    app = create_app(
        ServiceConfig(
            settings=settings,
            public_demo_mode=True,
            public_demo_max_dataset_rows=2,
            upload_limit_bytes=1024,
        ),
        queue=queue,
        metadata=metadata,
    )

    response = _request(
        app,
        "POST",
        "/api/v1/datasets/upload",
        headers=_PUBLIC_DEMO_HEADERS,
        files={"file": ("small.csv", b"x,y\n1,0\n2,1\n3,0\n", "text/csv")},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "dataset_rows_exceeded"
    assert queue.list(limit=10) == []
    assert list((settings.home / "uploads").iterdir()) == []
    metadata.close()


def test_public_demo_rejects_csv_above_column_limit_before_ingest(
    tmp_path: Path,
) -> None:
    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    queue = SQLiteJobQueue(metadata.engine)
    app = create_app(
        ServiceConfig(
            settings=settings,
            public_demo_mode=True,
            public_demo_max_dataset_columns=2,
        ),
        queue=queue,
        metadata=metadata,
    )

    response = _request(
        app,
        "POST",
        "/api/v1/datasets/upload",
        headers=_PUBLIC_DEMO_HEADERS,
        files={"file": ("wide.csv", b"a,b,c\n1,2,3\n", "text/csv")},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "dataset_columns_exceeded"
    assert queue.list(limit=10) == []
    assert list((settings.home / "uploads").iterdir()) == []
    metadata.close()


def test_upload_rejects_content_extension_mismatch(
    api_client: tuple[FastAPI, Path],
) -> None:
    app, home = api_client
    response = _request(
        app,
        "POST",
        "/api/v1/datasets/upload",
        files={"file": ("data.parquet", b"a,b\n1,2\n", "application/octet-stream")},
    )
    assert response.status_code == 422
    assert list((home / "uploads").iterdir()) == []


def test_service_config_rejects_wildcard_credentials() -> None:
    with pytest.raises(ValueError, match="wildcard"):
        ServiceConfig(
            settings=Settings(), cors_origins=("*",), cors_allow_credentials=True
        )


def test_plan_job_payload_validates_explicit_exclusions() -> None:
    payload = validate_job_payload(
        "plan",
        {
            "schema_version": 1,
            "dataset_prefix": "a" * 12,
            "target": "target",
            "exclude_columns": ["post_outcome", "identifier"],
        },
    )
    assert payload["exclude_columns"] == ["post_outcome", "identifier"]

    with pytest.raises(ValueError, match="duplicates"):
        validate_job_payload(
            "plan",
            {
                "schema_version": 1,
                "dataset_prefix": "a" * 12,
                "target": "target",
                "exclude_columns": ["feature", "feature"],
            },
        )

    with pytest.raises(ValueError, match="target cannot be excluded"):
        validate_job_payload(
            "plan",
            {
                "schema_version": 1,
                "dataset_prefix": "a" * 12,
                "target": "target",
                "exclude_columns": ["target"],
            },
        )


def test_readiness_reports_backend_unavailable(tmp_path: Path) -> None:
    class UnavailableQueue:
        def list(self, *, limit: int = 100) -> list[object]:
            raise ConnectionError("private database details must not escape")

    settings = Settings(home=tmp_path / "home")
    metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
    app = create_app(
        ServiceConfig(settings=settings),
        queue=UnavailableQueue(),  # type: ignore[arg-type]
        metadata=metadata,
    )
    response = _request(app, "GET", "/api/v1/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "backend_unavailable"
    assert "private database details" not in response.text
    metadata.close()


def test_projects_persist_dataset_identity_target_and_related_jobs(
    api_client: tuple[FastAPI, Path],
) -> None:
    app, home = api_client
    dataset_hash = "a" * 64
    metadata = app.state.metadata
    _, version_id, created = metadata.register_dataset(
        name="acceptance.csv",
        dataset_hash=dataset_hash,
        schema_hash="b" * 64,
        source_sha256="c" * 64,
        rows=12,
        columns=2,
        size_bytes=128,
        storage_uri=str(home / "datasets" / dataset_hash / "data.parquet"),
    )
    assert created
    schema_path = home / "datasets" / dataset_hash / "schema.json"
    schema_path.parent.mkdir(parents=True)
    schema_path.write_text(
        '{"columns":[{"name":"feature","logical_type":"float"},'
        '{"name":"target","logical_type":"integer"}]}',
        encoding="utf-8",
    )

    dataset_response = _request(app, "GET", f"/api/v1/datasets/{dataset_hash}")
    assert dataset_response.status_code == 200
    assert dataset_response.json()["schema"] == [
        {"name": "feature", "logical_type": "float", "nullable": None},
        {"name": "target", "logical_type": "integer", "nullable": None},
    ]
    assert dataset_response.json()["schema_status"] == "available"
    assert str(home) not in dataset_response.text

    response = _request(
        app,
        "POST",
        "/api/v1/projects",
        json={
            "name": "Acceptance project",
            "dataset_hash": dataset_hash,
            "target": "target",
        },
    )
    assert response.status_code == 201
    project = response.json()
    assert project["dataset_version_id"] == version_id
    assert project["dataset_hash"] == dataset_hash
    assert project["dataset_name"] == "acceptance.csv"
    assert project["target"] == "target"

    listed = _request(app, "GET", "/api/v1/projects")
    assert [item["id"] for item in listed.json()] == [project["id"]]
    fetched = _request(app, "GET", f"/api/v1/projects/{project['id']}")
    assert fetched.json() == project

    invalid_target = _request(
        app,
        "POST",
        "/api/v1/projects",
        json={"name": "Bad target", "dataset_hash": dataset_hash, "target": "missing"},
    )
    assert invalid_target.status_code == 422
    assert invalid_target.json()["error"]["code"] == "unknown_target"

    updated = _request(
        app,
        "PATCH",
        f"/api/v1/projects/{project['id']}",
        json={"name": "Renamed project", "target": None},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Renamed project"
    assert updated.json()["target"] is None

    eda = _request(
        app,
        "POST",
        "/api/v1/jobs",
        json={
            "kind": "eda",
            "payload": {
                "schema_version": 1,
                "dataset_prefix": dataset_hash[:12],
                "target": "target",
                "analyzers": ["quality"],
            },
        },
    )
    assert eda.status_code == 202
    plan = _request(
        app,
        "POST",
        "/api/v1/plans",
        json={"dataset_prefix": dataset_hash[:12], "target": "target"},
    )
    assert plan.status_code == 202
    linked_jobs = _request(app, "GET", f"/api/v1/projects/{project['id']}/jobs")
    assert {item["kind"] for item in linked_jobs.json()} == {"eda", "plan"}

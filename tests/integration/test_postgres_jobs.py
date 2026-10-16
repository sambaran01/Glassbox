"""Real PostgreSQL queue acceptance; skipped unless explicitly configured."""

from __future__ import annotations

import asyncio
import multiprocessing
import os
import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from glassbox.api.app import create_app
from glassbox.api.config import ServiceConfig
from glassbox.core.budget import ResourceBudget
from glassbox.core.settings import Settings
from glassbox.orchestration.jobs import JobStatus
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.postgres_jobs import (
    PostgreSQLJobQueue,
    migrate_postgresql,
    normalize_postgresql_url,
)
from glassbox.orchestration.runner import RunnerResult
from glassbox.orchestration.worker import WorkerRuntime

pytestmark = pytest.mark.postgresql


def _claim_in_process(url: str, worker_id: str) -> str | None:
    queue = PostgreSQLJobQueue.connect(url, migrate=False)
    try:
        claimed = queue.claim(worker_id, lease_seconds=10)
        return claimed.id if claimed else None
    finally:
        queue.close()


def _migrate_in_process(url: str) -> bool:
    queue = PostgreSQLJobQueue.connect(url, migrate=True)
    queue.close()
    return True


def _crash_worker_during_runner(url: str, home: str, started_path: str) -> None:
    """Hold a real worker process after claim until its parent kills it."""
    import glassbox.orchestration.worker as worker_module

    settings = Settings(
        home=Path(home),
        job_backend="postgresql",
        database_url=url,
        memory_gb=2,
        threads=1,
        time_minutes=3,
        worker_lease_seconds=5,
        worker_heartbeat_seconds=1,
    )
    queue = PostgreSQLJobQueue.connect(url, migrate=False)
    runtime = WorkerRuntime(queue, settings, worker_id="forced-crash-worker")

    def block_runner(*args: object, **kwargs: object) -> object:
        Path(started_path).write_text("runner entered", encoding="utf-8")
        while True:
            time.sleep(0.1)

    worker_module.run_subprocess = block_runner  # type: ignore[assignment]
    runtime.once()


def _api_request(
    app: FastAPI, method: str, path: str, **kwargs: object
) -> httpx.Response:
    async def send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def test_concurrent_initial_migrations_from_empty_schema() -> None:
    configured_url = os.environ.get("GLASSBOX_TEST_POSTGRES_URL")
    if not configured_url:
        pytest.skip("set GLASSBOX_TEST_POSTGRES_URL for real PostgreSQL acceptance")
    admin_url = make_url(normalize_postgresql_url(configured_url))
    schema = f"glassbox_empty_{uuid.uuid4().hex}"
    admin_engine = create_engine(admin_url, connect_args={"connect_timeout": 5})
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated_url = admin_url.update_query_dict(
        {"options": f"-csearch_path={schema}"}
    ).render_as_string(hide_password=False)
    try:
        with ProcessPoolExecutor(max_workers=2) as pool:
            assert list(
                pool.map(_migrate_in_process, [isolated_url, isolated_url])
            ) == [True, True]
        queue = PostgreSQLJobQueue.connect(isolated_url, migrate=False)
        try:
            assert queue.submit("migration-smoke", {}).status is JobStatus.QUEUED
        finally:
            queue.close()
    finally:
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()


@pytest.fixture
def postgres_url() -> str:
    configured_url = os.environ.get("GLASSBOX_TEST_POSTGRES_URL")
    if not configured_url:
        pytest.skip("set GLASSBOX_TEST_POSTGRES_URL for real PostgreSQL acceptance")
    normalized = normalize_postgresql_url(configured_url)
    admin_url = make_url(normalized)
    schema = f"glassbox_test_{uuid.uuid4().hex}"
    admin_engine = create_engine(admin_url, connect_args={"connect_timeout": 5})
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated_url = admin_url.update_query_dict({"options": f"-csearch_path={schema}"})
    queue_engine = create_engine(
        isolated_url, connect_args={"connect_timeout": 5}, pool_size=4
    )
    try:
        migrate_postgresql(queue_engine)
        yield isolated_url.render_as_string(hide_password=False)
    finally:
        queue_engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()


def test_migration_rerun_enqueue_claim_and_completion(postgres_url: str) -> None:
    queue = PostgreSQLJobQueue.connect(postgres_url)
    try:
        submitted = queue.submit(
            "verification", {"package": "bundle"}, idempotency_key="bundle-v1"
        )
        assert (
            queue.submit(
                "verification", {"package": "bundle"}, idempotency_key="bundle-v1"
            ).id
            == submitted.id
        )
        claimed = queue.claim("worker-one", lease_seconds=10)
        assert claimed is not None and claimed.id == submitted.id
        assert queue.get(submitted.id).worker_id == "worker-one"
        completed = queue.complete(submitted.id, "worker-one", {"outcome": "ok"})
        assert completed.status is JobStatus.SUCCEEDED
        assert (
            queue.complete(submitted.id, "worker-two", {"outcome": "ok"}) == completed
        )
        with pytest.raises(RuntimeError, match="immutable"):
            queue.complete(submitted.id, "worker-two", {"outcome": "changed"})
        migrate_postgresql(queue._engine)
    finally:
        queue.close()
    restarted = PostgreSQLJobQueue.connect(postgres_url, migrate=False)
    try:
        assert restarted.get(submitted.id).result == {"outcome": "ok"}
    finally:
        restarted.close()


def test_concurrent_startup_migrations_serialize(postgres_url: str) -> None:
    with ProcessPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(_migrate_in_process, [postgres_url, postgres_url])) == [
            True,
            True,
        ]


def test_concurrent_process_claims_are_exclusive(postgres_url: str) -> None:
    queue = PostgreSQLJobQueue.connect(postgres_url)
    try:
        expected = {queue.submit("verify", {"index": index}).id for index in range(2)}
    finally:
        queue.close()
    with ProcessPoolExecutor(max_workers=2) as pool:
        claimed = list(
            pool.map(
                _claim_in_process,
                [postgres_url, postgres_url],
                ["worker-a", "worker-b"],
            )
        )
    assert set(claimed) == expected
    assert len(set(claimed)) == 2


def test_api_worker_and_restart_use_postgresql_queue(
    postgres_url: str, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    settings = Settings(
        home=home,
        job_backend="postgresql",
        database_url=postgres_url,
        memory_gb=2,
        threads=1,
        time_minutes=3,
    )
    metadata = SQLiteMetadataStore(home / "glassbox.db")
    queue = PostgreSQLJobQueue.connect(postgres_url, migrate=False)
    app = create_app(ServiceConfig(settings=settings), queue=queue, metadata=metadata)
    uploaded = _api_request(
        app,
        "POST",
        "/api/v1/datasets/upload",
        files={
            "file": (
                "tiny.csv",
                b"feature,target\n"
                + b"".join(f"{index},{index % 2}\n".encode() for index in range(40)),
                "text/csv",
            )
        },
    )
    assert uploaded.status_code == 202
    job_id = uploaded.json()["ingestion_job"]["id"]
    outcome = WorkerRuntime(queue, settings, worker_id="postgres-api-worker").once()
    record = queue.get(job_id)
    assert outcome["status"] == JobStatus.SUCCEEDED.value, (
        f"outcome={outcome!r}; status={record.status if record else None}; "
        f"failure={record.failure_reason if record else None}; "
        f"detail={record.error_message if record else None}"
    )
    assert (
        _api_request(app, "GET", f"/api/v1/jobs/{job_id}").json()["status"]
        == "SUCCEEDED"
    )
    assert (
        "event: succeeded"
        in _api_request(app, "GET", f"/api/v1/jobs/{job_id}/events").text
    )

    queue.close()
    restarted_queue = PostgreSQLJobQueue.connect(postgres_url, migrate=False)
    restarted_app = create_app(
        ServiceConfig(settings=settings), queue=restarted_queue, metadata=metadata
    )
    assert (
        _api_request(restarted_app, "GET", f"/api/v1/jobs/{job_id}").json()["status"]
        == "SUCCEEDED"
    )
    restarted_queue.close()
    metadata.close()


def test_lease_ownership_cancel_recovery_and_nonretryable_failure(
    postgres_url: str,
) -> None:
    queue = PostgreSQLJobQueue.connect(postgres_url)
    try:
        retriable = queue.submit(
            "verification",
            {"tier": "integrity"},
            retry_safe=True,
            max_attempts=2,
        )
        claim = queue.claim("worker-a", lease_seconds=5)
        assert claim is not None
        with pytest.raises(RuntimeError, match="ownership"):
            queue.heartbeat(claim.id, "worker-b")
        renewed = queue.heartbeat(claim.id, "worker-a", {"stage": "verify"})
        assert renewed.lease_expires_at is not None
        assert renewed.progress == {"stage": "verify"}
        queue.cancel(claim.id)
        assert queue.acknowledge_cancellation(claim.id, "worker-a").status is (
            JobStatus.CANCELLED
        )

        recovered_candidate = queue.submit(
            "verification",
            {"tier": "safe"},
            retry_safe=True,
            max_attempts=2,
        )
        recovered_claim = queue.claim("worker-crash", lease_seconds=5)
        assert recovered_claim is not None
        assert recovered_claim.id == recovered_candidate.id
        assert recovered_claim.lease_expires_at is not None
        recovered = queue.recover_expired(
            now=recovered_claim.lease_expires_at + timedelta(microseconds=1)
        )
        assert recovered[0].status is JobStatus.QUEUED
        assert recovered[0].failure_reason == "LEASE_EXPIRED"
        with pytest.raises(RuntimeError, match="ownership"):
            queue.heartbeat(recovered_candidate.id, "worker-crash")
        retried = queue.claim("worker-retry", lease_seconds=5)
        assert retried is not None and retried.id == recovered_candidate.id
        assert queue.complete(
            retried.id, "worker-retry", {"outcome": "retried"}
        ).status is (JobStatus.SUCCEEDED)

        cancel_after_crash = queue.submit(
            "verification",
            {"tier": "safe-cancel"},
            retry_safe=True,
            max_attempts=2,
        )
        cancel_claim = queue.claim("worker-cancel-crash", lease_seconds=5)
        assert cancel_claim is not None and cancel_claim.id == cancel_after_crash.id
        queue.cancel(cancel_after_crash.id)
        cancelled_recovery = queue.recover_expired(
            now=cancel_claim.lease_expires_at + timedelta(microseconds=1)
        )
        assert cancelled_recovery[0].status is JobStatus.CANCELLED

        unsafe = queue.submit("training", {"plan": "approved"})
        unsafe_claim = queue.claim("worker-crash", lease_seconds=5)
        assert unsafe_claim is not None and unsafe_claim.id == unsafe.id
        expired = queue.recover_expired(
            now=unsafe_claim.lease_expires_at + timedelta(microseconds=1)
        )
        assert expired[0].status is JobStatus.FAILED
        assert expired[0].status is not JobStatus.QUEUED
        assert queue.get(retriable.id).status is JobStatus.CANCELLED
    finally:
        queue.close()


def test_invalid_payload_rollback_and_terminal_cancellation(postgres_url: str) -> None:
    queue = PostgreSQLJobQueue.connect(postgres_url)
    try:
        with pytest.raises(ValueError, match="finite JSON"):
            queue.submit("invalid", {"not_json": object()})
        with pytest.raises(ValueError, match="65536 UTF-8 bytes"):
            queue.submit("large", {"value": "x" * (64 * 1024)})
        queued = queue.submit("one", {})
        assert queue.cancel(queued.id).status is JobStatus.CANCELLED
        assert len(queue.list()) == 1
        idempotent = queue.submit("one", {"value": 1}, idempotency_key="unique")
        with pytest.raises(ValueError, match="different payload"):
            queue.submit("one", {"value": 2}, idempotency_key="unique")
        queue.cancel(idempotent.id)
        failed = queue.submit("failed", {})
        failed_claim = queue.claim("worker", lease_seconds=5)
        assert failed_claim is not None and failed_claim.id == failed.id
        assert queue.fail(failed.id, "worker", "DATA_ERROR", "invalid data").status is (
            JobStatus.FAILED
        )
        timeout = queue.submit("timeout", {})
        timeout_claim = queue.claim("worker", lease_seconds=5)
        assert timeout_claim is not None and timeout_claim.id == timeout.id
        assert (
            queue.fail(
                timeout.id,
                "worker",
                "TIMEOUT",
                "deadline elapsed",
                timed_out=True,
            ).status
            is JobStatus.TIMED_OUT
        )
        with pytest.raises(RuntimeError, match="ownership"):
            queue.heartbeat(failed.id, "worker")
    finally:
        queue.close()


def test_forced_worker_crash_during_execution_fails_unsafe_job_without_retry(
    postgres_url: str, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    uploads = home / "uploads"
    uploads.mkdir(parents=True)
    input_path = uploads / "crash.csv"
    input_path.write_text("feature,target\n0,negative\n1,positive\n", encoding="utf-8")
    started_path = tmp_path / "runner-started"
    queue = PostgreSQLJobQueue.connect(postgres_url)
    try:
        submitted = queue.submit(
            "ingest", {"schema_version": 1, "input_path": str(input_path)}
        )
        process = multiprocessing.get_context("spawn").Process(
            target=_crash_worker_during_runner,
            args=(postgres_url, str(home), str(started_path)),
        )
        process.start()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not started_path.exists():
            time.sleep(0.05)
        assert started_path.exists(), "worker never entered its runner after claim"
        running = queue.get(submitted.id)
        assert running is not None and running.status is JobStatus.RUNNING
        assert running.worker_id == "forced-crash-worker"
        assert running.lease_expires_at is not None
        process.terminate()
        process.join(timeout=10)
        assert process.exitcode is not None and process.exitcode != 0

        stopped = queue.get(submitted.id)
        assert stopped is not None and stopped.lease_expires_at is not None
        recovered = queue.recover_expired(
            now=stopped.lease_expires_at + timedelta(microseconds=1)
        )
        assert len(recovered) == 1
        assert recovered[0].status is JobStatus.FAILED
        assert recovered[0].failure_reason == "LEASE_EXPIRED"
        assert recovered[0].result is None
        with pytest.raises(RuntimeError, match="ownership"):
            queue.complete(submitted.id, "forced-crash-worker", {"status": "succeeded"})
    finally:
        queue.close()


def test_running_cancellation_is_acknowledged_by_worker_process(
    postgres_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real worker thread observes cancellation through PostgreSQL heartbeats."""
    import glassbox.orchestration.worker as worker_module

    home = tmp_path / "home"
    uploads = home / "uploads"
    uploads.mkdir(parents=True)
    input_path = uploads / "cancel.csv"
    input_path.write_text("feature,target\n0,negative\n1,positive\n", encoding="utf-8")
    started = threading.Event()
    outcome: list[dict[str, object]] = []

    def wait_for_cancel(
        command: Sequence[str],
        cwd: str | Path,
        env: Mapping[str, str] | None,
        timeout: float,
        budget: ResourceBudget,
        on_progress: Callable[[dict[str, object]], None] | None = None,
        sample_interval: float = 0.1,
        cancel_event: threading.Event | None = None,
        cancel_grace_seconds: float = 5.0,
    ) -> RunnerResult:
        del (
            command,
            cwd,
            env,
            timeout,
            budget,
            on_progress,
            sample_interval,
            cancel_grace_seconds,
        )
        started.set()
        assert cancel_event is not None and cancel_event.wait(timeout=10)
        return RunnerResult(
            exit_code=-15,
            wall_seconds=0.1,
            peak_rss_mb=1.0,
            stdout_tail="",
            stderr_tail="",
            progress=(),
        )

    monkeypatch.setattr(worker_module, "run_subprocess", wait_for_cancel)
    settings = Settings(
        home=home,
        job_backend="postgresql",
        database_url=postgres_url,
        memory_gb=2,
        threads=1,
        time_minutes=3,
        worker_lease_seconds=5,
        worker_heartbeat_seconds=1.0,
    )
    queue = PostgreSQLJobQueue.connect(postgres_url, migrate=False)
    try:
        submitted = queue.submit(
            "ingest", {"schema_version": 1, "input_path": str(input_path)}
        )
        runtime = WorkerRuntime(
            queue,
            settings,
            worker_id="running-cancel-worker",
            heartbeat_seconds=1.0,
        )
        thread = threading.Thread(target=lambda: outcome.append(runtime.once()))
        thread.start()
        assert started.wait(timeout=10), "worker did not enter the monitored runner"
        running = queue.get(submitted.id)
        assert running is not None and running.status is JobStatus.RUNNING
        assert running.worker_id == "running-cancel-worker"
        requested = queue.cancel(submitted.id)
        assert requested.status is JobStatus.RUNNING and requested.cancel_requested
        thread.join(timeout=10)
        assert not thread.is_alive(), (
            "worker did not finish cancellation acknowledgment"
        )
        assert outcome == [
            {"job_id": submitted.id, "status": JobStatus.CANCELLED.value}
        ]
        cancelled = queue.get(submitted.id)
        assert cancelled is not None and cancelled.status is JobStatus.CANCELLED
        assert cancelled.result is None
        assert cancelled.worker_id is None
    finally:
        queue.close()

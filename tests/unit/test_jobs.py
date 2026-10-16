"""SQLite job queue lifecycle and claim-safety tests."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from glassbox.orchestration.jobs import JobStatus
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.sqlite_jobs import SQLiteJobQueue


@pytest.fixture
def queue(tmp_path: Path) -> tuple[SQLiteJobQueue, SQLiteMetadataStore]:
    metadata = SQLiteMetadataStore(tmp_path / "glassbox.db")
    return SQLiteJobQueue(metadata.engine), metadata


def test_job_lifecycle_and_owner_checks(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    submitted = jobs.submit("eda", {"dataset_id": "abc", "options": {"a": 1}})
    assert submitted.status is JobStatus.QUEUED
    assert submitted.attempts == 0

    claimed = jobs.claim("worker-a")
    assert claimed is not None
    assert claimed.id == submitted.id
    assert claimed.status is JobStatus.RUNNING
    assert claimed.attempts == 1
    assert claimed.heartbeat_at is not None

    with pytest.raises(RuntimeError, match="this worker"):
        jobs.heartbeat(claimed.id, "worker-b")

    progress = jobs.heartbeat(claimed.id, "worker-a", {"stage": "profile", "done": 2})
    assert progress.progress == {"stage": "profile", "done": 2}
    completed = jobs.complete(claimed.id, "worker-a", {"report": "report.json"})
    assert completed.status is JobStatus.SUCCEEDED
    assert completed.result == {"report": "report.json"}
    assert jobs.claim("worker-b") is None
    metadata.close()


def test_claim_is_exclusive_and_queue_ordered(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    first = jobs.submit("profile", {"dataset": "one"})
    second = jobs.submit("profile", {"dataset": "two"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        claimed = list(pool.map(jobs.claim, ["worker-a", "worker-b"]))

    claimed_jobs = [job for job in claimed if job is not None]
    assert len(claimed_jobs) == 2
    assert {job.id for job in claimed_jobs} == {first.id, second.id}
    assert len({job.worker_id for job in claimed_jobs}) == 2
    metadata.close()


def test_cancel_and_failure_states(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    queued = jobs.submit("eda", {})
    assert jobs.cancel(queued.id).status is JobStatus.CANCELLED
    assert jobs.claim("worker") is None

    active = jobs.submit("train", {})
    claimed = jobs.claim("worker")
    assert claimed is not None and claimed.id == active.id
    requested = jobs.cancel(active.id)
    assert requested.status is JobStatus.RUNNING
    assert requested.cancel_requested
    with pytest.raises(RuntimeError, match="cancellation"):
        jobs.heartbeat(active.id, "worker", {"stage": "training"})
    assert jobs.complete(active.id, "worker", {}).status is JobStatus.CANCELLED

    timeout_job = jobs.submit("train", {})
    claimed_timeout = jobs.claim("worker")
    assert claimed_timeout is not None and claimed_timeout.id == timeout_job.id
    failed = jobs.fail(
        timeout_job.id, "worker", "TIMEOUT", "deadline elapsed", timed_out=True
    )
    assert failed.status is JobStatus.TIMED_OUT
    assert failed.failure_reason == "TIMEOUT"
    assert failed.error_message == "deadline elapsed"
    metadata.close()


def test_payloads_and_results_must_be_finite_json(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    with pytest.raises(ValueError, match="finite JSON"):
        jobs.submit("bad", {"value": object()})
    queued = jobs.submit("train", {})
    claimed = jobs.claim("worker")
    assert claimed is not None and claimed.id == queued.id
    with pytest.raises(ValueError, match="finite JSON"):
        jobs.complete(queued.id, "worker", {"value": float("nan")})
    assert jobs.get(queued.id) is not None
    metadata.close()


def test_job_metadata_is_bounded(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    with pytest.raises(ValueError, match="64 KiB|65536 UTF-8 bytes"):
        jobs.submit("large", {"value": "x" * (64 * 1024)})
    metadata.close()


def test_missing_job_and_bounded_listing(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    assert jobs.get("missing") is None
    with pytest.raises(KeyError, match="job not found"):
        jobs.cancel("missing")
    jobs.submit("one", {})
    jobs.submit("two", {})
    assert len(jobs.list(limit=1)) == 1
    with pytest.raises(ValueError, match="between 1 and 1000"):
        jobs.list(limit=1001)
    metadata.close()


def test_idempotency_lease_expiration_and_safe_retry(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    queued = jobs.submit(
        "verification",
        {"package": "pkg"},
        idempotency_key="verify-pkg",
        retry_safe=True,
        max_attempts=2,
    )
    assert (
        jobs.submit(
            "verification",
            {"package": "pkg"},
            idempotency_key="verify-pkg",
            retry_safe=True,
            max_attempts=2,
        ).id
        == queued.id
    )
    with pytest.raises(ValueError, match="different payload"):
        jobs.submit(
            "verification",
            {"package": "other"},
            idempotency_key="verify-pkg",
        )

    claimed = jobs.claim("worker-a", lease_seconds=5)
    assert claimed is not None
    assert claimed.lease_expires_at is not None
    recovered = jobs.recover_expired(now=claimed.lease_expires_at)
    assert len(recovered) == 1
    assert recovered[0].status is JobStatus.QUEUED
    assert recovered[0].failure_reason == "LEASE_EXPIRED"
    assert jobs.claim("worker-b", lease_seconds=5).attempts == 2
    metadata.close()


def test_expired_non_retry_safe_job_fails_without_reclaim(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    queued = jobs.submit("training", {"plan": "approved"})
    claimed = jobs.claim("worker-a", lease_seconds=5)
    assert claimed is not None and claimed.id == queued.id
    assert claimed.lease_expires_at is not None
    recovered = jobs.recover_expired(now=claimed.lease_expires_at)
    assert recovered[0].status is JobStatus.FAILED
    assert jobs.claim("worker-b", lease_seconds=5) is None
    metadata.close()


def test_expired_cancelled_job_never_becomes_retryable(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    queued = jobs.submit(
        "verification", {}, retry_safe=True, max_attempts=3, idempotency_key="cancel"
    )
    claimed = jobs.claim("worker-a", lease_seconds=5)
    assert claimed is not None and claimed.id == queued.id
    jobs.cancel(queued.id)
    assert claimed.lease_expires_at is not None
    recovered = jobs.recover_expired(now=claimed.lease_expires_at)
    assert recovered[0].status is JobStatus.CANCELLED
    assert jobs.claim("worker-b", lease_seconds=5) is None
    metadata.close()


def test_success_result_is_immutable_but_identical_repeat_is_idempotent(
    queue: tuple[SQLiteJobQueue, SQLiteMetadataStore],
) -> None:
    jobs, metadata = queue
    queued = jobs.submit("verification", {})
    claimed = jobs.claim("worker", lease_seconds=5)
    assert claimed is not None and claimed.id == queued.id
    first = jobs.complete(queued.id, "worker", {"status": "ok"})
    repeated = jobs.complete(queued.id, "another worker", {"status": "ok"})
    assert repeated.status is first.status
    assert repeated.result == first.result
    with pytest.raises(RuntimeError, match="immutable"):
        jobs.complete(queued.id, "worker", {"status": "different"})
    metadata.close()

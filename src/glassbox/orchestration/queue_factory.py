"""Explicit SQLite/PostgreSQL job queue selection from Glassbox settings."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from glassbox.core.settings import Settings
from glassbox.orchestration.jobs import JobQueue


@dataclass
class QueueHandle(AbstractContextManager["QueueHandle"]):
    """Queue and close callback owned by a CLI command or worker process."""

    queue: JobQueue
    close_callback: Callable[[], None]

    def __enter__(self) -> QueueHandle:
        return self

    def __exit__(self, *_: object) -> None:
        self.close_callback()


def open_job_queue(settings: Settings) -> QueueHandle:
    """Open the explicitly selected queue; PostgreSQL errors never fall back."""
    if settings.job_backend == "sqlite":
        if settings.database_url is not None:
            raise ValueError(
                "GLASSBOX_DATABASE_URL is set; select GLASSBOX_JOB_BACKEND=postgresql"
            )
        from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
        from glassbox.orchestration.sqlite_jobs import SQLiteJobQueue

        metadata = SQLiteMetadataStore(settings.home / "glassbox.db")
        return QueueHandle(SQLiteJobQueue(metadata.engine), metadata.close)

    if settings.database_url is None:
        raise ValueError(
            "GLASSBOX_DATABASE_URL is required when GLASSBOX_JOB_BACKEND=postgresql"
        )
    from glassbox.orchestration.postgres_jobs import PostgreSQLJobQueue

    queue = PostgreSQLJobQueue.connect(settings.database_url.get_secret_value())
    return QueueHandle(queue, queue.close)

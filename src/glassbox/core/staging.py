"""Small filesystem helpers for auditable sibling-directory staging."""

from __future__ import annotations

import contextlib
import errno
import json
import os
import tempfile
import time
import uuid
from pathlib import Path


def publish_file_no_replace(source: str | Path, destination: str | Path) -> None:
    """Atomically publish a completed file without replacing an existing file.

    POSIX uses a hard link, which fails if the destination exists. Windows uses
    same-volume rename, which likewise refuses to replace an existing path and
    remains available on hosts where hard-link creation is restricted.
    Callers retain responsibility for cleaning up the source path; a rename
    consumes it on Windows, while POSIX hard-link publication leaves it in place.
    """
    source_path = Path(source)
    destination_path = Path(destination)
    if os.name == "nt":
        os.rename(source_path, destination_path)
    else:
        os.link(source_path, destination_path)


def rename_staged_directory(
    source: str | Path,
    destination: str | Path,
    *,
    attempts: int = 5,
) -> None:
    """Atomically publish a staged directory, retrying transient Windows locks."""
    source_path = Path(source)
    destination_path = Path(destination)
    if attempts < 1:
        raise ValueError("attempts must be positive")
    for attempt in range(attempts):
        try:
            os.rename(source_path, destination_path)
            return
        except PermissionError:
            if (
                attempt == attempts - 1
                or destination_path.exists()
                or not source_path.exists()
            ):
                raise
            time.sleep(0.02 * (2**attempt))
        except OSError as exc:
            if exc.errno in {errno.EEXIST, errno.ENOTEMPTY}:
                raise FileExistsError(
                    exc.errno,
                    exc.strerror,
                    exc.filename,
                ) from exc
            raise


def _atomic_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="owner-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp_name)


def create_staging_directory(
    parent: Path,
    *,
    kind: str,
    destination: Path,
    operation_id: str | None = None,
) -> Path:
    """Create a recognizable stage and atomically write its owner record."""
    operation_id = operation_id or str(uuid.uuid4())
    if (
        not operation_id
        or len(operation_id) > 64
        or not operation_id.isascii()
        or not operation_id.replace("-", "").isalnum()
    ):
        raise ValueError("staging operation id must be a short ASCII identifier")
    if not kind or not kind.isascii() or not kind.replace("-", "").isalnum():
        raise ValueError("staging kind must be a short ASCII identifier")
    parent.mkdir(parents=True, exist_ok=True)
    stage = Path(
        tempfile.mkdtemp(prefix=f".glassbox-stage-{operation_id}-{kind}-", dir=parent)
    )
    marker = stage.with_name(stage.name + ".owner.json")
    _atomic_json(
        marker,
        {
            "schema_version": 1,
            "operation_id": operation_id,
            "kind": kind,
            "destination": str(destination.resolve()),
            "stage": stage.name,
        },
    )
    return stage


def remove_staging_metadata(stage: Path) -> None:
    """Remove the owner sidecar after publication or controlled cleanup."""
    with contextlib.suppress(FileNotFoundError):
        stage.with_name(stage.name + ".owner.json").unlink()

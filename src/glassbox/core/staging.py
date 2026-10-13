"""Small filesystem helpers for auditable sibling-directory staging."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import uuid
from pathlib import Path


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

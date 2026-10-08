"""Disk-space preflight for ingestion."""

import shutil
from pathlib import Path

from glassbox.core.errors import DiskFullError


def check_disk_space(input_bytes: int, target_dir: Path, factor: float) -> None:
    """Require the destination volume to have factor times input size free."""
    target_dir.mkdir(parents=True, exist_ok=True)
    required = int(input_bytes * factor)
    available = shutil.disk_usage(target_dir).free
    if available < required:
        raise DiskFullError(
            f"Insufficient disk space: required {required} bytes, "
            f"available {available} bytes"
        )

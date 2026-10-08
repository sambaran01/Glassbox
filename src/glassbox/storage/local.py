"""Filesystem-backed dataset storage."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from glassbox.core.errors import DataError

_HASH = re.compile(r"^[0-9a-f]{64}$")


class LocalDatasetStorage:
    """Store each dataset under its SHA-256 identity."""

    def __init__(self, home: Path) -> None:
        self.root = (home / "datasets").resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def dataset_path(self, dataset_hash: str) -> Path:
        if not _HASH.fullmatch(dataset_hash):
            raise DataError("Invalid dataset hash")
        result = (self.root / dataset_hash).resolve()
        if not result.is_relative_to(self.root):
            raise DataError("Dataset path escaped the storage root")
        return result

    def exists(self, dataset_hash: str) -> bool:
        return (self.dataset_path(dataset_hash) / "data.parquet").is_file()

    def list(self) -> list[str]:
        names: list[str] = []
        for path in self.root.iterdir():
            if not path.is_dir() or not _HASH.fullmatch(path.name):
                continue
            try:
                resolved = path.resolve()
            except OSError:
                continue
            if resolved.is_relative_to(self.root):
                names.append(path.name)
        return sorted(names)

    def put_dataset(
        self,
        dataset_hash: str,
        parquet_path: Path,
        schema: dict[str, object],
        metadata: dict[str, object],
    ) -> Path:
        destination = self.dataset_path(dataset_hash)
        if destination.exists():
            return destination
        staging = Path(tempfile.mkdtemp(prefix=".stage-", dir=self.root))
        try:
            shutil.copyfile(parquet_path, staging / "data.parquet")
            content = {**metadata, "created_at": datetime.now(UTC).isoformat()}
            (staging / "schema.json").write_text(
                json.dumps(schema, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            (staging / "metadata.json").write_text(
                json.dumps(content, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            for attempt in range(5):
                try:
                    os.replace(staging, destination)
                    break
                except PermissionError:
                    if (destination / "data.parquet").is_file():
                        return destination
                    if attempt == 4:
                        raise
                    time.sleep(0.02 * (2**attempt))
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
        return destination

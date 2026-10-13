"""Filesystem-backed dataset storage."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path

from glassbox.core.errors import DataError
from glassbox.core.staging import create_staging_directory, remove_staging_metadata

_HASH = re.compile(r"^[0-9a-f]{64}$")


class LocalDatasetStorage:
    """Store each dataset under its SHA-256 identity."""

    def __init__(self, home: Path) -> None:
        self.home = home.resolve()
        self.root = (home / "datasets").resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _profile_cache_path(
        self, dataset_hash: str, profiler_hash: str, config_hash: str
    ) -> Path:
        if not all(
            _HASH.fullmatch(value)
            for value in (dataset_hash, profiler_hash, config_hash)
        ):
            raise DataError("Invalid profile cache hash")
        root = (self.home / "analyses").resolve()
        path = (
            root
            / dataset_hash
            / f"profile_{profiler_hash[:20]}_{config_hash[:20]}.json"
        ).resolve()
        if not path.is_relative_to(root):
            raise DataError("Profile cache path escaped the storage root")
        return path

    def get_profile_cache(
        self, dataset_hash: str, profiler_hash: str, config_hash: str
    ) -> str | None:
        path = self._profile_cache_path(dataset_hash, profiler_hash, config_hash)
        return path.read_text(encoding="utf-8") if path.is_file() else None

    def put_profile_cache(
        self, dataset_hash: str, profiler_hash: str, config_hash: str, content: str
    ) -> None:
        path = self._profile_cache_path(dataset_hash, profiler_hash, config_hash)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, path)

    def _analysis_cache_path(
        self, dataset_hash: str, analyzer: str, version: str, config_hash: str
    ) -> Path:
        if not all(_HASH.fullmatch(value) for value in (dataset_hash, config_hash)):
            raise DataError("Invalid analysis cache hash")
        safe_analyzer = re.sub(r"[^A-Za-z0-9_-]", "_", analyzer)
        safe_version = re.sub(r"[^A-Za-z0-9_-]", "_", version)
        root = (self.home / "analyses").resolve()
        path = (
            root
            / dataset_hash
            / f"{safe_analyzer}_{safe_version}_{config_hash[:20]}.json"
        ).resolve()
        if not path.is_relative_to(root):
            raise DataError("Analysis cache path escaped the storage root")
        return path

    def get_analysis_cache(
        self, dataset_hash: str, analyzer: str, version: str, config_hash: str
    ) -> str | None:
        path = self._analysis_cache_path(dataset_hash, analyzer, version, config_hash)
        return path.read_text(encoding="utf-8") if path.is_file() else None

    def put_analysis_cache(
        self,
        dataset_hash: str,
        analyzer: str,
        version: str,
        config_hash: str,
        content: str,
    ) -> None:
        path = self._analysis_cache_path(dataset_hash, analyzer, version, config_hash)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, path)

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
        staging = create_staging_directory(
            self.root, kind="dataset", destination=destination
        )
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
            remove_staging_metadata(staging)
        return destination

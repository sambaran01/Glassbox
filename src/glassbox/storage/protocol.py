"""Dataset storage protocol."""

from pathlib import Path
from typing import Protocol


class DatasetStorage(Protocol):
    """Content-addressed storage for normalized Parquet datasets."""

    def put_dataset(
        self,
        dataset_hash: str,
        parquet_path: Path,
        schema: dict[str, object],
        metadata: dict[str, object],
    ) -> Path: ...

    def dataset_path(self, dataset_hash: str) -> Path: ...

    def exists(self, dataset_hash: str) -> bool: ...

    def list(self) -> list[str]: ...

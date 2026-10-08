"""Protocol for tabular data engines."""

from typing import Protocol

import pyarrow

from glassbox.engine.types import AggSpec, DatasetRef, DuplicateCount


class DataEngine(Protocol):
    """Bounded-memory operations over registered dataset references."""

    def schema(self, ds: DatasetRef) -> list[tuple[str, str]]: ...

    def row_count(self, ds: DatasetRef) -> int: ...

    def aggregate(
        self,
        ds: DatasetRef,
        specs: list[AggSpec],
        group_by: list[str] | None = None,
    ) -> pyarrow.Table: ...

    def sample(
        self,
        ds: DatasetRef,
        fraction: float,
        seed: int,
        stratify_on: str | None = None,
    ) -> pyarrow.Table: ...

    def to_arrow(
        self,
        ds: DatasetRef,
        columns: list[str] | None = None,
        limit: int | None = None,
    ) -> pyarrow.Table: ...

    def duplicate_row_count(
        self, ds: DatasetRef, columns: list[str] | None = None
    ) -> DuplicateCount: ...

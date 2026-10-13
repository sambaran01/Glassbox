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

    def sample_columns(
        self,
        ds: DatasetRef,
        fraction: float,
        seed: int,
        columns: list[str],
        stratify_on: str | None = None,
    ) -> pyarrow.Table: ...

    def to_arrow(
        self,
        ds: DatasetRef,
        columns: list[str] | None = None,
        limit: int | None = None,
    ) -> pyarrow.Table: ...

    def duplicate_row_count(
        self,
        ds: DatasetRef,
        columns: list[str] | None = None,
        *,
        exact: bool = False,
    ) -> DuplicateCount: ...

    def top_values(self, ds: DatasetRef, column: str, k: int) -> pyarrow.Table: ...

    def top_value_share(self, ds: DatasetRef, column: str) -> float: ...

    def histogram(
        self, ds: DatasetRef, column: str, bins: int, lo: float, hi: float
    ) -> pyarrow.Table: ...

    def outlier_counts(
        self, ds: DatasetRef, column: str, bounds: list[tuple[float, float]]
    ) -> pyarrow.Table: ...

    def mad(self, ds: DatasetRef, column: str, median: float) -> float | None: ...

    def category_stats(
        self, ds: DatasetRef, column: str, top_k: int, rare_threshold: int
    ) -> pyarrow.Table: ...

    def category_stats_sample(
        self,
        ds: DatasetRef,
        column: str,
        top_k: int,
        rare_threshold: int,
        fraction: float,
        seed: int,
        stratify_on: str | None = None,
    ) -> pyarrow.Table: ...

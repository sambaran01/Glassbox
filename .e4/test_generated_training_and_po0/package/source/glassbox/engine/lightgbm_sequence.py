"""Bounded random-access adapter for LightGBM's public ``Sequence`` API."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence as SequenceABC
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pyarrow.parquet as pq

from glassbox.engine.batches import ParquetShardBatchSource


class ShardSequence(lgb.Sequence):
    """Expose projected numeric shard rows with a byte-bounded row-group cache.

    LightGBM 4.x requests integer rows for Dataset sampling and contiguous slices
    for Dataset construction. Decoded row groups are cached in deterministic LRU
    order, with both per-group and aggregate byte limits.
    """

    def __init__(
        self,
        source: ParquetShardBatchSource,
        *,
        columns: SequenceABC[str],
        batch_size: int,
        cache_bytes: int,
        max_row_group_bytes: int,
        output_width: int | None = None,
        transform: Any | None = None,
    ) -> None:
        if batch_size < 1 or cache_bytes < 1 or max_row_group_bytes < 1:
            raise ValueError("Sequence batch and byte limits must be positive")
        if not columns or len(columns) != len(set(columns)):
            raise ValueError("Sequence columns must be nonempty and unique")
        missing = sorted(set(columns) - set(source.schema.names))
        if missing:
            raise ValueError(f"Sequence projection contains unknown columns: {missing}")
        self.source = source
        self.columns = tuple(columns)
        self.batch_size = batch_size
        self.cache_bytes = cache_bytes
        self.max_row_group_bytes = max_row_group_bytes
        self.output_width = output_width or len(columns)
        self.transform = transform
        self._cache: OrderedDict[tuple[int, int], np.ndarray[Any, Any]] = OrderedDict()
        self.cache_peak_bytes = 0
        self._groups: list[tuple[int, int, Path, int, int]] = []
        row_offset = 0
        for shard_index, shard in enumerate(source.manifest.shards):
            parquet = pq.ParquetFile(source.root / shard.name, pre_buffer=False)
            for group_index in range(parquet.num_row_groups):
                metadata = parquet.metadata.row_group(group_index)
                rows = metadata.num_rows
                projected_size = sum(
                    metadata.column(
                        parquet.schema_arrow.get_field_index(name)
                    ).total_uncompressed_size
                    for name in self.columns
                )
                if projected_size > max_row_group_bytes:
                    raise ValueError(
                        "LightGBM Sequence row group exceeds the configured decoded "
                        f"byte cap ({projected_size:,} > {max_row_group_bytes:,})"
                    )
                self._groups.append(
                    (
                        row_offset,
                        row_offset + rows,
                        source.root / shard.name,
                        group_index,
                        shard_index,
                    )
                )
                row_offset += rows
        if row_offset != source.row_count:
            raise ValueError("Sequence row-group index does not match shard row count")

    def __len__(self) -> int:
        return self.source.row_count

    @property
    def partition_identity(self) -> str:
        """Stable identity of the partition addressed by this reader."""
        return self.source.partition_identity

    def _group_for(self, row: int) -> int:
        if row < 0 or row >= len(self):
            raise IndexError("LightGBM Sequence row index is out of range")
        low, high = 0, len(self._groups)
        while low < high:
            middle = (low + high) // 2
            start, end, *_ = self._groups[middle]
            if row < start:
                high = middle
            elif row >= end:
                low = middle + 1
            else:
                return middle
        raise IndexError("row index is not present in the shard row-group index")

    def _read_group(self, group_position: int) -> np.ndarray[Any, Any]:
        _, _, path, group_index, shard_index = self._groups[group_position]
        key = (shard_index, group_index)
        cached = self._cache.pop(key, None)
        if cached is not None:
            self._cache[key] = cached
            return cached
        parquet = pq.ParquetFile(path, pre_buffer=False)
        table = parquet.read_row_group(group_index, columns=list(self.columns))
        frame = table.to_pandas()
        if self.transform is None:
            values = frame.to_numpy(dtype=np.float32, na_value=np.nan, copy=False)
        else:
            values = self.transform(frame)
        # LightGBM 4.7's Sequence sampling path explicitly requires double.
        matrix = np.asarray(values, dtype=np.float64, order="C")
        if matrix.ndim != 2 or matrix.shape[1] != self.output_width:
            raise ValueError("Sequence transform returned an invalid feature shape")
        actual_bytes = int(matrix.nbytes + table.nbytes)
        if actual_bytes > self.max_row_group_bytes:
            raise ValueError(
                "decoded LightGBM Sequence row group exceeded its byte cap"
            )
        if matrix.nbytes <= self.cache_bytes:
            while (
                self._cache
                and sum(item.nbytes for item in self._cache.values()) + matrix.nbytes
                > self.cache_bytes
            ):
                self._cache.popitem(last=False)
            self._cache[key] = matrix
            self.cache_peak_bytes = max(
                self.cache_peak_bytes,
                sum(item.nbytes for item in self._cache.values()),
            )
        return matrix

    def __getitem__(self, idx: int | slice | list[int]) -> np.ndarray[Any, Any]:
        if isinstance(idx, (int, np.integer)):
            row = int(idx)
            position = self._group_for(row)
            start, *_ = self._groups[position]
            return np.asarray(self._read_group(position)[row - start])
        if isinstance(idx, slice):
            start, stop, step = idx.indices(len(self))
            if step != 1:
                raise ValueError("LightGBM Sequence only supports contiguous slices")
            if stop - start > self.batch_size:
                raise ValueError(
                    "LightGBM Sequence slice exceeds its configured batch size"
                )
            if start == stop:
                return np.empty((0, self.output_width), dtype=np.float64)
            parts: list[np.ndarray[Any, Any]] = []
            position = self._group_for(start)
            cursor = start
            while cursor < stop:
                group_start, group_end, *_ = self._groups[position]
                take_end = min(stop, group_end)
                parts.append(
                    self._read_group(position)[
                        cursor - group_start : take_end - group_start
                    ]
                )
                cursor = take_end
                position += 1
            return parts[0] if len(parts) == 1 else np.concatenate(parts, axis=0)
        if isinstance(idx, list):
            if not idx:
                return np.empty((0, self.output_width), dtype=np.float64)
            if len(idx) > self.batch_size:
                raise ValueError(
                    "LightGBM Sequence index list exceeds its configured batch size"
                )
            return np.stack([self[int(value)] for value in idx])
        raise TypeError(f"unsupported LightGBM Sequence index: {type(idx).__name__}")

    def clear_cache(self) -> None:
        """Release cached Python row groups deterministically."""
        self._cache.clear()
        self.cache_peak_bytes = 0

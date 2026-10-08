"""Plain-data feature loading routines usable in generated source."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq


def frame_from_arrow(
    table: pa.Table, spec: dict[str, Any], problem: dict[str, Any]
) -> tuple[pd.DataFrame, pd.Series, np.ndarray[Any, Any]]:
    """Convert a projected Arrow table to model dtypes and remove null targets."""
    target_name = str(problem["target"])
    frame = table.to_pandas()
    target = frame.pop(target_name)
    keep = target.notna().to_numpy()
    row_index = np.flatnonzero(keep).astype(np.int64, copy=False)
    X = frame.loc[keep]
    y = target.loc[keep].reset_index(drop=True)
    return cast_feature_frame(X, spec), y, row_index


def cast_feature_frame(frame: pd.DataFrame, spec: dict[str, Any]) -> pd.DataFrame:
    """Cast already projected predictor columns to declared model dtypes."""
    X = frame.copy(deep=False)
    for name in spec["numeric_columns"]:
        X[name] = pd.to_numeric(X[name], errors="coerce").astype(np.float32)
    for name in spec["boolean_columns"]:
        X[name] = X[name].astype(
            np.float32 if spec["model_family"] == "linear" else "boolean"
        )
    for name in (
        *spec["categorical_low_columns"],
        *spec["categorical_high_columns"],
        *spec["gbdt_categorical_columns"],
    ):
        X[name] = X[name].astype("category")
    for name in spec["datetime_columns"]:
        X[name] = pd.to_datetime(X[name], errors="coerce")
    X.reset_index(drop=True, inplace=True)
    return X


def load_features_from_parquet(
    path: str | Path,
    spec: dict[str, Any],
    problem: dict[str, Any],
    row_indices: np.ndarray[Any, Any] | None = None,
    batch_size: int = 65_536,
) -> tuple[pd.DataFrame, pd.Series, np.ndarray[Any, Any]]:
    """Read only projected columns and optionally select original row indices.

    Reading proceeds in bounded Parquet batches; selected rows are concatenated
    only after projection and selection have reduced the materialized data.
    """
    target_name = str(problem["target"])
    columns = [name for name in spec["included_columns"] if name != target_name]
    if not columns:
        raise ValueError("preprocessing config has no predictor columns")
    columns.append(target_name)
    parquet = pq.ParquetFile(path, pre_buffer=False)
    requested = (
        np.arange(parquet.metadata.num_rows, dtype=np.int64)
        if row_indices is None
        else np.sort(np.asarray(row_indices, dtype=np.int64))
    )
    selected: list[pa.RecordBatch] = []
    cursor = 0
    base = 0
    for batch in parquet.iter_batches(batch_size=batch_size, columns=columns):
        end = base + batch.num_rows
        left = int(np.searchsorted(requested, base, side="left", sorter=None))
        right = int(np.searchsorted(requested, end, side="left", sorter=None))
        if right > left:
            offsets = requested[left:right] - base
            selected.append(batch.take(pa.array(offsets, type=pa.int64())))
            cursor += right - left
        base = end
        if cursor == len(requested):
            break
    table = (
        pa.Table.from_batches(selected)
        if selected
        else pa.table(
            {
                name: pa.array([], type=parquet.schema_arrow.field(name).type)
                for name in columns
            }
        )
    )
    X, y, kept = frame_from_arrow(table, spec, problem)
    original = requested[kept]
    return X, y, original

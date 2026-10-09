"""Plain-data feature loading routines usable in generated source."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sklearn.preprocessing import FunctionTransformer  # type: ignore[import-untyped]


def frame_from_arrow(
    table: pa.Table, spec: dict[str, Any], problem: dict[str, Any]
) -> tuple[pd.DataFrame, pd.Series, np.ndarray[Any, Any]]:
    """Convert a projected Arrow table to model dtypes and remove null targets."""
    target_name = str(problem["target"])
    frame = table.to_pandas()
    target = frame.pop(target_name)
    if pd.api.types.is_string_dtype(target.dtype) or target.dtype == object:
        target = target.map(
            lambda value: value.strip() if isinstance(value, str) else value
        )
        keep = (target.notna() & target.astype("string").str.strip().ne("")).to_numpy()
    else:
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
        normalized = X[name].astype("string").str.strip().str.lower()
        boolean_values = normalized.map(
            {
                "true": True,
                "false": False,
                "yes": True,
                "no": False,
                "y": True,
                "n": False,
                "t": True,
                "f": False,
                "1": True,
                "0": False,
            }
        )
        if spec["model_family"] == "linear":
            X[name] = boolean_values.astype(np.float32)
        else:
            X[name] = boolean_values.astype("boolean")
    for name in (
        *spec["categorical_low_columns"],
        *spec["categorical_high_columns"],
        *spec["gbdt_categorical_columns"],
    ):
        X[name] = X[name].astype("category")
    for name in spec["datetime_columns"]:
        source = X[name]
        parsed = pd.to_datetime(
            source,
            format=spec.get("datetime_formats", {}).get(name),
            errors="coerce",
        )
        non_null = source.notna()
        failures = int((non_null & parsed.isna()).sum())
        denominator = int(non_null.sum())
        parse_failures = X.attrs.setdefault("date_parse_failures", {})
        parse_failures[name] = {
            "count": failures,
            "share": failures / denominator if denominator else 0.0,
            "sample_size": denominator,
            "format": spec.get("datetime_formats", {}).get(name),
        }
        X[name] = parsed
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


def transform_in_batches(
    transformer: Any,
    frame: pd.DataFrame,
    batch_size: int = 100_000,
    stage_callback: Any = None,
) -> Any:
    """Transform a linear-family frame into one preallocated float32 buffer.

    Each temporary ColumnTransformer result is bounded by ``batch_size``;
    output column names come from the fitted transformer, never from source.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    names = [str(name) for name in transformer.get_feature_names_out()]
    sparse_output = bool(getattr(transformer, "_glassbox_sparse_one_hot", False))
    group_seconds: dict[str, float] = {}
    if sparse_output:
        sparse_batches: list[Any] = []
        output = None
    else:
        sparse_batches = []
        output = np.empty((len(frame), len(names)), dtype=np.float32)
    for start in range(0, len(frame), batch_size):
        stop = min(start + batch_size, len(frame))
        batch = frame.iloc[start:stop]
        if sparse_output:
            if stage_callback is not None:
                stage_callback("transformer_transform:sparse_one_hot")
            group_started = time.perf_counter()
            sparse_result = transformer.transform(batch).tocsr().astype(np.float32)
            group_seconds["sparse_one_hot"] = (
                group_seconds.get("sparse_one_hot", 0.0)
                + time.perf_counter()
                - group_started
            )
            sparse_batches.append(sparse_result)
            del sparse_result, batch
            continue
        for name, fitted, columns in transformer.transformers_:
            if name == "remainder" or fitted == "drop":
                continue
            selected_columns = [columns] if isinstance(columns, str) else list(columns)
            if not selected_columns:
                continue
            group_slice = transformer.output_indices_[name]
            if group_slice.stop == group_slice.start:
                continue
            if stage_callback is not None:
                stage_callback(f"transformer_transform:{name}")
            group_started = time.perf_counter()
            result = fitted.transform(batch.loc[:, selected_columns])
            group_seconds[name] = group_seconds.get(name, 0.0) + (
                time.perf_counter() - group_started
            )
            if hasattr(result, "toarray"):
                values = np.asarray(result.toarray(), dtype=np.float32)
            elif hasattr(result, "to_numpy"):
                values = np.asarray(result.to_numpy(), dtype=np.float32)
            else:
                values = np.asarray(result, dtype=np.float32)
            output_width = group_slice.stop - group_slice.start
            shape = values.shape
            if len(shape) != 2 or shape[1] != output_width:
                raise ValueError(
                    f"preprocessor group {name!r} returned an unexpected shape"
                )
            assert output is not None
            output[start:stop, group_slice] = values
            del result, values
        del batch
    transformer._glassbox_group_transform_seconds = group_seconds
    if sparse_output:
        matrix_type = type(sparse_batches[0])
        data_parts = [matrix.data for matrix in sparse_batches]
        indices_parts = [matrix.indices for matrix in sparse_batches]
        indptr_parts = [sparse_batches[0].indptr]
        offset = int(sparse_batches[0].indptr[-1])
        for matrix in sparse_batches[1:]:
            indptr_parts.append(matrix.indptr[1:] + offset)
            offset += int(matrix.indptr[-1])
        combined = matrix_type(
            (
                np.concatenate(data_parts),
                np.concatenate(indices_parts),
                np.concatenate(indptr_parts),
            ),
            shape=(len(frame), len(names)),
        )
        del sparse_batches, data_parts, indices_parts, indptr_parts
        return combined
    assert output is not None
    return pd.DataFrame(output, columns=names)


def fit_preprocessor_in_groups(
    transformer: Any,
    frame: pd.DataFrame,
    target: pd.Series,
    stage_callback: Any = None,
) -> Any:
    """Fit each ColumnTransformer group without retaining group outputs.

    Standard ``ColumnTransformer.fit`` invokes ``fit_transform`` and
    materializes the combined transformed data before throwing it away. This
    fits groups independently while preserving full-training-row statistics.
    """
    transformer.n_features_in_ = frame.shape[1]
    transformer.feature_names_in_ = np.asarray(frame.columns, dtype=object)
    transformer._validate_column_callables(frame)
    transformer._validate_remainder(frame)
    fitted: list[tuple[str, Any, Any]] = []
    output_indices: dict[str, slice] = {}
    fit_seconds: dict[str, float] = {}
    offset = 0
    for name, current, columns, _weight in transformer._iter(
        fitted=False,
        column_as_labels=True,
        skip_drop=False,
        skip_empty_columns=False,
    ):
        if current == "drop":
            fitted.append((name, current, columns))
            output_indices[name] = slice(offset, offset)
            continue
        selected_columns = [columns] if isinstance(columns, str) else list(columns)
        fitted_transformer = current
        width = 0
        if current == "passthrough":
            fitted_transformer = FunctionTransformer()
            width = len(selected_columns)
        elif current != "drop" and selected_columns:
            names = [str(column) for column in selected_columns]
            if stage_callback is not None:
                stage_callback(f"transformer_fit:{name}")
            group_started = time.perf_counter()
            fitted_transformer.fit(frame.loc[:, names], target)
            fit_seconds[name] = time.perf_counter() - group_started
            if stage_callback is not None:
                stage_callback(f"transformer_fit:{name}")
            probe = fitted_transformer.transform(frame.loc[:, names].iloc[:1])
            width = int(probe.shape[1])
            del probe
        fitted.append((name, fitted_transformer, columns))
        output_indices[name] = slice(offset, offset + width)
        offset += width
    transformer.transformers_ = fitted
    transformer.output_indices_ = output_indices
    transformer._glassbox_group_fit_seconds = fit_seconds
    transformer.sparse_output_ = bool(
        getattr(transformer, "_glassbox_sparse_one_hot", False)
    )
    return transformer

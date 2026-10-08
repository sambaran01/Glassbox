"""Projection-only pandas feature loading with budget checks."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DataError
from glassbox.engine.protocol import DataEngine
from glassbox.engine.types import DatasetRef
from glassbox.modeling.preprocessing.planner import check_fits, estimate_memory_bytes
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.profiling.models import DatasetProfile
from glassbox.profiling.timing import StageTiming, measure_stage


def _cast_features(frame: pd.DataFrame, spec: PreprocessingSpec) -> pd.DataFrame:
    """Convert projected columns into stable compact pandas dtypes."""
    result = frame.copy(deep=False)
    for name in spec.numeric_columns:
        result[name] = pd.to_numeric(result[name], errors="coerce").astype(np.float32)
    for name in spec.boolean_columns:
        result[name] = result[name].astype(
            np.float32 if spec.model_family == "linear" else "boolean"
        )
    category_columns: Sequence[str] = (
        *spec.categorical_low_columns,
        *spec.categorical_high_columns,
        *spec.gbdt_categorical_columns,
    )
    for name in category_columns:
        result[name] = result[name].astype("category")
    for name in spec.datetime_columns:
        result[name] = pd.to_datetime(result[name], errors="coerce")
    return result


def load_features(
    engine: DataEngine,
    dataset_ref: DatasetRef,
    spec: PreprocessingSpec,
    problem: ProblemSpec,
    rows: int | None = None,
    *,
    profile: DatasetProfile,
    budget: ResourceBudget,
    timings: dict[str, StageTiming] | None = None,
    object_sizes: dict[str, int] | None = None,
    row_indices: np.ndarray[Any, np.dtype[np.int64]] | None = None,
) -> tuple[pd.DataFrame, pd.Series, np.ndarray[Any, np.dtype[np.int64]]]:
    """Project columns, drop null targets, and return original row indices."""
    row_limit = (
        len(row_indices)
        if row_indices is not None
        else profile.rows
        if rows is None
        else min(rows, profile.rows)
    )
    if row_limit < 0:
        raise ValueError("rows must be non-negative")
    estimate = estimate_memory_bytes(spec, row_limit, profile)
    check_fits(budget, estimate)
    features = [name for name in spec.included_columns if name != problem.target]
    if not features:
        raise DataError("Preprocessing plan contains no predictors")
    columns = [*features, problem.target]
    stages = timings if timings is not None else {}
    with measure_stage(stages, "engine_read_to_arrow"):
        row_reader = getattr(engine, "to_arrow_rows", None)
        if row_indices is not None and callable(row_reader):
            table = row_reader(dataset_ref, columns, pa.array(row_indices))
        else:
            table = engine.to_arrow(dataset_ref, columns=columns, limit=rows)
        if object_sizes is not None:
            object_sizes["arrow_table_bytes"] = max(
                object_sizes.get("arrow_table_bytes", 0), table.nbytes
            )
    with measure_stage(stages, "arrow_to_pandas"):
        frame = table.to_pandas()
    with measure_stage(stages, "row_selection"):
        target = frame.pop(problem.target)
        keep = target.notna().to_numpy()
        selected_indices = (
            row_indices
            if row_indices is not None
            else np.arange(len(keep), dtype=np.int64)
        )
        row_index = selected_indices[keep].astype(np.int64, copy=False)
        frame = frame.loc[keep]
        y = target.loc[keep].reset_index(drop=True)
    with measure_stage(stages, "dtype_casts"):
        X = _cast_features(frame, spec)
        if object_sizes is not None:
            object_sizes["raw_frame_bytes"] = max(
                object_sizes.get("raw_frame_bytes", 0),
                int(X.memory_usage(deep=True).sum()),
            )
    if len(y) == 0:
        raise DataError("No rows remain after dropping null targets")
    X.reset_index(drop=True, inplace=True)
    del table, frame
    return X, y, row_index

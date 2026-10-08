"""Projection-only pandas feature loading with budget checks."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DataError
from glassbox.engine.protocol import DataEngine
from glassbox.engine.types import DatasetRef
from glassbox.modeling.preprocessing.planner import check_fits, estimate_memory_bytes
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.profiling.models import DatasetProfile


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
) -> tuple[pd.DataFrame, pd.Series, np.ndarray[Any, np.dtype[np.int64]]]:
    """Project columns, drop null targets, and return original row indices."""
    row_limit = profile.rows if rows is None else min(rows, profile.rows)
    if row_limit < 0:
        raise ValueError("rows must be non-negative")
    estimate = estimate_memory_bytes(spec, row_limit, profile)
    check_fits(budget, estimate)
    features = [name for name in spec.included_columns if name != problem.target]
    if not features:
        raise DataError("Preprocessing plan contains no predictors")
    columns = [*features, problem.target]
    table = engine.to_arrow(dataset_ref, columns=columns, limit=rows)
    frame = table.to_pandas()
    target = frame.pop(problem.target)
    keep = target.notna().to_numpy()
    row_index = np.flatnonzero(keep).astype(np.int64)
    X = _cast_features(frame.loc[keep], spec)
    y = target.loc[keep].reset_index(drop=True)
    if len(y) == 0:
        raise DataError("No rows remain after dropping null targets")
    X.reset_index(drop=True, inplace=True)
    return X, y, row_index

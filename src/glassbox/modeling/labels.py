"""Portable class-label encoding shared by in-process and generated paths.

Only numpy and pandas are imported so this module can be copied verbatim into
an artifact's generated preprocessing module. Class values remain configuration
data and are never rendered into Python source.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def encode_class_labels(values: Any, classes: list[str]) -> np.ndarray[Any, Any]:
    """Map configured labels to stable integer codes; nulls are rejected."""
    mapping = {str(label).strip(): index for index, label in enumerate(classes)}
    labels = pd.Series(values, copy=False)
    result = np.empty(len(labels), dtype=np.int64)
    for index, value in enumerate(labels.to_numpy()):
        if pd.isna(value):
            raise ValueError("Cannot encode a null class label")
        key = str(value).strip()
        if key not in mapping:
            raise ValueError("Observed class is absent from the configured mapping")
        result[index] = mapping[key]
    return result


def decode_class_labels(values: Any, classes: list[str]) -> np.ndarray[Any, Any]:
    """Map integer codes back to the configured string labels."""
    codes = np.asarray(values)
    result = np.empty(codes.shape, dtype=object)
    for index, code in np.ndenumerate(codes):
        integer = int(code)
        if integer < 0 or integer >= len(classes):
            raise ValueError("Predicted class code is outside the configured mapping")
        result[index] = classes[integer]
    return result


def positive_class_code(problem: dict[str, Any]) -> int | None:
    """Resolve the positive class string to its stable integer code."""
    positive = problem.get("positive_class")
    if positive is None:
        return None
    classes = [str(value) for value in problem.get("classes", [])]
    try:
        return classes.index(str(positive))
    except ValueError as error:
        raise ValueError(
            "Positive class is absent from the configured mapping"
        ) from error

"""Portable metric and prediction helpers for generated evaluation code."""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import (  # type: ignore[import-untyped]
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    log_loss,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)


def _finite(value: float) -> float | None:
    return float(value) if np.isfinite(value) else None


def _classification_scores(
    y_score: Any, classes: np.ndarray[Any, Any], positive_class: Any | None
) -> np.ndarray[Any, Any] | None:
    if y_score is None:
        return None
    scores = np.asarray(y_score)
    if scores.ndim == 1:
        return scores.astype(float)
    if scores.ndim == 2 and scores.shape[1] >= 2:
        positive = positive_class if positive_class is not None else classes[-1]
        matches = np.flatnonzero(classes == positive)
        return scores[:, int(matches[0])] if len(matches) else scores[:, -1]
    return None


def compute_metrics(
    task: str,
    y_true: Any,
    y_pred: Any,
    y_score: Any = None,
    positive_class: Any | None = None,
    threshold: float | None = None,
) -> dict[str, Any]:
    """Compute finite task metrics; undefined values include reasons."""
    actual = np.asarray(y_true)
    predicted = np.asarray(y_pred)
    result: dict[str, Any] = {}
    if task == "regression":
        errors = predicted.astype(float) - actual.astype(float)
        mape_reason = (
            "MAPE is undefined when y_true contains zero"
            if np.any(actual == 0)
            else None
        )
        result.update(
            mae=_finite(mean_absolute_error(actual, predicted)),
            mse=_finite(mean_squared_error(actual, predicted)),
            rmse=_finite(float(np.sqrt(mean_squared_error(actual, predicted)))),
            r2=_finite(r2_score(actual, predicted)) if len(actual) > 1 else None,
            mape=(
                None
                if mape_reason
                else _finite(float(np.mean(np.abs(errors / actual.astype(float)))))
            ),
        )
        if len(actual) <= 1:
            result["r2_reason"] = "R2 requires at least two observations"
        if mape_reason:
            result["mape_reason"] = mape_reason
        return result

    labels = np.unique(np.concatenate((actual, predicted)))
    matrix_labels = np.unique(actual)
    result["accuracy"] = _finite(accuracy_score(actual, predicted))
    result["confusion_matrix"] = confusion_matrix(
        actual, predicted, labels=matrix_labels
    ).tolist()
    if task == "multiclass_classification":
        result["f1_macro"] = _finite(
            f1_score(actual, predicted, average="macro", zero_division=0)
        )
        result["f1_weighted"] = _finite(
            f1_score(actual, predicted, average="weighted", zero_division=0)
        )
        if y_score is None or len(matrix_labels) < 2:
            result["roc_auc_ovr"] = None
            result["roc_auc_ovr_reason"] = (
                "ROC AUC requires scores and at least two observed classes"
            )
        else:
            try:
                value = roc_auc_score(
                    actual,
                    np.asarray(y_score),
                    labels=labels,
                    multi_class="ovr",
                    average="macro",
                )
                result["roc_auc_ovr"] = _finite(float(value))
            except ValueError as exc:
                result["roc_auc_ovr"] = None
                result["roc_auc_ovr_reason"] = str(exc)
        try:
            result["log_loss"] = (
                _finite(log_loss(actual, y_score, labels=labels))
                if y_score is not None
                else None
            )
        except ValueError as exc:
            result["log_loss"] = None
            result["log_loss_reason"] = str(exc)
        return result

    requested_positive = (
        positive_class
        if positive_class is not None
        else (labels[-1] if len(labels) else None)
    )
    positive = next(
        (value for value in labels if str(value) == str(requested_positive)),
        requested_positive,
    )
    result["precision"] = _finite(
        precision_score(actual, predicted, pos_label=positive, zero_division=0)
    )
    result["recall"] = _finite(
        recall_score(actual, predicted, pos_label=positive, zero_division=0)
    )
    result["f1"] = _finite(
        f1_score(actual, predicted, pos_label=positive, zero_division=0)
    )
    score = _classification_scores(y_score, np.asarray(labels), positive)
    if score is None or len(np.unique(actual)) < 2:
        reason = "ROC AUC requires scores and both classes in y_true"
        result.update(
            roc_auc=None,
            roc_auc_reason=reason,
            average_precision=None,
            average_precision_reason=reason,
        )
    else:
        binary_actual = (actual == positive).astype(int)
        result["roc_auc"] = _finite(roc_auc_score(binary_actual, score))
        result["average_precision"] = _finite(
            average_precision_score(binary_actual, score)
        )
    try:
        result["log_loss"] = (
            _finite(log_loss(actual, y_score, labels=labels))
            if y_score is not None
            else None
        )
        if y_score is None:
            result["log_loss_reason"] = "Log loss requires class probability scores"
    except ValueError as exc:
        result["log_loss"] = None
        result["log_loss_reason"] = str(exc)
    result["threshold"] = float(threshold) if threshold is not None else None
    return result


def compute_bootstrap_intervals(
    task: str,
    y_true: Any,
    y_pred: Any,
    y_score: Any = None,
    positive_class: Any | None = None,
    *,
    repetitions: int = 500,
    confidence_level: float = 0.95,
    seed: int = 42,
) -> dict[str, dict[str, Any]]:
    """Calculate bounded percentile intervals by row-resampling predictions.

    Each repetition stores only one index vector and its metric outputs. Undefined
    samples are counted and omitted; no interval is returned without valid draws.
    """
    if repetitions < 1:
        raise ValueError("repetitions must be positive")
    if not 0 < confidence_level < 1:
        raise ValueError("confidence_level must be between zero and one")
    actual = np.asarray(y_true)
    predicted = np.asarray(y_pred)
    scores = None if y_score is None else np.asarray(y_score)
    if actual.ndim != 1 or predicted.ndim != 1 or len(actual) != len(predicted):
        raise ValueError(
            "bootstrap labels and predictions must be equal-length vectors"
        )
    if not len(actual):
        raise ValueError("bootstrap inputs must not be empty")
    if scores is not None and len(scores) != len(actual):
        raise ValueError("bootstrap scores must match the label row count")
    supported = (
        {"mae", "rmse", "r2"}
        if task == "regression"
        else {"average_precision", "roc_auc", "f1", "precision", "recall"}
        if task == "binary_classification"
        else {"f1_macro", "f1_weighted"}
    )
    if task != "regression" and scores is None:
        supported -= {"average_precision", "roc_auc"}
    rng = np.random.default_rng(seed)
    values: dict[str, list[float]] = {metric: [] for metric in supported}
    undefined = {metric: 0 for metric in supported}
    for _ in range(repetitions):
        indices = rng.integers(0, len(actual), size=len(actual))
        sampled_scores = None if scores is None else scores[indices]
        with warnings.catch_warnings():
            # Single-class draws are expected bootstrap outcomes; the per-draw
            # confusion matrix is unused and sklearn otherwise warns about shape.
            warnings.filterwarnings(
                "ignore",
                message="A single label was found in 'y_true' and 'y_pred'.*",
                category=UserWarning,
            )
            result = compute_metrics(
                task,
                actual[indices],
                predicted[indices],
                sampled_scores,
                positive_class,
            )
        for metric in supported:
            value = result.get(metric)
            if isinstance(value, (int, float)) and np.isfinite(float(value)):
                values[metric].append(float(value))
            else:
                undefined[metric] += 1
    alpha = (1.0 - confidence_level) / 2.0
    intervals: dict[str, dict[str, Any]] = {}
    for metric in sorted(supported):
        observations = values[metric]
        if observations:
            lower, upper = np.quantile(observations, [alpha, 1.0 - alpha])
            intervals[metric] = {
                "lower": float(lower),
                "upper": float(upper),
                "valid_repetitions": len(observations),
                "undefined_repetitions": undefined[metric],
                "confidence_level": confidence_level,
            }
        else:
            intervals[metric] = {
                "lower": None,
                "upper": None,
                "valid_repetitions": 0,
                "undefined_repetitions": undefined[metric],
                "confidence_level": confidence_level,
                "reason": "no valid bootstrap repetitions",
            }
    return intervals


def tune_threshold(y_valid: Any, score_valid: Any, metric: str = "f1") -> float:
    """Tune validation F1 in O(n log n); ties choose the largest threshold."""
    if metric != "f1":
        raise ValueError("Only validation F1 threshold tuning is supported")
    y = np.asarray(y_valid)
    scores = np.asarray(score_valid, dtype=float)
    if y.ndim != 1 or scores.ndim != 1 or len(y) != len(scores) or not len(y):
        raise ValueError(
            "validation labels and scores must be non-empty vectors of equal length"
        )
    candidates = np.unique(np.concatenate(([0.0, 1.0], scores)))
    order = np.argsort(scores, kind="stable")
    sorted_scores = scores[order]
    sorted_positive = (y[order] == 1).astype(np.int64)
    positive_below = np.concatenate(([0], np.cumsum(sorted_positive)))
    first_included = np.searchsorted(sorted_scores, candidates, side="left")
    true_positive = int(np.sum(y == 1)) - positive_below[first_included]
    predicted_positive = len(y) - first_included
    denominator = predicted_positive + int(np.sum(y == 1))
    f1_values = np.divide(
        2.0 * true_positive,
        denominator,
        out=np.zeros(len(candidates), dtype=float),
        where=denominator != 0,
    )
    best_score = float(np.max(f1_values))
    # candidates are ascending, so the final exact tie is the largest threshold.
    return float(candidates[np.flatnonzero(f1_values == best_score)[-1]])


def predict_in_batches(
    model_or_pipeline: Any,
    X: pd.DataFrame | np.ndarray[Any, Any],
    batch_size: int,
    *,
    method: str = "predict",
) -> np.ndarray[Any, Any]:
    """Predict in row batches with output equal to unbatched model prediction."""
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    outputs = [
        getattr(model_or_pipeline, method)(
            X.iloc[start : start + batch_size]
            if isinstance(X, pd.DataFrame)
            else X[start : start + batch_size]
        )
        for start in range(0, len(X), batch_size)
    ]
    if not outputs:
        return np.asarray([])
    return np.concatenate([np.asarray(output) for output in outputs])


def metric_direction(name: str) -> str:
    """Return whether a metric should be maximized or minimized."""
    return "minimize" if name in {"rmse", "mse", "mae", "mape"} else "maximize"


def primary_metric(task: str, minority_share: float | None = None) -> str:
    """Choose the default metric, using AP for imbalanced binary tasks."""
    if task == "binary_classification":
        return (
            "average_precision"
            if minority_share is not None and minority_share < 0.2
            else "roc_auc"
        )
    if task == "multiclass_classification":
        return "f1_macro"
    if task == "regression":
        return "rmse"
    raise ValueError(f"Unsupported task: {task}")


def evaluate_on_test(testset_wrapper: Any, run_id: str, evaluator: Any) -> Any:
    """Open a TestSet lockbox once and pass its indices to the supplied evaluator."""
    indices = testset_wrapper.access(run_id)
    return evaluator(indices)

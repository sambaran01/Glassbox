"""Bounded, reproducible model diagnostics used by generated training artifacts."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from typing import Any

import numpy as np

SCHEMA_VERSION = 1
MAX_DIAGNOSTIC_ROWS = 2_000
MAX_CONFUSION_CLASSES = 50
MAX_INLINE_IMPORTANCE = 100


def deterministic_sample_indices(
    row_count: int, *, maximum: int = MAX_DIAGNOSTIC_ROWS, seed: int = 42
) -> np.ndarray[Any, Any]:
    """Return a stable, sorted row sample without replacement."""
    if row_count < 0 or maximum < 1:
        raise ValueError("row_count must be non-negative and maximum must be positive")
    if row_count <= maximum:
        return np.arange(row_count, dtype=np.int64)
    indices = np.random.default_rng(seed).choice(row_count, size=maximum, replace=False)
    return np.sort(np.asarray(indices, dtype=np.int64))


def classification_diagnostics(
    actual: Any, predicted: Any, class_labels: Sequence[Any]
) -> dict[str, Any]:
    """Return exact confusion counts and per-class metrics in approved label order."""
    y_true = np.asarray(actual, dtype=np.int64).reshape(-1)
    y_pred = np.asarray(predicted, dtype=np.int64).reshape(-1)
    if y_true.size != y_pred.size:
        raise ValueError("actual and predicted class arrays must have equal length")
    class_count = len(class_labels)
    if class_count == 0:
        raise ValueError("classification diagnostics require at least one class")
    if np.any(y_true < 0) or np.any(y_true >= class_count):
        raise ValueError("actual class code is outside the approved class ordering")
    if np.any(y_pred < 0) or np.any(y_pred >= class_count):
        raise ValueError("predicted class code is outside the approved class ordering")
    if class_count > MAX_CONFUSION_CLASSES:
        return {
            "status": "matrix_unavailable",
            "reason": (
                f"The exact matrix has {class_count} classes; the interactive matrix "
                f"is limited to {MAX_CONFUSION_CLASSES}. Class support and metrics "
                "are still included."
            ),
            "rows": int(y_true.size),
            "source_partition_rows": int(y_true.size),
            "partition_scope": "exact_partition",
            "class_labels": list(class_labels),
            "support": np.bincount(y_true, minlength=class_count).astype(int).tolist(),
            "per_class": _per_class_without_matrix(y_true, y_pred, class_labels),
        }

    matrix = np.zeros((class_count, class_count), dtype=np.int64)
    if y_true.size:
        np.add.at(matrix, (y_true, y_pred), 1)
    support = matrix.sum(axis=1)
    predicted_support = matrix.sum(axis=0)
    per_class: list[dict[str, Any]] = []
    for index, label in enumerate(class_labels):
        true_positive = int(matrix[index, index])
        precision = _safe_ratio(true_positive, int(predicted_support[index]))
        recall = _safe_ratio(true_positive, int(support[index]))
        f1 = (
            None
            if precision is None or recall is None or precision + recall == 0
            else 2.0 * precision * recall / (precision + recall)
        )
        per_class.append(
            {
                "label": label,
                "support": int(support[index]),
                "predicted_support": int(predicted_support[index]),
                "precision": precision,
                "recall": recall,
                "f1": f1,
            }
        )
    total = int(support.sum())
    correct = int(np.trace(matrix))
    recalls = [item["recall"] for item in per_class if item["recall"] is not None]
    return {
        "status": "available",
        "rows": int(y_true.size),
        "source_partition_rows": int(y_true.size),
        "partition_scope": "exact_partition",
        "class_labels": list(class_labels),
        "matrix": matrix.astype(int).tolist(),
        "normalization": "none",
        "support": support.astype(int).tolist(),
        "per_class": per_class,
        "accuracy": _safe_ratio(correct, total),
        "balanced_accuracy": (
            float(sum(float(value) for value in recalls) / len(recalls))
            if recalls
            else None
        ),
    }


def _per_class_without_matrix(
    y_true: np.ndarray[Any, Any],
    y_pred: np.ndarray[Any, Any],
    class_labels: Sequence[Any],
) -> list[dict[str, Any]]:
    support = np.bincount(y_true, minlength=len(class_labels))
    predicted_support = np.bincount(y_pred, minlength=len(class_labels))
    true_positive = np.bincount(y_true[y_true == y_pred], minlength=len(class_labels))
    output: list[dict[str, Any]] = []
    for index, label in enumerate(class_labels):
        class_true_positive = int(true_positive[index])
        class_support = int(support[index])
        class_predicted_support = int(predicted_support[index])
        precision = _safe_ratio(class_true_positive, class_predicted_support)
        recall = _safe_ratio(class_true_positive, class_support)
        output.append(
            {
                "label": label,
                "support": class_support,
                "predicted_support": class_predicted_support,
                "precision": precision,
                "recall": recall,
                "f1": (
                    None
                    if precision is None or recall is None or precision + recall == 0
                    else 2.0 * precision * recall / (precision + recall)
                ),
            }
        )
    return output


def regression_diagnostics(
    actual: Any,
    predicted: Any,
    *,
    seed: int = 42,
    maximum_sample: int = MAX_DIAGNOSTIC_ROWS,
    histogram_bins: int = 24,
) -> dict[str, Any]:
    """Summarize exact residual statistics and a deterministic bounded point sample."""
    y_true = np.asarray(actual, dtype=np.float64).reshape(-1)
    y_pred = np.asarray(predicted, dtype=np.float64).reshape(-1)
    if y_true.size != y_pred.size:
        raise ValueError(
            "actual and predicted regression arrays must have equal length"
        )
    if not np.all(np.isfinite(y_true)) or not np.all(np.isfinite(y_pred)):
        raise ValueError(
            "regression diagnostics require finite actual and predicted values"
        )
    sample_indices = deterministic_sample_indices(
        int(y_true.size), maximum=maximum_sample, seed=seed
    )
    sample_residual = y_true[sample_indices] - y_pred[sample_indices]
    histogram: dict[str, Any]
    if sample_residual.size:
        counts, edges = np.histogram(sample_residual, bins=histogram_bins)
        histogram = {
            "counts": counts.astype(int).tolist(),
            "edges": [float(value) for value in edges],
            "definition": "Equal-width bins over the deterministic residual sample.",
            "sample_size": int(sample_residual.size),
            "total_rows": int(y_true.size),
            "is_sampled": bool(sample_residual.size < y_true.size),
        }
    else:
        histogram = {
            "counts": [],
            "edges": [],
            "definition": "No rows.",
            "sample_size": 0,
            "total_rows": 0,
            "is_sampled": False,
        }
    quantiles = (
        np.quantile(sample_residual, [0.05, 0.25, 0.5, 0.75, 0.95])
        if sample_residual.size
        else np.asarray([], dtype=np.float64)
    )
    residual_sum = 0.0
    absolute_sum = 0.0
    squared_sum = 0.0
    residual_count = 0
    for start in range(0, int(y_true.size), 100_000):
        end = min(start + 100_000, int(y_true.size))
        residual_chunk = y_true[start:end] - y_pred[start:end]
        residual_sum += float(np.sum(residual_chunk, dtype=np.float64))
        absolute_sum += float(np.sum(np.abs(residual_chunk), dtype=np.float64))
        squared_sum += float(np.sum(np.square(residual_chunk), dtype=np.float64))
        residual_count += len(residual_chunk)
    return {
        "status": "available",
        "rows": int(y_true.size),
        "source_partition_rows": int(y_true.size),
        "partition_scope": "exact_partition",
        "residual_definition": "actual - predicted",
        "statistics_scope": "exact_chunked_over_input_rows",
        "histogram_scope": "deterministic_bounded_sample",
        "mean_residual": (
            _finite(residual_sum / residual_count) if residual_count else None
        ),
        "mean_absolute_residual": (
            _finite(absolute_sum / residual_count) if residual_count else None
        ),
        "rmse": (
            _finite(float(np.sqrt(squared_sum / residual_count)))
            if residual_count
            else None
        ),
        "quantiles": {
            key: _finite(float(value))
            for key, value in zip(
                ("p05", "p25", "p50", "p75", "p95"), quantiles, strict=True
            )
        },
        "histogram": histogram,
        "sample": {
            "method": "uniform_without_replacement_sorted_by_source_order",
            "seed": int(seed),
            "sample_size": int(sample_indices.size),
            "total_rows": int(y_true.size),
            "is_sampled": bool(sample_indices.size < y_true.size),
            "points": [
                {
                    "actual": float(y_true[index]),
                    "predicted": float(y_pred[index]),
                    "residual": float(sample_residual[sample_position]),
                }
                for sample_position, index in enumerate(sample_indices)
            ],
        },
    }


def mark_sampled_prediction_scope(
    classification: dict[str, Any] | None,
    regression: dict[str, Any] | None,
    *,
    source_partition_rows: int,
) -> None:
    """Mark diagnostic predictions as sampled when they do not cover a split."""
    for section in (classification, regression):
        if section is None:
            continue
        section["partition_scope"] = "sampled_validation_predictions"
        section["source_partition_rows"] = int(source_partition_rows)
    if regression is not None:
        regression["statistics_scope"] = "exact_chunked_over_sampled_prediction_rows"


def extract_learning_history(estimator: Any) -> dict[str, Any]:
    """Expose only native iteration history already produced by the estimator."""
    raw = getattr(estimator, "evals_result_", None)
    if not isinstance(raw, dict):
        booster = getattr(estimator, "booster_", None)
        getter = getattr(booster, "evals_result", None)
        if callable(getter):
            try:
                raw = getter()
            except Exception:  # An optional vendor history must not fail packaging.
                raw = None
    if not isinstance(raw, dict) or not raw:
        return {
            "status": "unavailable",
            "reason": (
                "This estimator execution did not expose persisted per-iteration "
                "evaluation history. Glassbox did not refit the model to create "
                "a curve."
            ),
            "series": [],
        }
    metrics: list[tuple[str, str, list[float]]] = []
    for dataset_name, dataset_metrics in raw.items():
        if not isinstance(dataset_metrics, dict):
            continue
        for metric_name, values in dataset_metrics.items():
            try:
                values_list = [_finite(float(value)) for value in values]
            except (TypeError, ValueError):
                continue
            if values_list and all(value is not None for value in values_list):
                metrics.append(
                    (
                        str(dataset_name),
                        str(metric_name),
                        [value for value in values_list if value is not None],
                    )
                )
    if not metrics:
        return {
            "status": "unavailable",
            "reason": "The estimator returned no finite iteration history.",
            "series": [],
        }
    metric_name = metrics[0][1]
    series = [
        {
            "partition": dataset_name,
            "metric": name,
            "values": values,
            "iterations": list(range(1, len(values) + 1)),
        }
        for dataset_name, name, values in metrics
        if name == metric_name
    ]
    validation = next(
        (dataset for dataset, _, _ in metrics if "valid" in dataset.lower()), None
    )
    return {
        "status": "available",
        "metric": metric_name,
        "metric_direction": _metric_direction(metric_name),
        "series": series,
        "best_iteration": getattr(estimator, "best_iteration_", None),
        "scope": "iterations_recorded_during_the_approved_fit",
        "validation_values_available": validation is not None,
    }


def compute_feature_importance(
    estimator: Any, feature_names: Sequence[str], model_name: str
) -> dict[str, Any]:
    """Return native model importance with an explicit method and feature space."""
    values: np.ndarray[Any, Any] | None = None
    method: str | None = None
    if model_name == "lightgbm":
        booster = getattr(estimator, "booster_", estimator)
        importance = getattr(booster, "feature_importance", None)
        if callable(importance):
            try:
                values = np.asarray(importance(importance_type="gain"), dtype=float)
                method = "lightgbm_gain"
            except (TypeError, ValueError):
                values = None
    elif model_name == "xgboost":
        booster = getattr(estimator, "get_booster", lambda: estimator)()
        getter = getattr(booster, "get_score", None)
        if callable(getter):
            try:
                scores = getter(importance_type="gain")
                values = np.asarray(
                    [
                        float(scores.get(name, scores.get(f"f{index}", 0.0)))
                        for index, name in enumerate(feature_names)
                    ],
                    dtype=float,
                )
                method = "xgboost_gain"
            except (TypeError, ValueError):
                values = None
    elif model_name in {"random_forest", "hist_gradient_boosting"}:
        candidate = getattr(estimator, "feature_importances_", None)
        if candidate is not None:
            values = np.asarray(candidate, dtype=float).reshape(-1)
            method = "impurity_decrease"
    elif model_name in {"logistic", "sgd_classifier", "sgd_regressor"}:
        candidate = getattr(estimator, "coef_", None)
        if candidate is not None:
            coefficients = np.asarray(candidate, dtype=float)
            if coefficients.ndim == 1:
                values = np.abs(coefficients)
            else:
                values = np.mean(np.abs(coefficients), axis=0)
            method = "mean_absolute_coefficient_magnitude"
    elif model_name == "dummy":
        return {
            "status": "unavailable",
            "reason": "Dummy estimators do not model feature dependence.",
            "method": None,
            "feature_space": "none",
            "entries": [],
            "total_features": 0,
        }

    if values is None:
        return {
            "status": "unavailable",
            "reason": (
                "This estimator does not expose a supported native importance method."
            ),
            "method": None,
            "feature_space": "transformed_features",
            "entries": [],
            "total_features": 0,
        }
    if len(values) != len(feature_names) or not np.all(np.isfinite(values)):
        return {
            "status": "unavailable",
            "reason": (
                "Estimator importance does not match the persisted feature schema."
            ),
            "method": method,
            "feature_space": "transformed_features",
            "entries": [],
            "total_features": 0,
        }
    order = np.argsort(-values, kind="stable")
    entries = [
        {
            "feature": str(feature_names[index]),
            "value": float(values[index]),
            "rank": rank,
        }
        for rank, index in enumerate(order, start=1)
    ]
    return {
        "status": "available",
        "reason": None,
        "method": method,
        "feature_space": "transformed_features",
        "interpretation": (
            "Importance describes model dependence under this estimator-specific "
            "method; it is not evidence of causality. Encoded names refer to the "
            "transformed feature schema."
        ),
        "entries": entries,
        "total_features": len(entries),
        "truncated_inline": len(entries) > MAX_INLINE_IMPORTANCE,
        "inline_limit": MAX_INLINE_IMPORTANCE,
    }


def generalization_assessment(
    train_metrics: dict[str, Any] | None,
    validation_metrics: dict[str, Any] | None,
    *,
    primary_metric: str,
    metric_direction: str,
    validation_rows: int,
    validation_test_metrics: dict[str, Any] | None = None,
    baseline_validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Report measured gaps and a conservative accuracy-only uncertainty check."""
    train_value = _metric_value(train_metrics, primary_metric)
    validation_value = _metric_value(validation_metrics, primary_metric)
    test_value = _metric_value(validation_test_metrics, primary_metric)
    if train_value is None or validation_value is None:
        assessment = "insufficient_evidence"
        explanation = (
            "Training and validation values for the selected metric are not both "
            "available."
        )
        threshold = None
    else:
        gap = train_value - validation_value
        if metric_direction == "minimize":
            gap = validation_value - train_value
        threshold = None
        if primary_metric == "accuracy" and validation_rows > 0:
            threshold = 2.0 * math.sqrt(
                max(validation_value * (1.0 - validation_value), 0.0) / validation_rows
            )
            assessment = (
                "possible_overfitting" if gap > threshold else "no_strong_warning"
            )
            explanation = (
                "The train-to-validation accuracy gap is compared with a two-standard-"
                "error binomial reference based on validation support. This is a "
                "review "
                "signal, not a certainty or a universal threshold."
            )
        else:
            assessment = "insufficient_evidence"
            explanation = (
                "The measured gap is shown, but Glassbox has no calibrated uncertainty "
                "rule for this selected metric and will not label it overfit or "
                "underfit."
            )
    gap_value = None
    if train_value is not None and validation_value is not None:
        gap_value = (
            train_value - validation_value
            if metric_direction != "minimize"
            else validation_value - train_value
        )
    return {
        "status": assessment,
        "assessment": assessment,
        "metric": primary_metric,
        "metric_direction": metric_direction,
        "train_value": train_value,
        "validation_value": validation_value,
        "test_value": test_value,
        "generalization_gap": gap_value,
        "accuracy_reference_threshold": threshold,
        "baseline_validation": _metric_value(baseline_validation, primary_metric),
        "explanation": explanation,
        "limitations": [
            "The training value may be sampled; its sample size is recorded "
            "separately.",
            "The held-out test partition is reported only after the existing final "
            "evaluation.",
            "The comparison does not prove causal or leakage-free generalization.",
        ],
        "recommendations": [],
    }


def append_test_partition(
    report: dict[str, Any],
    actual: Any,
    predicted: Any,
    test_metrics: dict[str, Any],
    *,
    task: str,
    class_labels: Sequence[Any],
    seed: int,
    primary_metric: str,
    metric_direction: str,
) -> dict[str, Any]:
    """Attach diagnostics from the existing one-use final test evaluation."""
    y_true = np.asarray(actual).reshape(-1)
    y_pred = np.asarray(predicted).reshape(-1)
    if y_true.size != y_pred.size:
        raise ValueError("test actual and prediction arrays must have equal length")
    if task == "regression":
        y_true = np.asarray(y_true, dtype=np.float64)
        y_pred = np.asarray(y_pred, dtype=np.float64)
        detail = {
            "status": "exact",
            "rows": int(y_true.size),
            "metrics": test_metrics,
            "classification": None,
            "regression": regression_diagnostics(y_true, y_pred, seed=seed),
        }
    else:
        detail = {
            "status": "exact",
            "rows": int(y_true.size),
            "metrics": test_metrics,
            "classification": classification_diagnostics(y_true, y_pred, class_labels),
            "regression": None,
        }
    partitions = report.get("partitions")
    split = report.get("split")
    if not isinstance(partitions, dict) or not isinstance(split, dict):
        raise ValueError("diagnostic report has no partition or split details")
    counts = split.get("counts")
    if not isinstance(counts, dict):
        raise ValueError("diagnostic report has no split counts")
    partitions["test"] = detail
    counts["test"] = int(y_true.size)
    counts["eligible"] = sum(
        int(counts.get(key, 0)) for key in ("train", "validation", "test", "omitted")
    )
    counts["original"] = int(counts["eligible"]) + int(counts["excluded"])
    percentages = split.get("percentages")
    if isinstance(percentages, dict):
        for key in ("train", "validation", "test", "omitted"):
            percentages[key] = round(
                int(counts.get(key, 0)) / max(int(counts["eligible"]), 1) * 100.0,
                6,
            )
    distribution = split.get("class_distribution")
    if task != "regression" and isinstance(distribution, dict):
        encoded = np.asarray(y_true, dtype=np.int64)
        class_counts = np.bincount(encoded, minlength=len(class_labels))
        distribution["test"] = {
            str(label): int(class_counts[index])
            for index, label in enumerate(class_labels)
        }
    previous_generalization = report.get("generalization")
    baseline = (
        previous_generalization.get("baseline_validation")
        if isinstance(previous_generalization, dict)
        else None
    )
    baseline_metrics = (
        {primary_metric: baseline} if isinstance(baseline, (int, float)) else None
    )
    report["generalization"] = generalization_assessment(
        partitions.get("train", {}).get("metrics"),
        partitions.get("validation", {}).get("metrics"),
        primary_metric=primary_metric,
        metric_direction=metric_direction,
        validation_rows=int(partitions.get("validation", {}).get("rows", 0)),
        validation_test_metrics=test_metrics,
        baseline_validation=baseline_metrics,
    )
    validate_diagnostics_report(report)
    return report


def validate_diagnostics_report(report: dict[str, Any]) -> None:
    """Fail generated execution on malformed provenance, counts, or non-finite JSON."""
    if report.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported diagnostic schema version")
    provenance = report.get("provenance")
    if not isinstance(provenance, dict):
        raise ValueError("diagnostic provenance must be an object")
    required = (
        "dataset_identity",
        "schema_identity",
        "model_identity",
        "task",
        "training_mode",
    )
    if any(
        not isinstance(provenance.get(key), str) or not provenance[key]
        for key in required
    ):
        raise ValueError("diagnostic provenance is incomplete")
    split = report.get("split")
    counts = split.get("counts") if isinstance(split, dict) else None
    if not isinstance(counts, dict):
        raise ValueError("diagnostic split counts are missing")
    keys = (
        "original",
        "eligible",
        "excluded",
        "train",
        "validation",
        "test",
        "omitted",
    )
    if any(type(counts.get(key)) is not int or counts[key] < 0 for key in keys):
        raise ValueError("diagnostic split counts must be non-negative integers")
    if counts["original"] != counts["eligible"] + counts["excluded"]:
        raise ValueError("original rows must equal eligible plus excluded rows")
    if (
        counts["eligible"]
        != counts["train"] + counts["validation"] + counts["test"] + counts["omitted"]
    ):
        raise ValueError(
            "eligible rows must equal the partition counts plus omitted rows"
        )
    try:
        json.dumps(report, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("diagnostic report must contain finite JSON values") from exc


def _safe_ratio(numerator: int, denominator: int) -> float | None:
    return None if denominator == 0 else float(numerator / denominator)


def _finite(value: float) -> float | None:
    return float(value) if math.isfinite(float(value)) else None


def _metric_value(metrics: dict[str, Any] | None, key: str) -> float | None:
    if metrics is None:
        return None
    value = metrics.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return _finite(float(value))


def _metric_direction(metric: str) -> str:
    return (
        "minimize"
        if any(token in metric.lower() for token in ("loss", "error", "rmse", "mae"))
        else "maximize"
    )

"""Portable final evaluation with a persistent one-use marker."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import joblib
from preprocessing import (
    encode_class_labels,
    load_features_from_parquet,
    positive_class_code,
    split_indices,
)
from diagnostics import (
    append_test_partition,
)

"""Portable metric and prediction helpers for generated evaluation code."""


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



def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--final", action="store_true")
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--test-shards", type=Path)
    parser.add_argument("--split-identity")
    parser.add_argument("--plan-identity")
    args = parser.parse_args()
    if not args.final:
        parser.error("--final is required")
    marker = args.out / "test_evaluated.json"
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        with marker.open("x", encoding="utf-8") as claim:
            json.dump({"evaluated": False, "claimed": True}, claim)
    except FileExistsError:
        print(
            "Test set has already been evaluated in this output directory",
            file=sys.stderr,
        )
        return 4
    config_path = Path(__file__).with_name("config.json")
    if not config_path.is_file():
        config_path = args.model.parent.parent / "config" / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    validation_path = args.model.parent / "metrics.json"
    validation_metrics = json.loads(validation_path.read_text(encoding="utf-8"))
    validation = validation_metrics.get("validation", {})
    threshold = validation.get("threshold")
    problem = config["problem"]
    if config.get("training_mode") == "OUT_OF_CORE" and config["model"]["name"] != "dummy":
        if args.test_shards is None or args.split_identity is None:
            parser.error("OUT_OF_CORE evaluation requires verified test shards")
        from out_of_core import evaluate_test_batches

        result = evaluate_test_batches(
            config,
            model_dir=args.model,
            test_path=args.test_shards,
            split_identity=args.split_identity,
            plan_identity=args.plan_identity,
        )
        complete_metrics = json.loads(validation_path.read_text(encoding="utf-8"))
        complete_metrics["test"] = result
        validation_path.write_text(
            json.dumps(complete_metrics, ensure_ascii=False, indent=2, allow_nan=False)
            + "\n",
            encoding="utf-8",
        )
        _append_test_diagnostics(args.out, config, result, None, None)
        marker.write_text(
            json.dumps({"evaluated": True, "rows": result.get("rows")}, indent=2),
            encoding="utf-8",
        )
        return 0
    target = problem["target"]
    split_columns = [target]
    if config["split"].get("timestamp_column"):
        split_columns.append(config["split"]["timestamp_column"])
    if config["split"].get("group_column"):
        split_columns.append(config["split"]["group_column"])
    split_frame = pq.read_table(
        args.data, columns=list(dict.fromkeys(split_columns))
    ).to_pandas()
    all_labels = split_frame[target]
    label_mask = all_labels.notna()
    if problem_task := config["problem"]["task"]:
        if problem_task != "regression" and (
            pd.api.types.is_string_dtype(all_labels.dtype) or all_labels.dtype == object
        ):
            label_mask &= all_labels.astype("string").str.strip().ne("")
    non_null_rows = np.flatnonzero(label_mask.to_numpy()).astype(np.int64)
    labels = all_labels.loc[label_mask].to_numpy()
    if problem_task != "regression":
        labels = encode_class_labels(labels, list(problem["classes"]))
    timestamps = (
        split_frame.loc[label_mask, config["split"]["timestamp_column"]].to_numpy()
        if config["split"].get("timestamp_column")
        else None
    )
    groups = (
        split_frame.loc[label_mask, config["split"]["group_column"]].to_numpy()
        if config["split"].get("group_column")
        else None
    )
    _train, _valid, test, _reason = split_indices(
        labels,
        len(labels),
        int(config["split"]["seed"]),
        config["split"]["strategy"],
        (
            config["split"]["train_fraction"],
            config["split"]["valid_fraction"],
            config["split"]["test_fraction"],
        ),
        int(config["split"]["min_stratum_size"]),
        timestamps=timestamps,
        groups=groups,
        temporal_gap_seconds=float(config["split"].get("temporal_gap_seconds", 0.0)),
    )
    test_rows = non_null_rows[test]
    model = joblib.load(args.model / "model.joblib")
    if config["model"]["name"] == "dummy":
        y_test = pd.Series(labels[test]).reset_index(drop=True)
        X_test = np.zeros((len(y_test), 1), dtype=np.float32)
    else:
        X_test, y_test, _ = load_features_from_parquet(
            args.data, config["preprocessing"], problem, test_rows
        )
        if problem_task != "regression":
            y_test = encode_class_labels(y_test, list(problem["classes"]))
    date_parse_failures = getattr(X_test, "attrs", {}).get("date_parse_failures", {})
    prediction = predict_in_batches(model, X_test, 50_000)
    score = None
    if problem["task"] == "binary_classification" and hasattr(model, "predict_proba"):
        probabilities = predict_in_batches(
            model, X_test, 50_000, method="predict_proba"
        )
        classes = np.asarray(model.classes_)
        index = int(np.flatnonzero(classes == positive_class_code(problem))[0])
        score = probabilities[:, index]
        positive_label = classes[index]
        negative = next(
            value for value in classes if value != positive_class_code(problem)
        )
        prediction = (
            np.where(score >= float(threshold), positive_label, negative)
            if threshold is not None
            else prediction
        )
    elif problem["task"] == "multiclass_classification" and hasattr(
        model, "predict_proba"
    ):
        score = predict_in_batches(model, X_test, 50_000, method="predict_proba")
    result = compute_metrics(
        problem["task"],
        y_test,
        prediction,
        score,
        positive_class_code(problem),
        threshold,
    )
    search_config = config.get("search", {})
    bootstrap_repetitions = int(search_config.get("bootstrap_repetitions", 0))
    if bootstrap_repetitions:
        result["bootstrap_ci"] = compute_bootstrap_intervals(
            problem["task"],
            y_test,
            prediction,
            score,
            positive_class_code(problem),
            repetitions=bootstrap_repetitions,
            confidence_level=float(search_config.get("confidence_level", 0.95)),
            seed=int(search_config.get("seed", config["seed"])),
        )
    if problem["task"] != "regression":
        result["class_mapping"] = {
            str(index): str(label) for index, label in enumerate(problem["classes"])
        }
    result["date_parse_failures"] = date_parse_failures
    marker.write_text(
        json.dumps({"evaluated": True, "rows": len(y_test)}, indent=2), encoding="utf-8"
    )
    validation_metrics["test"] = result
    (args.out / "metrics.json").write_text(
        json.dumps(validation_metrics, allow_nan=False, indent=2), encoding="utf-8"
    )
    _append_test_diagnostics(args.out, config, result, y_test, prediction)
    print(
        json.dumps(
            {"stage": "final_evaluation", "rows": len(y_test), "metrics": result}
        ),
        flush=True,
    )
    return 0


def _append_test_diagnostics(
    output: Path,
    config: dict[str, object],
    test_metrics: dict[str, object],
    actual: object | None,
    predicted: object | None,
) -> None:
    path = output / "diagnostics.json"
    if not path.is_file() or actual is None or predicted is None:
        return
    report = json.loads(path.read_text(encoding="utf-8"))
    problem = config["problem"]
    assert isinstance(problem, dict)
    append_test_partition(
        report,
        actual,
        predicted,
        test_metrics,
        task=str(problem["task"]),
        class_labels=list(problem.get("classes", [])),
        seed=int(config.get("seed", 42)),
        primary_metric=str(problem["primary_metric"]),
        metric_direction=str(problem["metric_direction"]),
    )
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main())

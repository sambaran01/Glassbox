"""Generated batch-driven execution helpers for approved out-of-core models."""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace
from collections.abc import Callable
from typing import Any

import joblib
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from glassbox.core.budget import ResourceBudget
from glassbox.engine.batches import ParquetShardBatchSource
from glassbox.modeling.incremental import (
    IncrementalPreprocessor,
    _target_values,
    incremental_memory_estimate,
    train_incremental,
)
from glassbox.modeling.incremental_config import IncrementalTrainingConfig
from glassbox.modeling.incremental_config import (
    LightGBMSequenceConfig,
    XGBoostExternalMemoryConfig,
)
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.evaluation import compute_metrics, compute_bootstrap_intervals
from diagnostics import (
    append_test_partition,
    classification_diagnostics,
    compute_feature_importance,
    extract_learning_history,
    generalization_assessment,
    mark_sampled_prediction_scope,
    regression_diagnostics,
    validate_diagnostics_report,
)


def _runtime_config(payload: dict[str, Any]) -> SimpleNamespace:
    return SimpleNamespace(
        model=SimpleNamespace(**payload["model"]),
        problem=SimpleNamespace(**payload["problem"]),
        preprocessing=PreprocessingSpec.model_validate(payload["preprocessing"]),
        incremental_training=(
            IncrementalTrainingConfig.model_validate(payload["incremental_training"])
            if payload.get("incremental_training") is not None
            else None
        ),
        lightgbm_sequence=(
            LightGBMSequenceConfig.model_validate(payload["lightgbm_sequence"])
            if payload.get("lightgbm_sequence") is not None
            else None
        ),
        xgboost_external_memory=(
            XGBoostExternalMemoryConfig.model_validate(
                payload["xgboost_external_memory"]
            )
            if payload.get("xgboost_external_memory") is not None
            else None
        ),
        budget=ResourceBudget.model_validate(payload["budget"]),
        training_mode=payload["training_mode"],
        search=SimpleNamespace(**payload["search"]),
        cleaning=payload.get("cleaning"),
        feature_engineering=payload.get("feature_engineering"),
        seed=int(payload["seed"]),
        dataset_hash=str(payload["dataset_hash"]),
        schema_hash=str(payload["schema_hash"]),
        sample_rows=payload.get("sample_rows"),
        primary_metric=str(payload["primary_metric"]),
    )


def _write_diagnostics(
    output: Path,
    config: SimpleNamespace,
    result: dict[str, Any],
    *,
    context_path: Path | None,
    partition_identity: str,
    plan_identity: str | None,
    experiment_id: str | None,
    training_job_id: str | None,
    model: Any,
    feature_names: list[str],
) -> None:
    if context_path is not None:
        context_document = json.loads(context_path.read_text(encoding="utf-8"))
        split = context_document
    else:
        train_rows = int(result.get("rows_per_epoch", 0))
        validation_rows = int(
            result.get("validation_rows", len(result.get("y_validation", [])))
        )
        total = train_rows + validation_rows
        split = {
            "strategy": "unknown",
            "seed": config.seed,
            "identity": partition_identity,
            "counts": {
                "original": total,
                "eligible": total,
                "excluded": 0,
                "train": train_rows,
                "validation": validation_rows,
                "test": 0,
                "omitted": 0,
                "training_rows_used": train_rows,
            },
            "percentages": {
                "train": train_rows / max(total, 1) * 100.0,
                "validation": validation_rows / max(total, 1) * 100.0,
                "test": 0.0,
            },
            "stratification": {
                "requested": False,
                "applied": False,
                "fallback_reason": "split context was not provided to direct generated execution",
            },
            "class_distribution": {},
            "cross_validation": {
                "status": "not_executed",
                "reason": "The generated run used a single holdout split.",
            },
            "leakage_checks": {
                "status": "not_performed",
                "reason": "Partition overlap and group/temporal leakage were not audited by this generated run.",
            },
        }
    if not isinstance(split, dict) or not isinstance(split.get("counts"), dict):
        raise ValueError("out-of-core diagnostic split context is invalid")

    counts = split["counts"]
    actual = np.asarray(result.get("y_validation", []))
    predicted = np.asarray(result.get("predictions_validation", []))
    if actual.size != predicted.size:
        raise ValueError("out-of-core diagnostic validation arrays do not align")
    validation_rows = int(counts.get("validation", actual.size))
    validation_metrics = dict(result.get("metrics", {}))
    classification = (
        classification_diagnostics(actual, predicted, config.problem.classes)
        if config.problem.task != "regression" and actual.size
        else None
    )
    regression = (
        regression_diagnostics(actual, predicted, seed=config.seed)
        if config.problem.task == "regression" and actual.size
        else None
    )
    validation_exact = int(actual.size) == validation_rows
    if not validation_exact:
        mark_sampled_prediction_scope(
            classification,
            regression,
            source_partition_rows=validation_rows,
        )
    importance = compute_feature_importance(
        model, feature_names, str(config.model.name)
    )
    importance_path = output / "feature_importance.json"
    if importance["status"] == "available":
        importance_path.write_text(
            json.dumps(importance, ensure_ascii=False, indent=2, allow_nan=False)
            + "\n",
            encoding="utf-8",
        )
    learning = result.get("evaluation_history")
    if not isinstance(learning, dict):
        learning = extract_learning_history(model)
    training_metrics: dict[str, Any] | None = None
    report = {
        "schema_version": 1,
        "provenance": {
            "dataset_identity": str(config.dataset_hash),
            "schema_identity": str(config.schema_hash),
            "experiment_identity": experiment_id,
            "approved_plan_identity": plan_identity,
            "model_identity": str(config.model.name),
            "training_job_identity": training_job_id,
            "task": str(config.problem.task),
            "training_mode": "OUT_OF_CORE",
            "metric_definitions": {
                "primary_metric": str(config.primary_metric),
                "metric_direction": str(
                    "minimize"
                    if str(config.primary_metric).lower()
                    in {"mae", "mse", "rmse", "log_loss"}
                    else "maximize"
                ),
            },
        },
        "split": split,
        "partitions": {
            "train": {
                "status": "unavailable",
                "rows": int(counts.get("train", 0)),
                "metrics": training_metrics,
                "reason": (
                    "This out-of-core trainer did not execute a post-fit training "
                    "partition scoring pass. No training values are inferred."
                ),
                "classification": None,
                "regression": None,
            },
            "validation": {
                "status": "exact" if validation_exact else "sampled",
                "rows": int(actual.size),
                "source_partition_rows": validation_rows,
                "sampling": None
                if validation_exact
                else "existing bounded validation prediction sample",
                "metrics": validation_metrics,
                "classification": classification,
                "regression": regression,
            },
            "test": {
                "status": "pending_final_evaluation",
                "rows": int(counts.get("test", 0)),
                "metrics": None,
                "classification": None,
                "regression": None,
            },
        },
        "learning_curve": learning,
        "generalization": generalization_assessment(
            training_metrics,
            validation_metrics,
            primary_metric=str(config.primary_metric),
            metric_direction=str(
                "minimize"
                if str(config.primary_metric).lower()
                in {"mae", "mse", "rmse", "log_loss"}
                else "maximize"
            ),
            validation_rows=validation_rows,
        ),
        "feature_importance": {
            key: value for key, value in importance.items() if key != "entries"
        }
        | {"entries": importance.get("entries", [])[:100]},
        "warnings": [],
    }
    validate_diagnostics_report(report)
    (output / "diagnostics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def execute_training(
    payload: dict[str, Any],
    *,
    train_path: Path,
    validation_path: Path,
    output: Path,
    split_identity: str,
    partition_identity: str,
    expected_train_source_identity: str | None,
    expected_validation_source_identity: str | None,
    plan_identity: str | None,
    hash_verified_by_runner: bool,
    experiment_id: str | None = None,
    training_job_id: str | None = None,
    diagnostic_context: Path | None = None,
    training_run_id: str | None = None,
    generated_script_sha256: str | None = None,
    executed_script_sha256: str | None = None,
    canonical_ir_identity: str | None = None,
    event_callback: Callable[..., None] | None = None,
) -> dict[str, Any]:
    """Fit the generated estimator using only the approved shard partitions."""
    config = _runtime_config(payload)
    settings = (
        config.incremental_training
        or config.lightgbm_sequence
        or config.xgboost_external_memory
    )
    train = ParquetShardBatchSource(
        train_path,
        budget=config.budget,
        expected_dataset_fingerprint=config.dataset_hash,
        expected_split_identity=split_identity,
    )
    validation = ParquetShardBatchSource(
        validation_path,
        budget=config.budget,
        expected_dataset_fingerprint=config.dataset_hash,
        expected_split_identity=split_identity,
    )
    if train.manifest.partition_role != "train":
        raise ValueError("training BatchSource is not the approved train partition")
    if validation.manifest.partition_role != "validation":
        raise ValueError(
            "validation BatchSource is not the approved validation partition"
        )
    if (
        expected_train_source_identity is not None
        and train.partition_identity != expected_train_source_identity
    ):
        raise ValueError(
            "training shard identity differs from the approved search plan"
        )
    if (
        expected_validation_source_identity is not None
        and validation.partition_identity != expected_validation_source_identity
    ):
        raise ValueError(
            "validation shard identity differs from the approved search plan"
        )
    if train.row_count != config.sample_rows:
        raise ValueError("training shard row count differs from the approved plan")
    if train.manifest.schema_fingerprint != config.schema_hash or (
        validation.manifest.schema_fingerprint != config.schema_hash
    ):
        raise ValueError("shard source schema differs from the approved dataset schema")
    if event_callback is not None:
        event_callback(
            "split_established",
            "verified_out_of_core_shards/1",
            output_partition="train,validation",
            rows=train.row_count + validation.row_count,
        )
    started = time.perf_counter()
    if config.lightgbm_sequence is not None:
        from glassbox.modeling.lightgbm_sequence import train_lightgbm_sequence

        result = train_lightgbm_sequence(
            train,
            validation,
            experiment=config,
            plan_identity=plan_identity,
            event_callback=event_callback,
        )
        output.mkdir(parents=True, exist_ok=True)
        (output / "model").mkdir(parents=True, exist_ok=True)
        joblib.dump(result["estimator"], output / "model" / "model.joblib")
        state = result["state"].model_dump(mode="json")
        (output / "incremental_preprocessing_state.json").write_text(
            json.dumps(
                state, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
            )
            + "\n",
            encoding="utf-8",
        )
        metrics = dict(result["metrics"])
        metrics["class_mapping"] = (
            {str(index): label for index, label in enumerate(config.problem.classes)}
            if config.problem.task != "regression"
            else None
        )
        (output / "metrics.json").write_text(
            json.dumps(
                {"validation": metrics}, ensure_ascii=False, indent=2, allow_nan=False
            )
            + "\n",
            encoding="utf-8",
        )
        (output / "features.json").write_text(
            json.dumps(
                {
                    "input": list(config.preprocessing.included_columns),
                    "output": result["feature_names"],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        y = np.asarray(result["y_validation"])
        prediction = np.asarray(result["predictions_validation"])
        if config.problem.task != "regression":
            y = np.asarray(config.problem.classes, dtype=object)[y]
            prediction = np.asarray(config.problem.classes, dtype=object)[prediction]
        sample = {"actual": y[:1000], "predicted": prediction[:1000]}
        complete_predictions = {"actual": y, "predicted": prediction}
        if result["scores_validation"] is not None:
            sample["score"] = np.asarray(result["scores_validation"])[:1000]
            complete_predictions["score"] = np.asarray(result["scores_validation"])
        pq.write_table(
            pa.Table.from_pydict(complete_predictions),
            output / "predictions_validation.parquet",
        )
        pq.write_table(
            pa.Table.from_pydict(sample),
            output / "predictions_validation_sample.parquet",
        )
        run_info = {
            "seconds": {
                "fit_preprocessor": result["timings"]["fit_preprocessing"],
                "sequence_initialization": result["timings"]["sequence_initialization"],
                "dataset_construction": result["timings"]["dataset_construction"],
                "fit_model": result["timings"]["fit_model"],
                "predict_validation": result["timings"]["validation"],
                "total": time.perf_counter() - started,
            },
            "peak_rss_bytes": None,
            "python": __import__("platform").python_version(),
            "libraries": {
                "numpy": __import__("importlib.metadata", fromlist=["version"]).version(
                    "numpy"
                ),
                "pyarrow": __import__(
                    "importlib.metadata", fromlist=["version"]
                ).version("pyarrow"),
                "lightgbm": result["lightgbm_version"],
            },
            "threads": config.budget.threads,
            "rows_used": train.row_count,
            "model_input_features": len(result["feature_names"]),
            "training_mode": "OUT_OF_CORE",
            "partition_identity": partition_identity,
            "train_source_partition_identity": train.partition_identity,
            "validation_source_partition_identity": validation.partition_identity,
            "partition_rows": {
                "train": train.row_count,
                "validation": validation.row_count,
            },
            "lightgbm_sequence": {
                "fitted_state_identity": state["state_identity"],
                "plan_identity": plan_identity,
                "preprocessing_identity": result["preprocessing_identity"],
                "feature_names": result["feature_names"],
                "model_params": result["model_params"],
                "num_boost_round": result["num_boost_round"],
                "resource_estimate_components": result["resource_estimate_components"],
                "resource_estimate_bytes": result["resource_estimate_bytes"],
                "sequence_cache_peak_bytes": result["sequence_cache_peak_bytes"],
            },
            "hash_verified_by_runner": hash_verified_by_runner,
        }
        (output / "run_info.json").write_text(
            json.dumps(
                run_info, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
            )
            + "\n",
            encoding="utf-8",
        )
        _write_diagnostics(
            output,
            config,
            result,
            context_path=diagnostic_context,
            partition_identity=partition_identity,
            plan_identity=plan_identity,
            experiment_id=experiment_id,
            training_job_id=training_job_id,
            model=result["booster"],
            feature_names=list(result["feature_names"]),
        )
        return run_info
    if config.xgboost_external_memory is not None:
        from glassbox.modeling.xgboost_external_memory import (
            train_xgboost_external_memory,
        )

        result = train_xgboost_external_memory(
            train,
            validation,
            experiment=config,
            plan_identity=plan_identity,
            cache_parent=output.parent,
            event_callback=event_callback,
        )
        output.mkdir(parents=True, exist_ok=True)
        model_dir = output / "model"
        model_dir.mkdir(parents=True, exist_ok=True)
        result["booster"].save_model(model_dir / "model.ubj")
        state = result["state"].model_dump(mode="json")
        (output / "incremental_preprocessing_state.json").write_text(
            json.dumps(
                state, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
            )
            + "\n",
            encoding="utf-8",
        )
        metrics = dict(result["metrics"])
        metrics["class_mapping"] = (
            {str(index): label for index, label in enumerate(config.problem.classes)}
            if config.problem.task != "regression"
            else None
        )
        (output / "metrics.json").write_text(
            json.dumps(
                {"validation": metrics}, ensure_ascii=False, indent=2, allow_nan=False
            )
            + "\n",
            encoding="utf-8",
        )
        (output / "features.json").write_text(
            json.dumps(
                {
                    "input": list(config.preprocessing.included_columns),
                    "output": result["feature_names"],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        y = np.asarray(result["y_validation"])
        prediction = np.asarray(result["predictions_validation"])
        if config.problem.task != "regression":
            y = np.asarray(config.problem.classes, dtype=object)[y.astype(int)]
            prediction = np.asarray(config.problem.classes, dtype=object)[
                prediction.astype(int)
            ]
        sample: dict[str, Any] = {"actual": y[:1000], "predicted": prediction[:1000]}
        complete_predictions: dict[str, Any] = {"actual": y, "predicted": prediction}
        if result["scores_validation"] is not None:
            sample["score"] = np.asarray(result["scores_validation"])[:1000]
            complete_predictions["score"] = np.asarray(result["scores_validation"])
        pq.write_table(
            pa.Table.from_pydict(complete_predictions),
            output / "predictions_validation.parquet",
        )
        pq.write_table(
            pa.Table.from_pydict(sample),
            output / "predictions_validation_sample.parquet",
        )
        run_info = {
            "seconds": {
                "fit_preprocessor": result["timings"]["fit_preprocessing"],
                "dataset_construction": result["timings"]["dataset_construction"],
                "fit_model": result["timings"]["fit_model"],
                "predict_validation": result["timings"]["validation"],
                "total": time.perf_counter() - started,
            },
            "peak_rss_bytes": None,
            "python": __import__("platform").python_version(),
            "libraries": {
                "xgboost": result["xgboost_version"],
                "numpy": __import__("importlib.metadata", fromlist=["version"]).version(
                    "numpy"
                ),
                "pyarrow": __import__(
                    "importlib.metadata", fromlist=["version"]
                ).version("pyarrow"),
            },
            "threads": config.budget.threads,
            "rows_used": train.row_count,
            "model_input_features": len(result["feature_names"]),
            "training_mode": "OUT_OF_CORE",
            "partition_identity": partition_identity,
            "train_source_partition_identity": train.partition_identity,
            "validation_source_partition_identity": validation.partition_identity,
            "partition_rows": {
                "train": train.row_count,
                "validation": validation.row_count,
            },
            "xgboost_external_memory": {
                "fitted_state_identity": state["state_identity"],
                "plan_identity": plan_identity,
                "preprocessing_identity": result["preprocessing_identity"],
                "feature_names": result["feature_names"],
                "model_params": result["model_params"],
                "num_boost_round": result["num_boost_round"],
                "resource_estimate_components": result["resource_estimate_components"],
                "resource_estimate_bytes": result["resource_estimate_bytes"],
                "cache_bytes_estimated": result["cache_bytes_estimated"],
                "cache_bytes_actual": result["cache_bytes_actual"],
                "cache_cleanup": result["cache_cleanup"],
                "scratch_location": str(output.parent),
                "model_format": "UBJ",
                "model_bytes": result["model_bytes"],
            },
            "hash_verified_by_runner": hash_verified_by_runner,
        }
        (output / "run_info.json").write_text(
            json.dumps(
                run_info, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
            )
            + "\n",
            encoding="utf-8",
        )
        _write_diagnostics(
            output,
            config,
            result,
            context_path=diagnostic_context,
            partition_identity=partition_identity,
            plan_identity=plan_identity,
            experiment_id=experiment_id,
            training_job_id=training_job_id,
            model=result["booster"],
            feature_names=list(result["feature_names"]),
        )
        return run_info
    settings = config.incremental_training
    result = train_incremental(
        train,
        validation,
        experiment=config,
        plan_identity=plan_identity,
        event_callback=event_callback,
    )
    output.mkdir(parents=True, exist_ok=True)
    (output / "model").mkdir(parents=True, exist_ok=True)
    joblib.dump(result["estimator"], output / "model" / "model.joblib")
    state = result["state"].model_dump(mode="json")
    (output / "incremental_preprocessing_state.json").write_text(
        json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        + "\n",
        encoding="utf-8",
    )
    metrics = result["metrics"]
    bootstrap_repetitions = int(
        payload.get("search", {}).get("bootstrap_repetitions", 0)
    )
    if bootstrap_repetitions:
        metrics["bootstrap_ci"] = compute_bootstrap_intervals(
            config.problem.task,
            result["y_validation"],
            result["predictions_validation"],
            result["scores_validation"],
            positive_class=(
                config.problem.classes.index(
                    config.problem.positive_class or config.problem.classes[-1]
                )
                if config.problem.task == "binary_classification"
                else None
            ),
            repetitions=bootstrap_repetitions,
            confidence_level=float(payload["search"]["confidence_level"]),
            seed=int(payload["search"]["seed"]),
        )
    if config.problem.task != "regression":
        metrics["class_mapping"] = {
            str(index): label for index, label in enumerate(config.problem.classes)
        }
    (output / "metrics.json").write_text(
        json.dumps(
            {"validation": metrics}, ensure_ascii=False, indent=2, allow_nan=False
        )
        + "\n",
        encoding="utf-8",
    )
    feature_names = result["preprocessor"].feature_names
    (output / "features.json").write_text(
        json.dumps(
            {
                "input": list(config.preprocessing.included_columns),
                "output": feature_names,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    y = np.asarray(result["y_validation"])
    prediction = np.asarray(result["predictions_validation"])
    if config.problem.task != "regression":
        y = np.asarray(config.problem.classes, dtype=object)[y]
        prediction = np.asarray(config.problem.classes, dtype=object)[prediction]
    sample: dict[str, Any] = {"actual": y[:1000], "predicted": prediction[:1000]}
    if result["scores_validation"] is not None:
        sample["score"] = np.asarray(result["scores_validation"])[:1000]
    pq.write_table(
        pa.Table.from_pydict(sample), output / "predictions_validation_sample.parquet"
    )
    seconds = result["timings"]
    training_subset_identity = train.partition_identity
    run_info = {
        "seconds": {
            "fit_preprocessor": seconds["fit_preprocessing"],
            "fit_model": seconds["fit_model"],
            "predict_validation": seconds["validation"],
            "total": time.perf_counter() - started,
        },
        "stage_seconds": seconds,
        "peak_rss_bytes": None,
        "python": __import__("platform").python_version(),
        "libraries": {
            "numpy": __import__("importlib.metadata", fromlist=["version"]).version(
                "numpy"
            ),
            "pandas": __import__("importlib.metadata", fromlist=["version"]).version(
                "pandas"
            ),
            "pyarrow": __import__("importlib.metadata", fromlist=["version"]).version(
                "pyarrow"
            ),
            "scikit_learn": __import__(
                "importlib.metadata", fromlist=["version"]
            ).version("scikit-learn"),
        },
        "threads": config.budget.threads,
        "rows_used": train.row_count,
        "model_input_features": len(feature_names),
        "training_mode": "OUT_OF_CORE",
        "partition_identity": partition_identity,
        "training_subset_identity": training_subset_identity,
        "train_source_partition_identity": train.partition_identity,
        "validation_source_partition_identity": validation.partition_identity,
        "partition_rows": {
            "train": train.row_count,
            "validation": validation.row_count,
        },
        "incremental_training": {
            "epochs": result["epochs"],
            "batch_rows": settings.batch_rows,
            "updates": result["updates"],
            "rows_per_epoch": result["rows_per_epoch"],
            "fitted_state_identity": state["state_identity"],
            "preprocessing_identity": state["preprocessing_identity"],
            "resource_estimate_bytes": result["resource_estimate_bytes"],
            "feature_names": feature_names,
            "plan_identity": plan_identity,
        },
        "hash_verified_by_runner": hash_verified_by_runner,
    }
    (output / "run_info.json").write_text(
        json.dumps(
            run_info, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n",
        encoding="utf-8",
    )
    _write_diagnostics(
        output,
        config,
        result,
        context_path=diagnostic_context,
        partition_identity=partition_identity,
        plan_identity=plan_identity,
        experiment_id=experiment_id,
        training_job_id=training_job_id,
        model=result["estimator"],
        feature_names=list(result["preprocessor"].feature_names),
    )
    return run_info


def evaluate_test_batches(
    payload: dict[str, Any],
    *,
    model_dir: Path,
    test_path: Path,
    split_identity: str,
    plan_identity: str | None,
) -> dict[str, Any]:
    """Evaluate the lockbox in bounded source batches with frozen training state."""
    config = _runtime_config(payload)
    source = ParquetShardBatchSource(
        test_path,
        budget=config.budget,
        expected_dataset_fingerprint=config.dataset_hash,
        expected_split_identity=split_identity,
    )
    if source.manifest.partition_role != "test":
        raise ValueError("test BatchSource is not the test lockbox partition")
    state_payload = json.loads(
        (model_dir.parent / "incremental_preprocessing_state.json").read_text(
            encoding="utf-8"
        )
    )
    preprocessor = IncrementalPreprocessor.from_state_document(
        config.preprocessing, state_payload
    )
    if preprocessor.state is None or preprocessor.state.plan_identity != plan_identity:
        raise ValueError("test evaluation plan identity differs from fitted state")
    if config.xgboost_external_memory is not None:
        import xgboost as xgb

        estimator = xgb.Booster()
        estimator.load_model(model_dir / "model.ubj")
    else:
        estimator = joblib.load(model_dir / "model.joblib")
    columns = [*config.preprocessing.included_columns, config.problem.target]
    source_row_bytes = sum(
        max(8, field.type.bit_width // 8)
        if pa.types.is_integer(field.type)
        or pa.types.is_floating(field.type)
        or pa.types.is_boolean(field.type)
        else 1024
        for field in source.schema
        if field.name in set(columns)
    )
    batch_rows = (
        config.incremental_training.batch_rows
        if config.incremental_training is not None
        else config.lightgbm_sequence.batch_rows
        if config.lightgbm_sequence is not None
        else config.xgboost_external_memory.batch_rows
    )
    if config.incremental_training is not None:
        incremental_memory_estimate(
            config.preprocessing,
            batch_rows=batch_rows,
            source_row_bytes=source_row_bytes,
            budget=config.budget,
            validation_rows=source.row_count,
            feature_count=len(preprocessor.feature_names),
            classification=config.problem.task == "binary_classification",
            score_fraction=config.incremental_training.validation_score_memory_fraction,
        )
    y_parts: list[np.ndarray[Any, Any]] = []
    prediction_parts: list[np.ndarray[Any, Any]] = []
    score_parts: list[np.ndarray[Any, Any]] = []
    if (
        config.xgboost_external_memory is not None
        and config.problem.task == "binary_classification"
    ):
        exact_metric_bytes = source.row_count * 96
        allowed_metric_bytes = int(
            config.budget.memory_gb
            * 2**30
            * config.xgboost_external_memory.validation_score_memory_fraction
        )
        if exact_metric_bytes > allowed_metric_bytes:
            raise MemoryError(
                "exact XGBoost lockbox metric buffers exceed the approved "
                f"fraction ({exact_metric_bytes:,} > {allowed_metric_bytes:,} bytes)"
            )
    for batch in source.iter_batches(batch_rows, columns=columns):
        frame = batch.to_pandas()
        y = _target_values(
            batch, config.problem.target, config.problem.classes, config.problem.task
        )
        X = preprocessor.transform(frame)
        if config.xgboost_external_memory is not None:
            import xgboost as xgb

            prediction = estimator.predict(
                xgb.DMatrix(X, nthread=config.budget.threads)
            )
            if config.problem.task == "binary_classification":
                class_one_scores = np.asarray(prediction, dtype=np.float64)
                prediction = (class_one_scores >= 0.5).astype(np.int64)
        else:
            prediction = estimator.predict(X)
        if not np.all(np.isfinite(np.asarray(prediction, dtype=float))):
            raise ValueError("model generated non-finite test predictions")
        y_parts.append(y)
        prediction_parts.append(np.asarray(prediction))
        if config.problem.task == "binary_classification":
            positive_index = config.problem.classes.index(
                config.problem.positive_class or config.problem.classes[-1]
            )
            if config.xgboost_external_memory is None:
                scores = estimator.predict_proba(X)[:, positive_index]
            else:
                scores = (
                    class_one_scores if positive_index == 1 else 1.0 - class_one_scores
                )
            if not np.all(np.isfinite(scores)):
                raise ValueError("model generated non-finite test scores")
            score_parts.append(scores)
    if not y_parts:
        raise ValueError("test lockbox partition is empty")
    y_test = np.concatenate(y_parts)
    predictions = np.concatenate(prediction_parts)
    scores = np.concatenate(score_parts) if score_parts else None
    threshold = json.loads(
        (model_dir.parent / "metrics.json").read_text(encoding="utf-8")
    )["validation"].get("threshold")
    if config.problem.task == "binary_classification":
        if threshold is not None:
            positive_index = config.problem.classes.index(
                config.problem.positive_class or config.problem.classes[-1]
            )
            predictions = np.where(
                scores >= float(threshold), positive_index, 1 - positive_index
            )
    metrics = compute_metrics(
        config.problem.task,
        y_test,
        predictions,
        (
            np.column_stack((1.0 - scores, scores))
            if config.problem.classes.index(
                config.problem.positive_class or config.problem.classes[-1]
            )
            == 1
            else np.column_stack((scores, 1.0 - scores))
        )
        if scores is not None
        else None,
        positive_class=(
            config.problem.classes.index(
                config.problem.positive_class or config.problem.classes[-1]
            )
            if config.problem.task == "binary_classification"
            else None
        ),
        threshold=threshold,
    )
    bootstrap_repetitions = int(
        payload.get("search", {}).get("bootstrap_repetitions", 0)
    )
    if bootstrap_repetitions:
        metrics["bootstrap_ci"] = compute_bootstrap_intervals(
            config.problem.task,
            y_test,
            predictions,
            scores,
            positive_class=(
                config.problem.classes.index(
                    config.problem.positive_class or config.problem.classes[-1]
                )
                if config.problem.task == "binary_classification"
                else None
            ),
            repetitions=bootstrap_repetitions,
            confidence_level=float(payload["search"]["confidence_level"]),
            seed=int(payload["search"]["seed"]),
        )
    if config.problem.task != "regression":
        metrics["class_mapping"] = {
            str(index): label for index, label in enumerate(config.problem.classes)
        }
    metrics["rows"] = len(y_test)
    diagnostics_path = model_dir.parent / "diagnostics.json"
    if diagnostics_path.is_file():
        report = json.loads(diagnostics_path.read_text(encoding="utf-8"))
        append_test_partition(
            report,
            y_test,
            predictions,
            metrics,
            task=config.problem.task,
            class_labels=config.problem.classes,
            seed=config.seed,
            primary_metric=str(config.primary_metric),
            metric_direction=(
                "minimize"
                if str(config.primary_metric).lower()
                in {"mae", "mse", "rmse", "log_loss"}
                else "maximize"
            ),
        )
        diagnostics_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    return metrics

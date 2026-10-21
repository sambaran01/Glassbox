"""Generated experiment entrypoint. This file is the executed training run."""

# Generator: plan-aware-v2
# Approved training IR SHA-256:
# f211a14fbc7c17a6a5cd5f97826a3cfb3dbcf8a79c2741ec3aa6ad657106b8a0
# Sections: identity; dataset verification; approved features; split;
# preprocessing; model construction; training; evaluation; artifacts.

from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import sys
import time
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sklearn.dummy import DummyClassifier


from evaluation import (
    compute_bootstrap_intervals,
    compute_metrics,
    predict_in_batches,
    tune_threshold,
)
from diagnostics import (
    classification_diagnostics,
    compute_feature_importance,
    deterministic_sample_indices,
    extract_learning_history,
    generalization_assessment,
    validate_diagnostics_report,
)
from provenance_runtime import (
    ExecutionEventWriter,
    assignment_codes,
    compute_partition_identity,
    evaluation_row_identity,
    filtering_identity,
    sha256_file,
    write_parquet_atomic,
    write_runtime_manifest,
    write_split_assignments,
)
from preprocessing import (
    decode_class_labels,
    encode_class_labels,
    nested_training_sample,
    positive_class_code,
    split_indices,
)


"""Logical Parquet and schema fingerprints shared by engine and ingestion."""


import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq

LOGICAL_BATCH_ROWS = 65_536


def parquet_schema(path: Path) -> list[dict[str, object]]:
    """Return ordered names, Arrow logical types, and nullability."""
    schema = pq.read_schema(path)
    return [
        {
            "name": field.name,
            "logical_type": str(field.type),
            "nullable": field.nullable,
        }
        for field in schema
    ]


def schema_hash(schema: list[dict[str, object]]) -> str:
    """Hash the ordered list of column names, logical types, and nullability."""
    canonical = [
        (str(column["name"]), str(column["logical_type"]), bool(column["nullable"]))
        for column in schema
    ]
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _array_bytes(name: str, array: pa.Array) -> bytes:
    if pa.types.is_dictionary(array.type):
        array = array.cast(array.type.value_type)
    field = pa.field(name, array.type, nullable=True)
    batch = pa.RecordBatch.from_arrays([array], schema=pa.schema([field]))
    sink = pa.BufferOutputStream()
    with ipc.new_stream(sink, batch.schema) as writer:
        writer.write_batch(batch)
    return cast(bytes, sink.getvalue().to_pybytes())


def _logical_batches(
    path: Path, batch_rows: int, reader_batch_rows: int | None = None
) -> Iterator[list[pa.Array]]:
    """Yield canonical logical row chunks independent of Parquet row groups."""
    parquet = pq.ParquetFile(path, pre_buffer=False)
    columns = len(parquet.schema_arrow)
    pending: list[list[pa.Array]] = [[] for _ in range(columns)]
    buffered = 0
    for record in parquet.iter_batches(
        batch_size=reader_batch_rows or batch_rows, use_threads=False
    ):
        offset = 0
        while offset < record.num_rows:
            take = min(batch_rows - buffered, record.num_rows - offset)
            for index in range(columns):
                pending[index].append(record.column(index).slice(offset, take))
            buffered += take
            offset += take
            if buffered == batch_rows:
                yield [pa.concat_arrays(items) for items in pending]
                pending = [[] for _ in range(columns)]
                buffered = 0
    if buffered:
        yield [pa.concat_arrays(items) for items in pending]


def dataset_hash(path: Path, *, batch_rows: int = LOGICAL_BATCH_ROWS) -> str:
    """Hash logical Parquet contents independent of row-group boundaries."""
    if batch_rows < 1:
        raise ValueError("batch_rows must be positive")
    schema = parquet_schema(path)
    digest = hashlib.sha256()
    digest.update(bytes.fromhex(schema_hash(schema)))
    names = [str(column["name"]) for column in schema]
    for arrays in _logical_batches(path, LOGICAL_BATCH_ROWS, batch_rows):
        digest.update(len(arrays[0]).to_bytes(8, "big"))
        for name, array in zip(names, arrays, strict=True):
            encoded = _array_bytes(name, array)
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
    return digest.hexdigest()


MODEL_CLASS = DummyClassifier
PLUGIN_ENABLED = False


def _progress(stage: str, **details: object) -> None:
    print(json.dumps({"stage": stage, **details}, ensure_ascii=True), flush=True)


def _peak_rss_bytes() -> int | None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(Counters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        handle = kernel32.GetCurrentProcess()
        try:
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return int(counters.PeakWorkingSetSize)
        except OSError:
            return None
        return None
    import resource

    value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return value if sys.platform == "darwin" else value * 1024


GENERATOR_VERSION = "plan-aware-v2"
TRAINING_IR_IDENTITY = (
    "f211a14fbc7c17a6a5cd5f97826a3cfb3dbcf8a79c2741ec3aa6ad657106b8a0"
)
APPROVED_CONFIG_SHA256 = (
    "89ad8f9516510ca94264ff6cb0f7d636d5a0ff7f57f749595aa2cf88f83f58e5"
)
APPROVED_PLAN_IDENTITY = (
    "d84fb3166c5d3d02a8e2cf81dbcffb7c6a74c348150c92e3983ec47594ab2bee"
)
APPROVAL_IDENTITY = "8a03eeaa1d8359dacf2734c245713678b6672754b1734c72a2992d6020662159"
DATASET_IDENTITY = "28caf23a0c4f2ec0f54770f0e733838a69b8914fe88b6e16cb72ec8185ac9073"
DATASET_SCHEMA_IDENTITY = (
    "ee9dd156a4a5d777175a2ccf409883dd7f766c8f37de7b9954724ab529cce7b6"
)
TARGET = "target"
TASK = "binary_classification"
CLASS_LABELS = ["negative", "positive"]
PRIMARY_METRIC = "roc_auc"
METRIC_DIRECTION = "maximize"
MODEL_NAME = "dummy"
MODEL_PARAMS = {
    "dataset_rows": 1200000,
    "input_features": 0,
    "strategy": "prior",
    "task": "binary_classification",
}
MODEL_SEED = 99217
MODEL_THREADS = 1
EARLY_STOPPING = {"enabled": False, "patience": 50}
TRAINING_MODE = "IN_MEMORY"
SPLIT_CONFIGURATION = {
    "group_column": None,
    "min_stratum_size": 10,
    "seed": 99217,
    "strategy": "stratified",
    "temporal_gap_seconds": 0.0,
    "test_fraction": 0.2,
    "timestamp_column": None,
    "train_fraction": 0.6,
    "valid_fraction": 0.2,
}
PREPROCESSING_CONFIGURATION = {
    "boolean_columns": [],
    "categorical_high_columns": [],
    "categorical_low_columns": [],
    "datetime_columns": [],
    "datetime_formats": {},
    "excluded_columns": [
        {
            "name": "target",
            "reason": "Target is kept separate from predictor features",
        },
        {"name": "first", "reason": "Dummy baseline ignores predictor features"},
        {
            "name": "second",
            "reason": "Dummy baseline ignores predictor features",
        },
    ],
    "feature_use_reason": "Dummy estimator ignores predictor feature values",
    "frequency_smoothing": 1.0,
    "gbdt_categorical_columns": [],
    "gbdt_category_max_levels": 5000,
    "included_columns": [],
    "log_transform_numeric": False,
    "low_cardinality_max": 30,
    "min_frequency": 10,
    "missing_indicator_columns": [],
    "model_family": "linear",
    "nan_policy": "impute_and_indicate",
    "numeric_columns": [],
    "numeric_impute_strategy": "median",
    "numeric_quantile_columns": [],
    "numeric_standard_columns": ["first", "second"],
    "quantile_abs_skew_threshold": 2.0,
    "quantile_fit_rows": 100000,
    "quantile_kurtosis_threshold": 10.0,
    "quantile_n_quantiles": 1000,
    "scale_numeric": True,
    "seed": 42,
    "sparse_one_hot": False,
    "sparse_onehot_min_features": 1000,
    "target": "target",
    "training_mode": "IN_MEMORY",
    "transform_batch_rows": 100000,
}
APPROVED_EXCLUSIONS = [
    {"name": "target", "reason": "Target is kept separate from predictor features"},
    {"name": "first", "reason": "Dummy baseline ignores predictor features"},
    {"name": "second", "reason": "Dummy baseline ignores predictor features"},
]
FEATURE_OPERATIONS = None
CLEANING_CONFIGURATION = None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--threads", type=int)
    parser.add_argument("--skip-hash-check", action="store_true")
    parser.add_argument("--runner-hash-verified", action="store_true")
    parser.add_argument("--train-shards", type=Path)
    parser.add_argument("--validation-shards", type=Path)
    parser.add_argument("--split-identity")
    parser.add_argument("--partition-identity")
    parser.add_argument("--expected-train-source-identity")
    parser.add_argument("--expected-validation-source-identity")
    parser.add_argument("--plan-identity")
    parser.add_argument("--experiment-id")
    parser.add_argument("--training-job-id")
    parser.add_argument("--training-run-id")
    parser.add_argument("--expected-script-sha256")
    parser.add_argument("--canonical-ir-identity")
    parser.add_argument("--diagnostic-context", type=Path)
    args = parser.parse_args()
    started = time.perf_counter()
    source_dir = Path(__file__).resolve().parent
    config_path = source_dir / "config.json"
    if not config_path.is_file():
        config_path = source_dir.parent / "config" / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config.pop("validation_threshold", None)
    config_identity = hashlib.sha256(
        json.dumps(
            config,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    if config_identity != APPROVED_CONFIG_SHA256:
        print(
            "Approved config does not match source",
            file=sys.stderr,
        )
        return 3
    hash_started = time.perf_counter()
    if not args.skip_hash_check:
        actual_schema = schema_hash(parquet_schema(args.data))
        actual_dataset = dataset_hash(args.data)
        if (
            actual_schema != config["schema_hash"]
            or actual_dataset != config["dataset_hash"]
        ):
            print(
                "Dataset hash or schema hash does not match experiment config",
                file=sys.stderr,
            )
            return 3
    hash_seconds = time.perf_counter() - hash_started
    hash_check = "skipped_by_runner" if args.skip_hash_check else "verified"
    _progress("hash_verification", status=hash_check, seconds=hash_seconds)
    executed_script_sha256 = sha256_file(Path(__file__).resolve())
    if (
        args.expected_script_sha256 is not None
        and executed_script_sha256 != args.expected_script_sha256
    ):
        raise ValueError("generated training script hash differs from runner binding")
    training_run_id = (
        args.training_run_id
        or args.training_job_id
        or args.experiment_id
        or "standalone-generated-run"
    )
    event_writer = ExecutionEventWriter(
        args.out.resolve() / "pipeline-events.jsonl",
        training_run_id=training_run_id,
        training_job_id=args.training_job_id,
        dataset_fingerprint=str(config["dataset_hash"]),
        plan_identity=args.plan_identity,
        canonical_ir_identity=args.canonical_ir_identity,
        generated_script_sha256=args.expected_script_sha256 or executed_script_sha256,
        executed_script_sha256=executed_script_sha256,
    )

    problem = config["problem"]
    preprocessing = config["preprocessing"]
    target_name = TARGET
    split_started = time.perf_counter()
    split_columns = [TARGET]
    split_frame = pq.read_table(
        args.data, columns=list(dict.fromkeys(split_columns))
    ).to_pandas()
    all_labels = split_frame[TARGET]
    label_mask = all_labels.notna()
    if TASK != "regression" and (
        pd.api.types.is_string_dtype(all_labels.dtype) or all_labels.dtype == object
    ):
        label_mask &= all_labels.astype("string").str.strip().ne("")
    non_null_rows = np.flatnonzero(label_mask.to_numpy()).astype(np.int64)
    labels = all_labels.loc[label_mask].to_numpy()
    labels = encode_class_labels(labels, list(CLASS_LABELS))
    timestamps = None
    groups = None
    train_indices, valid_indices, test_indices, fallback = split_indices(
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
    partition_identity = compute_partition_identity(
        str(config["dataset_hash"]),
        config["split"],
        train_indices,
        valid_indices,
        test_indices,
    )
    event_writer.record(
        "split_established",
        "glassbox.split_indices/1",
        output_partition="train,validation,test",
        rows=len(all_labels),
    )
    feature_config = None
    feature_config_identity = None
    cleaning_pipeline = None
    cleaning_config = None
    sample_rows = config.get("sample_rows") or len(train_indices)
    train_selection = nested_training_sample(
        train_indices,
        labels,
        int(sample_rows),
        int(config.get("sample_seed") or config["seed"]),
        stratified=TASK != "regression" and config["split"]["strategy"] == "stratified",
    )
    training_subset_digest = hashlib.sha256()
    training_subset_digest.update(partition_identity.encode("ascii"))
    training_subset_digest.update(np.asarray(train_selection, dtype=np.int64).tobytes())
    training_subset_identity = training_subset_digest.hexdigest()
    train_rows = non_null_rows[train_selection]
    validation_selection = np.sort(valid_indices)
    valid_rows = non_null_rows[validation_selection]
    split_seconds = time.perf_counter() - split_started
    _progress(
        "split_sample",
        seconds=split_seconds,
        rows=len(train_selection),
        partition_identity=partition_identity,
        rows_omitted=len(labels)
        - len(train_indices)
        - len(valid_indices)
        - len(test_indices),
    )
    out_dir = args.out.resolve()
    (out_dir / "model").mkdir(parents=True, exist_ok=True)
    original_rows = int(pq.ParquetFile(args.data, pre_buffer=False).metadata.num_rows)
    assignment_codes_array = assignment_codes(
        original_rows,
        non_null_rows,
        train_indices,
        valid_indices,
        test_indices,
        train_selection,
    )
    partition_counts = write_split_assignments(
        out_dir / "split-assignments.bin", memoryview(assignment_codes_array)
    )
    split_reference = {
        "schema_version": 1,
        "format": "glassbox-row-partitions-v1",
        "path": "metadata/split-assignments.bin",
        "sha256": sha256_file(out_dir / "split-assignments.bin"),
        "size_bytes": (out_dir / "split-assignments.bin").stat().st_size,
        "dataset_fingerprint": str(config["dataset_hash"]),
        "schema_fingerprint": str(config["schema_hash"]),
        "training_run_id": args.training_run_id
        or args.training_job_id
        or args.experiment_id
        or "standalone-generated-run",
        "training_job_id": args.training_job_id,
        "plan_identity": args.plan_identity,
        "canonical_ir_identity": args.canonical_ir_identity,
        "split_identity": partition_identity,
        "split_strategy": str(config["split"]["strategy"]),
        "split_implementation": "glassbox.split_indices/1",
        "filtering_identity": filtering_identity(
            str(config["dataset_hash"]), TARGET, non_null_rows
        ),
        "row_identity": "registered_parquet_physical_ordinal",
        "row_count": original_rows,
        "partition_counts": partition_counts,
        "fit_row_count": len(train_rows),
    }
    write_runtime_manifest(out_dir / "split-provenance.json", split_reference)
    timer = time.perf_counter()
    is_dummy = MODEL_NAME == "dummy"
    y_train = pd.Series(labels[train_selection]).reset_index(drop=True)
    y_valid = pd.Series(labels[validation_selection]).reset_index(drop=True)
    # Dummy estimators require one feature for sklearn's validation, but do
    # not inspect its values. The same one-column input is used at predict.
    X_train = np.zeros((len(y_train), 1), dtype=np.float32)
    X_valid = np.zeros((len(y_valid), 1), dtype=np.float32)
    date_parse_failures = {
        name: dict(values)
        for name, values in getattr(X_train, "attrs", {})
        .get("date_parse_failures", {})
        .items()
    }
    load_seconds = time.perf_counter() - timer
    _progress("load_features", rows=len(X_train), seconds=load_seconds)
    timer = time.perf_counter()
    feature_adapter = None
    feature_pipeline = None
    cleaning_fit_seconds = 0.0
    cleaning_prepare_seconds = 0.0
    transformer = None
    fit_preprocessor_seconds = time.perf_counter() - timer
    _progress("fit_preprocessor", seconds=fit_preprocessor_seconds)
    timer = time.perf_counter()
    group_stats: dict[str, object] = {}
    object_sizes: dict[str, int] = {}
    train_matrix = X_train
    valid_matrix = X_valid
    model_input_features = int(train_matrix.shape[1])
    transform_seconds = time.perf_counter() - timer
    _progress("transform", seconds=transform_seconds)
    model_spec = config["model"]
    params = dict(MODEL_PARAMS)
    params.pop("task", None)
    params.pop("threads", None)
    params.pop("input_features", None)
    params.pop("dataset_rows", None)
    estimator = DummyClassifier(
        random_state=MODEL_SEED,
        **{k: v for k, v in params.items() if k in {"strategy", "constant"}},
    )
    warning_messages: list[str] = []
    timer = time.perf_counter()
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        early = model_spec.get("early_stopping", {})
        event_writer.record(
            "model_fit_started",
            f"model:{MODEL_NAME}",
            input_partition="train",
            fit_partition="train",
            rows=len(y_train),
        )
        estimator.fit(train_matrix, y_train)
        warning_messages = [str(item.message) for item in captured]
    event_writer.record(
        "model_fit_completed",
        f"model:{MODEL_NAME}",
        input_partition="train",
        fit_partition="train",
        rows=len(y_train),
    )
    fit_model_seconds = time.perf_counter() - timer
    _progress("fit_model", seconds=fit_model_seconds, warnings=warning_messages)
    n_iter_value = getattr(estimator, "n_iter_", None)
    n_iter = int(np.max(n_iter_value)) if n_iter_value is not None else None
    max_iter = getattr(estimator, "max_iter", None)
    converged = not (
        max_iter is not None and n_iter is not None and n_iter >= int(max_iter)
    )
    pipeline = estimator
    timer = time.perf_counter()
    y_pred = predict_in_batches(pipeline, valid_matrix, 50_000)
    y_score = None
    y_probabilities = None
    probability_class_labels = []
    threshold = None
    if TASK == "binary_classification" and hasattr(pipeline, "predict_proba"):
        probabilities = predict_in_batches(
            pipeline,
            valid_matrix,
            50_000,
            method="predict_proba",
        )
        y_probabilities = probabilities
        classes = np.asarray(pipeline.classes_)
        probability_class_labels = [CLASS_LABELS[int(value)] for value in classes]
        pos = positive_class_code(problem)
        pos_idx = int(np.flatnonzero(classes == pos)[0])
        positive_label = classes[pos_idx]
        y_score = probabilities[:, pos_idx]
        threshold = tune_threshold(y_valid, y_score)
        negative = next(value for value in classes if value != pos)
        y_pred = np.where(y_score >= threshold, positive_label, negative)
    predict_seconds = time.perf_counter() - timer
    metrics = compute_metrics(
        TASK,
        y_valid,
        y_pred,
        y_score,
        positive_class_code(problem),
        threshold,
    )
    event_writer.record(
        "evaluation_completed",
        "validation_evaluation",
        input_partition="validation",
        output_partition="validation",
        rows=len(y_valid),
    )
    search_config = config.get("search", {})
    bootstrap_repetitions = int(search_config.get("bootstrap_repetitions", 0))
    if bootstrap_repetitions:
        metrics["bootstrap_ci"] = compute_bootstrap_intervals(
            TASK,
            y_valid,
            y_pred,
            y_score,
            positive_class_code(problem),
            repetitions=bootstrap_repetitions,
            confidence_level=float(search_config.get("confidence_level", 0.95)),
            seed=int(search_config.get("seed", config["seed"])),
        )
    metrics.update(
        {"n_iter": n_iter, "converged": converged, "warnings": warning_messages}
    )
    metrics["class_mapping"] = {
        str(index): str(label) for index, label in enumerate(CLASS_LABELS)
    }
    metrics["date_parse_failures"] = date_parse_failures
    if not converged:
        warning_messages.append(
            "Estimator reached max_iter; convergence is not confirmed"
        )
        metrics["warnings"] = warning_messages
    write_started = time.perf_counter()
    transient_timing_metadata = []
    try:
        joblib.dump(pipeline, out_dir / "model" / "model.joblib")
    finally:
        for attribute_name, value in transient_timing_metadata:
            setattr(transformer, attribute_name, value)
    (out_dir / "metrics.json").write_text(
        json.dumps({"validation": metrics}, allow_nan=False, indent=2), encoding="utf-8"
    )
    feature_names = []

    diagnostic_train_count = min(len(train_rows), 2_000)
    diagnostic_train_indices = deterministic_sample_indices(
        len(train_rows), maximum=diagnostic_train_count, seed=int(config["seed"])
    )
    diagnostic_train_rows = train_rows[diagnostic_train_indices]
    diagnostic_y_train = np.asarray(y_train)[diagnostic_train_indices]
    diagnostic_X_train = np.zeros((len(diagnostic_y_train), 1), dtype=np.float32)
    diagnostic_train_predicted = predict_in_batches(
        pipeline, diagnostic_X_train, 50_000
    )
    diagnostic_train_scores = None
    if TASK != "regression" and hasattr(pipeline, "predict_proba"):
        diagnostic_train_scores = predict_in_batches(
            pipeline, diagnostic_X_train, 50_000, method="predict_proba"
        )
        diagnostic_classes = np.asarray(pipeline.classes_)
        positive_code = positive_class_code(problem)
        positive_index = int(np.flatnonzero(diagnostic_classes == positive_code)[0])
        positive_score = diagnostic_train_scores[:, positive_index]
        negative_code = next(
            value for value in diagnostic_classes if value != positive_code
        )
        diagnostic_train_predicted = np.where(
            positive_score >= float(threshold), positive_code, negative_code
        )
    diagnostic_train_metrics = compute_metrics(
        TASK,
        diagnostic_y_train,
        diagnostic_train_predicted,
        diagnostic_train_scores,
        positive_class_code(problem),
        threshold,
    )
    diagnostic_baseline_metrics = None
    train_label_counts = np.bincount(
        np.asarray(y_train, dtype=np.int64), minlength=len(CLASS_LABELS)
    )
    baseline_code = int(np.argmax(train_label_counts))
    diagnostic_baseline_metrics = compute_metrics(
        TASK,
        y_valid,
        np.full(len(y_valid), baseline_code, dtype=np.int64),
        positive_class=positive_class_code(problem),
    )
    diagnostic_classification_train = classification_diagnostics(
        diagnostic_y_train,
        diagnostic_train_predicted,
        list(CLASS_LABELS),
    )
    diagnostic_classification_validation = classification_diagnostics(
        y_valid, y_pred, list(CLASS_LABELS)
    )
    diagnostic_regression_train = None
    diagnostic_regression_validation = None
    feature_importance = compute_feature_importance(
        estimator, feature_names, str(MODEL_NAME)
    )
    feature_importance_path = out_dir / "feature_importance.json"
    if feature_importance["status"] == "available":
        feature_importance_path.write_text(
            json.dumps(
                feature_importance, ensure_ascii=False, indent=2, allow_nan=False
            )
            + "\n",
            encoding="utf-8",
        )
    classes = list(CLASS_LABELS)
    class_distributions: dict[str, dict[str, int]] = {}
    for partition_name, partition_indices in (
        ("train", train_indices),
        ("validation", valid_indices),
    ):
        codes = np.asarray(labels[partition_indices], dtype=np.int64)
        counts = np.bincount(codes, minlength=len(classes))
        class_distributions[partition_name] = {
            str(label): int(counts[index]) for index, label in enumerate(classes)
        }
    original_rows = int(pq.ParquetFile(args.data).metadata.num_rows)
    diagnostic_counts = {
        "original": original_rows,
        "eligible": int(len(labels)),
        "excluded": int(original_rows - len(labels)),
        "train": int(len(train_indices)),
        "validation": int(len(valid_indices)),
        "test": int(len(test_indices)),
        "omitted": int(
            len(labels) - len(train_indices) - len(valid_indices) - len(test_indices)
        ),
        "training_rows_used": int(len(train_selection)),
    }
    diagnostic_context = {
        "split": {
            "strategy": str(config["split"]["strategy"]),
            "seed": int(config["split"]["seed"]),
            "identity": partition_identity,
            "counts": diagnostic_counts,
            "percentages": {
                name: round(count / max(len(labels), 1) * 100.0, 6)
                for name, count in (
                    ("train", len(train_indices)),
                    ("validation", len(valid_indices)),
                    ("test", len(test_indices)),
                )
            },
            "stratification": {
                "requested": config["split"]["strategy"] == "stratified",
                "applied": config["split"]["strategy"] == "stratified"
                and fallback is None,
                "fallback_reason": fallback,
            },
            "class_distribution": class_distributions,
            "cross_validation": {
                "status": "not_executed",
                "reason": "This approved run used a single holdout split, not k-fold cross-validation.",
            },
            "leakage_checks": {
                "status": "not_performed",
                "reason": "The generated run does not perform row-overlap, group-leakage, or temporal-leakage audits.",
            },
        }
    }
    diagnostic_report = {
        "schema_version": 1,
        "provenance": {
            "dataset_identity": str(config["dataset_hash"]),
            "schema_identity": str(config["schema_hash"]),
            "experiment_identity": args.experiment_id,
            "approved_plan_identity": args.plan_identity,
            "model_identity": str(MODEL_NAME),
            "model_configuration_sha256": hashlib.sha256(
                json.dumps(model_spec, sort_keys=True, separators=(",", ":")).encode(
                    "utf-8"
                )
            ).hexdigest(),
            "training_job_identity": args.training_job_id,
            "task": str(TASK),
            "training_mode": str(TRAINING_MODE),
            "metric_definitions": {
                "primary_metric": str(PRIMARY_METRIC),
                "metric_direction": str(METRIC_DIRECTION),
            },
        },
        "split": diagnostic_context["split"],
        "partitions": {
            "train": {
                "status": "sampled",
                "rows": int(diagnostic_train_count),
                "source_partition_rows": int(len(train_rows)),
                "sampling": "deterministic uniform sample without replacement",
                "seed": int(config["seed"]),
                "metrics": diagnostic_train_metrics,
                "classification": diagnostic_classification_train,
                "regression": diagnostic_regression_train,
            },
            "validation": {
                "status": "exact",
                "rows": int(len(y_valid)),
                "metrics": metrics,
                "classification": diagnostic_classification_validation,
                "regression": diagnostic_regression_validation,
            },
            "test": {
                "status": "pending_final_evaluation",
                "rows": int(len(test_indices)),
                "metrics": None,
                "classification": None,
                "regression": None,
            },
        },
        "learning_curve": extract_learning_history(estimator),
        "generalization": generalization_assessment(
            diagnostic_train_metrics,
            metrics,
            primary_metric=str(PRIMARY_METRIC),
            metric_direction=str(METRIC_DIRECTION),
            validation_rows=len(y_valid),
            baseline_validation=diagnostic_baseline_metrics,
        ),
        "feature_importance": {
            key: value for key, value in feature_importance.items() if key != "entries"
        }
        | {"entries": feature_importance.get("entries", [])[:100]},
        "warnings": list(warning_messages),
    }
    validate_diagnostics_report(diagnostic_report)
    (out_dir / "diagnostics.json").write_text(
        json.dumps(diagnostic_report, ensure_ascii=False, indent=2, allow_nan=False)
        + "\n",
        encoding="utf-8",
    )
    feature_info = {
        "input": [],
        "output": [],
        "reason": preprocessing["feature_use_reason"],
    }
    (out_dir / "features.json").write_text(
        json.dumps(feature_info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logistic_diagnostics = None
    preview_actual = np.asarray(y_valid)
    preview_predicted = np.asarray(y_pred)
    preview_actual = decode_class_labels(preview_actual, CLASS_LABELS)
    preview_predicted = decode_class_labels(preview_predicted, CLASS_LABELS)
    preview = {
        "actual": preview_actual[:1000].tolist(),
        "predicted": preview_predicted[:1000].tolist(),
    }
    complete_predictions = {
        "actual": preview_actual,
        "predicted": preview_predicted,
    }
    if y_score is not None:
        preview["score"] = np.asarray(y_score)[:1000].tolist()
        complete_scores = np.asarray(y_score)
        if complete_scores.ndim == 1:
            complete_predictions["score"] = complete_scores
        else:
            for score_index in range(complete_scores.shape[1]):
                complete_predictions[f"score_{score_index}"] = complete_scores[
                    :, score_index
                ]
    pq.write_table(
        pa.Table.from_pydict(complete_predictions),
        out_dir / "predictions_validation.parquet",
    )
    pq.write_table(
        pa.Table.from_pydict(preview), out_dir / "predictions_validation_sample.parquet"
    )
    if args.plan_identity is not None:
        evaluation_positions = deterministic_sample_indices(
            len(y_valid), maximum=20_000, seed=int(config["seed"])
        )
        evaluation_source_rows = valid_rows[evaluation_positions]
        evaluation_row_ids = [
            evaluation_row_identity(
                str(config["dataset_hash"]),
                partition_identity,
                "validation",
                int(source_row_id),
            )
            for source_row_id in evaluation_source_rows
        ]
        evaluation_predictions = {
            "evaluation_position": evaluation_positions,
            "evaluation_row_id": evaluation_row_ids,
            "source_row_id": evaluation_source_rows,
            "actual": preview_actual[evaluation_positions],
            "predicted": preview_predicted[evaluation_positions],
        }
        if y_probabilities is not None:
            if len(probability_class_labels) != y_probabilities.shape[1]:
                raise ValueError(
                    "probability output does not match the model class order"
                )
            for probability_index in range(y_probabilities.shape[1]):
                evaluation_predictions[f"probability_{probability_index}"] = (
                    y_probabilities[evaluation_positions, probability_index]
                )
        evaluation_table = pa.Table.from_pydict(evaluation_predictions)
        evaluation_table = evaluation_table.replace_schema_metadata(
            {
                b"glassbox.source_partition_rows": str(len(y_valid)).encode("ascii"),
                b"glassbox.sampling_seed": str(int(config["seed"])).encode("ascii"),
                b"glassbox.row_identity_scheme": (
                    b"sha256(dataset_fingerprint,split_identity,partition,source_row_id)/1"
                ),
                b"glassbox.probability_class_labels": json.dumps(
                    probability_class_labels, ensure_ascii=False, separators=(",", ":")
                ).encode("utf-8"),
            }
        )
        evaluation_path = out_dir / "evaluation-predictions.parquet"
        write_parquet_atomic(evaluation_table, evaluation_path)
    run_info = {
        "estimator_class": (
            f"{type(estimator).__module__}.{type(estimator).__qualname__}"
        ),
        "seconds": {
            "load": load_seconds,
            "fit_preprocessor": fit_preprocessor_seconds,
            "cleaning_fit": cleaning_fit_seconds,
            "cleaning_train_transform": cleaning_prepare_seconds,
            "transform": transform_seconds,
            "fit_model": fit_model_seconds,
            "predict_validation": predict_seconds,
            "total": time.perf_counter() - started,
        },
        "transformer_fit_seconds": ({}),
        "transformer_transform_seconds": ({}),
        "preprocessing_fit_rows": len(y_train),
        "object_sizes": object_sizes,
        "transformed_groups": group_stats,
        "peak_rss_bytes": _peak_rss_bytes(),
        "python": platform.python_version(),
        "libraries": {
            name: importlib.metadata.version(dist)
            for name, dist in (
                ("numpy", "numpy"),
                ("pandas", "pandas"),
                ("pyarrow", "pyarrow"),
                ("scikit_learn", "scikit-learn"),
            )
        },
        "threads": args.threads or MODEL_THREADS,
        "rows_used": len(y_train),
        "model_input_features": model_input_features,
        "training_mode": TRAINING_MODE,
        "split_fallback": fallback,
        "hash_verified_by_runner": args.runner_hash_verified,
        "partition_identity": partition_identity,
        "training_subset_identity": training_subset_identity,
        "partition_rows": {
            "train": len(train_indices),
            "validation": len(valid_indices),
            "test": len(test_indices),
            "omitted": len(labels)
            - len(train_indices)
            - len(valid_indices)
            - len(test_indices),
        },
        "date_parse_failures": date_parse_failures,
    }
    run_info.update(
        {
            "generator_version": GENERATOR_VERSION,
            "training_ir_identity": TRAINING_IR_IDENTITY,
        }
    )
    if logistic_diagnostics is not None:
        run_info["logistic_diagnostics"] = logistic_diagnostics
    run_info["hash_check"] = hash_check
    run_info["seconds"].update(
        {
            "hash_verification": hash_seconds,
            "split_sample": split_seconds,
        }
    )
    run_info["stage_seconds"] = {
        "hash_verification": hash_seconds,
        "target_load_and_split": split_seconds,
        "feature_load": load_seconds,
        "preprocessor_fit": fit_preprocessor_seconds,
        "cleaning_fit": cleaning_fit_seconds,
        "cleaning_train_transform": cleaning_prepare_seconds,
        "transform": transform_seconds,
        "model_fit": fit_model_seconds,
        "validation_prediction": predict_seconds,
    }
    (out_dir / "run_info.json").write_text(
        json.dumps(run_info, indent=2), encoding="utf-8"
    )
    write_seconds = time.perf_counter() - write_started
    run_info["stage_seconds"]["write_outputs"] = write_seconds
    run_info["seconds"]["write_outputs"] = write_seconds
    (out_dir / "run_info.json").write_text(
        json.dumps(run_info, indent=2), encoding="utf-8"
    )
    _progress(
        "complete",
        metrics=metrics,
        seconds=run_info["seconds"]["total"],
        logistic_diagnostics=logistic_diagnostics,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

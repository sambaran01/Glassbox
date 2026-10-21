"""Generated experiment entrypoint. This file is the executed training run."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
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
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.pipeline import Pipeline

from sklearn.linear_model import SGDClassifier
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
    regression_diagnostics,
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
    build_preprocessor_from_dict,
    decode_class_labels,
    encode_class_labels,
    fit_preprocessor_in_groups,
    load_features_from_parquet,
    nested_training_sample,
    positive_class_code,
    split_indices,
    transform_in_batches,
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


MODEL_CLASS = SGDClassifier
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

    if config.get("training_mode") == "OUT_OF_CORE":
        required = (
            args.train_shards,
            args.validation_shards,
            args.split_identity,
            args.partition_identity,
        )
        if any(value is None for value in required):
            parser.error(
                "OUT_OF_CORE training requires train/validation shard sources and "
                "their verified split identities"
            )
        from out_of_core import execute_training

        run_info = execute_training(
            config,
            train_path=args.train_shards,
            validation_path=args.validation_shards,
            output=args.out.resolve(),
            split_identity=args.split_identity,
            partition_identity=args.partition_identity,
            expected_train_source_identity=args.expected_train_source_identity,
            expected_validation_source_identity=args.expected_validation_source_identity,
            plan_identity=args.plan_identity,
            hash_verified_by_runner=args.runner_hash_verified,
            experiment_id=args.experiment_id,
            training_job_id=args.training_job_id,
            training_run_id=args.training_run_id,
            generated_script_sha256=args.expected_script_sha256
            or executed_script_sha256,
            executed_script_sha256=executed_script_sha256,
            canonical_ir_identity=args.canonical_ir_identity,
            event_callback=event_writer.record,
            diagnostic_context=args.diagnostic_context,
        )
        event_writer.record(
            "evaluation_completed",
            "out_of_core_validation_evaluation",
            input_partition="validation",
            output_partition="validation",
            rows=int(run_info.get("partition_rows", {}).get("validation", 0)),
        )
        _progress(
            "complete",
            training_mode="OUT_OF_CORE",
            seconds=run_info["seconds"]["total"],
            metrics=json.loads((args.out / "metrics.json").read_text(encoding="utf-8"))["validation"],
        )
        return 0

    problem = config["problem"]
    preprocessing = config["preprocessing"]
    target_name = problem["target"]
    split_started = time.perf_counter()
    split_columns = [target_name]
    if config["split"].get("timestamp_column"):
        split_columns.append(config["split"]["timestamp_column"])
    if config["split"].get("group_column"):
        split_columns.append(config["split"]["group_column"])
    split_frame = pq.read_table(
        args.data, columns=list(dict.fromkeys(split_columns))
    ).to_pandas()
    all_labels = split_frame[target_name]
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
    if config.get("feature_engineering") is not None:
        if config["model"]["name"] == "dummy":
            raise ValueError("feature engineering is not eligible for dummy models")
        feature_config = validate_feature_engineering_config(
            config["feature_engineering"],
            target=target_name,
            included_columns=list(preprocessing["included_columns"]),
            excluded_columns=[
                str(item["name"]) for item in preprocessing["excluded_columns"]
            ],
            dataset_fingerprint=str(config["dataset_hash"]),
            schema_fingerprint=str(config["schema_hash"]),
            model_name=str(config["model"]["name"]),
        )
        feature_config_identity = feature_config.identity
        configured_split_identity = feature_config.transformations.split_identity
        if (
            configured_split_identity is not None
            and configured_split_identity != partition_identity
        ):
            raise ValueError(
                "approved transformation split identity differs from generated split"
            )
    cleaning_pipeline = None
    cleaning_config = None
    if config.get("cleaning") is not None:
        cleaning_config = validate_cleaning_config(
            config["cleaning"],
            columns=list(preprocessing["included_columns"])
            + [str(item["name"]) for item in preprocessing["excluded_columns"]]
            + [target_name],
            target=target_name,
            excluded_columns=[
                str(item["name"]) for item in preprocessing["excluded_columns"]
            ],
        )
    sample_rows = config.get("sample_rows") or len(train_indices)
    train_selection = nested_training_sample(
        train_indices,
        labels,
        int(sample_rows),
        int(config.get("sample_seed") or config["seed"]),
        stratified=problem["task"] != "regression"
        and config["split"]["strategy"] == "stratified",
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
            str(config["dataset_hash"]), target_name, non_null_rows
        ),
        "row_identity": "registered_parquet_physical_ordinal",
        "row_count": original_rows,
        "partition_counts": partition_counts,
        "fit_row_count": len(train_rows),
    }
    write_runtime_manifest(out_dir / "split-provenance.json", split_reference)
    timer = time.perf_counter()
    is_dummy = config["model"]["name"] == "dummy"
    if is_dummy:
        y_train = pd.Series(labels[train_selection]).reset_index(drop=True)
        y_valid = pd.Series(labels[validation_selection]).reset_index(drop=True)
        # Dummy estimators require one feature for sklearn's validation, but do
        # not inspect its values. The same one-column input is used at predict.
        X_train = np.zeros((len(y_train), 1), dtype=np.float32)
        X_valid = np.zeros((len(y_valid), 1), dtype=np.float32)
    else:
        X_train, y_train, _ = load_features_from_parquet(
            args.data, preprocessing, problem, train_rows
        )
        if problem["task"] != "regression":
            y_train = encode_class_labels(y_train, list(problem["classes"]))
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
    if is_dummy:
        transformer = None
    elif feature_config is not None or cleaning_config is not None:
        if cleaning_config is not None:
            cleaning_started = time.perf_counter()
            event_writer.record(
                "preprocessing_fit_started",
                "glassbox.cleaning_pipeline",
                operation_version="1",
                input_partition="train",
                fit_partition="train",
                rows=len(X_train),
            )
            cleaning_pipeline = CleaningPipeline(
                cleaning_config,
                max_working_bytes=int(config["budget"]["memory_gb"] * 1024**3 * 0.70),
            ).fit(X_train)
            event_writer.record(
                "preprocessing_fit_completed",
                "glassbox.cleaning_pipeline",
                operation_version="1",
                input_partition="train",
                fit_partition="train",
                rows=len(X_train),
            )
            cleaning_fit_seconds = time.perf_counter() - cleaning_started
            cleaning_started = time.perf_counter()
            cleaned_train = cleaning_pipeline.transform(X_train)
            cleaning_prepare_seconds = time.perf_counter() - cleaning_started
        else:
            cleaned_train = X_train
        transform_spec = (
            feature_config.transformations
            if feature_config is not None
            else TransformSpec(
                operations=[],
                target=target_name,
                excluded_columns=[
                    str(item["name"]) for item in preprocessing["excluded_columns"]
                ],
            )
        )
        feature_sources = list(
            dict.fromkeys(
                source
                for operation in transform_spec.operations
                for source in operation.sources
            )
        )
        legacy_columns = [
            column
            for column in preprocessing["included_columns"]
            if column not in set(feature_sources)
        ]
        legacy_spec = json.loads(json.dumps(preprocessing))
        typed_columns = (
            "numeric_columns",
            "numeric_quantile_columns",
            "numeric_standard_columns",
            "boolean_columns",
            "categorical_low_columns",
            "categorical_high_columns",
            "datetime_columns",
            "gbdt_categorical_columns",
            "missing_indicator_columns",
        )
        legacy_spec["included_columns"] = legacy_columns
        for field in typed_columns:
            legacy_spec[field] = [
                column for column in legacy_spec[field] if column in legacy_columns
            ]
        legacy_transformer = (
            build_preprocessor_from_dict(legacy_spec) if legacy_columns else None
        )
        if legacy_transformer is not None:
            event_writer.record(
                "preprocessing_fit_started",
                "glassbox.column_transformer",
                operation_version="1",
                input_partition="train",
                fit_partition="train",
                rows=len(cleaned_train),
            )
            fit_preprocessor_in_groups(
                legacy_transformer,
                cleaned_train.loc[:, legacy_columns],
                y_train,
                stage_callback=lambda stage: _progress(stage),
            )
            event_writer.record(
                "preprocessing_fit_completed",
                "glassbox.column_transformer",
                operation_version="1",
                input_partition="train",
                fit_partition="train",
                rows=len(cleaned_train),
            )
        event_writer.record(
            "preprocessing_fit_started",
            "glassbox.feature_pipeline",
            operation_version="1",
            input_partition="train",
            fit_partition="train",
            rows=len(cleaned_train),
        )
        feature_pipeline = FeaturePipeline(
            transform_spec,
            resource_budget=ResourceBudget(**config["budget"]),
            input_dtypes={
                name: str(cleaned_train[name].dtype) for name in feature_sources
            },
        ).fit(cleaned_train.loc[:, feature_sources])
        event_writer.record(
            "preprocessing_fit_completed",
            "glassbox.feature_pipeline",
            operation_version="1",
            input_partition="train",
            fit_partition="train",
            rows=len(cleaned_train),
        )
        legacy_output_names = (
            []
            if legacy_transformer is None
            else [str(name) for name in legacy_transformer.get_feature_names_out()]
        )
        retained_features = (
            None
            if feature_config is None or feature_config.selection is None
            else feature_config.selection.retained_features
        )
        max_matrix_bytes = int(config["budget"]["memory_gb"] * 1024**3 * 0.70) - int(
            X_train.memory_usage(deep=True).sum()
        )
        if max_matrix_bytes <= 0:
            raise MemoryError(
                "raw training frame consumes the approved feature matrix allowance"
            )
        feature_adapter = FeatureEngineeringAdapter(
            feature_pipeline=feature_pipeline,
            legacy_transformer=legacy_transformer,
            legacy_columns=legacy_columns,
            legacy_output_names=legacy_output_names,
            retained_features=retained_features,
            max_feature_count=transform_spec.max_output_features,
            max_matrix_bytes=max_matrix_bytes,
            cleaning_pipeline=cleaning_pipeline,
        )
        transformer = feature_adapter
    else:
        transformer = build_preprocessor_from_dict(preprocessing)
        event_writer.record(
            "preprocessing_fit_started",
            "glassbox.column_transformer",
            operation_version="1",
            input_partition="train",
            fit_partition="train",
            rows=len(X_train),
        )
        fit_preprocessor_in_groups(
            transformer,
            X_train,
            y_train,
            stage_callback=lambda stage: _progress(stage),
        )
        event_writer.record(
            "preprocessing_fit_completed",
            "glassbox.column_transformer",
            operation_version="1",
            input_partition="train",
            fit_partition="train",
            rows=len(X_train),
        )
    fit_preprocessor_seconds = time.perf_counter() - timer
    _progress("fit_preprocessor", seconds=fit_preprocessor_seconds)
    timer = time.perf_counter()
    group_stats: dict[str, object] = {}
    object_sizes: dict[str, int] = {}
    if is_dummy:
        train_matrix = X_train
        valid_matrix = X_valid
    elif feature_adapter is not None:
        train_matrix = feature_adapter.transform(X_train)
        valid_matrix = None
    elif preprocessing["model_family"] == "linear":
        train_matrix = transform_in_batches(
            transformer,
            X_train,
            int(preprocessing.get("transform_batch_rows", 100_000)),
            stage_callback=lambda stage: _progress(stage),
        )
        valid_matrix = None
        if config["model"]["name"] == "logistic" and not preprocessing.get(
            "sparse_one_hot", False
        ):
            for group_name, group_slice in transformer.output_indices_.items():
                group = train_matrix.iloc[:100_000, group_slice]
                if group.shape[1] == 0:
                    continue
                values = group.to_numpy(dtype=np.float32, na_value=np.nan)
                column_stds = np.nanstd(values, axis=0)
                group_stats[group_name] = {
                    "min": float(np.nanmin(values)),
                    "max": float(np.nanmax(values)),
                    "std": float(np.nanstd(values)),
                    "columns_std_gt_100": int(np.sum(column_stds > 100)),
                    "columns_std_lt_1e-6": int(np.sum(column_stds < 1e-6)),
                    "output_columns": int(group.shape[1]),
                }
    else:
        train_matrix = transformer.transform(X_train)
        valid_matrix = None
    model_input_features = int(train_matrix.shape[1])
    transform_seconds = time.perf_counter() - timer
    if not is_dummy:
        event_writer.record(
            "feature_transform_applied",
            "generated_preprocessing_pipeline",
            input_partition="train",
            output_partition="train",
            rows=len(X_train),
        )
    if not is_dummy:
        object_sizes["raw_train_frame_bytes"] = int(
            X_train.memory_usage(deep=True).sum()
        )
        object_sizes["train_matrix_bytes"] = int(
            train_matrix.memory_usage(deep=True).sum()
            if hasattr(train_matrix, "memory_usage")
            else (
                train_matrix.data.nbytes
                + train_matrix.indices.nbytes
                + train_matrix.indptr.nbytes
                if hasattr(train_matrix, "indptr")
                else getattr(train_matrix, "nbytes", 0)
            )
        )
        object_sizes["transform_batch_bytes"] = int(
            min(
                int(preprocessing.get("transform_batch_rows", 100_000)),
                len(X_train),
            )
            * train_matrix.shape[1]
            * 4
        )
        object_sizes["train_matrix_dtype"] = str(
            getattr(train_matrix, "dtype", "mixed")
        )
    if not is_dummy:
        del X_train
        import gc

        gc.collect()
        pa.default_memory_pool().release_unused()
        valid_load_timer = time.perf_counter()
        X_valid, y_valid, _ = load_features_from_parquet(
            args.data, preprocessing, problem, valid_rows
        )
        if problem["task"] != "regression":
            y_valid = encode_class_labels(y_valid, list(problem["classes"]))
        for name, values in (
            getattr(X_valid, "attrs", {}).get("date_parse_failures", {}).items()
        ):
            current = date_parse_failures.setdefault(name, dict(values))
            current["count"] = int(current.get("count", 0)) + int(values["count"])
            current["sample_size"] = int(current.get("sample_size", 0)) + int(
                values["sample_size"]
            )
            current["share"] = current["count"] / max(current["sample_size"], 1)
        object_sizes["raw_valid_frame_bytes"] = int(
            X_valid.memory_usage(deep=True).sum()
        )
        load_seconds += time.perf_counter() - valid_load_timer
        if feature_adapter is not None:
            valid_matrix = feature_adapter.transform(X_valid)
            object_sizes["valid_matrix_bytes"] = int(
                valid_matrix.data.nbytes
                + valid_matrix.indices.nbytes
                + valid_matrix.indptr.nbytes
                if hasattr(valid_matrix, "indptr")
                else (
                    valid_matrix.memory_usage(deep=True).sum()
                    if hasattr(valid_matrix, "memory_usage")
                    else valid_matrix.nbytes
                )
            )
        elif preprocessing["model_family"] == "gbdt":
            valid_matrix = transformer.transform(X_valid)
            object_sizes["valid_matrix_bytes"] = int(
                valid_matrix.memory_usage(deep=True).sum()
                if hasattr(valid_matrix, "memory_usage")
                else getattr(valid_matrix, "nbytes", 0)
            )
    _progress("transform", seconds=transform_seconds)
    model_spec = config["model"]
    params = dict(model_spec["params"])
    params.pop("task", None)
    params.pop("threads", None)
    params.pop("input_features", None)
    params.pop("dataset_rows", None)
    if PLUGIN_ENABLED:
        if "__glassbox_plugin__" not in model_spec["params"]:
            raise ValueError("approved plugin identity is missing from model config")
        plugin_binding = dict(model_spec["params"]["__glassbox_plugin__"])
        plugin_binding["plugin_config"] = model_spec["params"].get(
            "__glassbox_plugin_config__"
        )
        estimator = build_estimator(plugin_binding)
    elif model_spec["name"] == "dummy":
        if problem["task"] == "regression":
            estimator = DummyRegressor(
                **{k: v for k, v in params.items() if k in {"strategy", "constant"}}
            )
        else:
            estimator = DummyClassifier(
                random_state=model_spec["seed"],
                **{k: v for k, v in params.items() if k in {"strategy", "constant"}},
            )
    else:
        if model_spec["name"] == "logistic" and problem["task"] == "regression":
            from sklearn.linear_model import Ridge

            params = {
                k: v for k, v in params.items() if k in {"alpha", "fit_intercept"}
            }
            estimator = Ridge(**params)
        elif model_spec["name"] in {"random_forest", "hist_gradient_boosting"}:
            params.setdefault("random_state", model_spec["seed"])
            estimator = MODEL_CLASS(**params)
        else:
            params.setdefault("random_state", model_spec["seed"])
            if model_spec["name"] == "lightgbm":
                params.pop("random_state", None)
                params.setdefault("num_threads", args.threads or model_spec["threads"])
                estimator = MODEL_CLASS(**params)
            else:
                params.pop("threads", None)
                estimator = MODEL_CLASS(**params)
    warning_messages: list[str] = []
    timer = time.perf_counter()
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        early = model_spec.get("early_stopping", {})
        event_writer.record(
            "model_fit_started",
            f"model:{model_spec['name']}",
            input_partition="train",
            fit_partition="train",
            rows=len(y_train),
        )
        if model_spec["name"] == "lightgbm" and early.get("enabled"):
            from lightgbm import early_stopping

            stopping = early_stopping(int(early.get("patience", 50)), verbose=False)
            estimator.fit(
                train_matrix,
                y_train,
                eval_X=valid_matrix,
                eval_y=y_valid,
                callbacks=[stopping],
            )
        else:
            estimator.fit(train_matrix, y_train)
        warning_messages = [str(item.message) for item in captured]
    event_writer.record(
        "model_fit_completed",
        f"model:{model_spec['name']}",
        input_partition="train",
        fit_partition="train",
        rows=len(y_train),
    )
    fit_model_seconds = time.perf_counter() - timer
    if not is_dummy and preprocessing["model_family"] == "linear":
        del train_matrix
        import gc

        gc.collect()
        pa.default_memory_pool().release_unused()
    _progress("fit_model", seconds=fit_model_seconds, warnings=warning_messages)
    n_iter_value = getattr(estimator, "n_iter_", None)
    n_iter = int(np.max(n_iter_value)) if n_iter_value is not None else None
    max_iter = getattr(estimator, "max_iter", None)
    converged = not (
        max_iter is not None and n_iter is not None and n_iter >= int(max_iter)
    )
    pipeline = (
        estimator
        if is_dummy
        else Pipeline([("preprocessor", transformer), ("estimator", estimator)])
    )
    timer = time.perf_counter()
    y_pred = predict_in_batches(pipeline, valid_matrix if is_dummy else X_valid, 50_000)
    y_score = None
    y_probabilities = None
    probability_class_labels = []
    threshold = None
    if problem["task"] == "binary_classification" and hasattr(
        pipeline, "predict_proba"
    ):
        probabilities = predict_in_batches(
            pipeline,
            valid_matrix if is_dummy else X_valid,
            50_000,
            method="predict_proba",
        )
        y_probabilities = probabilities
        classes = np.asarray(pipeline.classes_)
        probability_class_labels = [problem["classes"][int(value)] for value in classes]
        pos = positive_class_code(problem)
        pos_idx = int(np.flatnonzero(classes == pos)[0])
        positive_label = classes[pos_idx]
        y_score = probabilities[:, pos_idx]
        threshold = tune_threshold(y_valid, y_score)
        negative = next(value for value in classes if value != pos)
        y_pred = np.where(y_score >= threshold, positive_label, negative)
    elif problem["task"] == "multiclass_classification" and hasattr(
        pipeline, "predict_proba"
    ):
        y_score = predict_in_batches(
            pipeline,
            valid_matrix if is_dummy else X_valid,
            50_000,
            method="predict_proba",
        )
        y_probabilities = y_score
        probability_class_labels = [
            problem["classes"][int(value)] for value in np.asarray(pipeline.classes_)
        ]
    predict_seconds = time.perf_counter() - timer
    if not is_dummy:
        del X_valid
        if valid_matrix is not None:
            del valid_matrix
        import gc

        gc.collect()
        pa.default_memory_pool().release_unused()
    if not is_dummy:
        event_writer.record(
            "feature_transform_applied",
            "generated_preprocessing_pipeline",
            input_partition="validation",
            output_partition="validation",
            rows=len(y_valid),
        )
    metrics = compute_metrics(
        problem["task"],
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
            problem["task"],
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
    if problem["task"] != "regression":
        metrics["class_mapping"] = {
            str(index): str(label) for index, label in enumerate(problem["classes"])
        }
    metrics["date_parse_failures"] = date_parse_failures
    if not converged:
        warning_messages.append(
            "Estimator reached max_iter; convergence is not confirmed"
        )
        metrics["warnings"] = warning_messages
    write_started = time.perf_counter()
    transient_timing_metadata = []
    if transformer is not None:
        for attribute_name in (
            "_glassbox_group_fit_seconds",
            "_glassbox_group_transform_seconds",
        ):
            if hasattr(transformer, attribute_name):
                transient_timing_metadata.append(
                    (attribute_name, getattr(transformer, attribute_name))
                )
                delattr(transformer, attribute_name)
    try:
        joblib.dump(pipeline, out_dir / "model" / "model.joblib")
    finally:
        for attribute_name, value in transient_timing_metadata:
            setattr(transformer, attribute_name, value)
    (out_dir / "metrics.json").write_text(
        json.dumps({"validation": metrics}, allow_nan=False, indent=2), encoding="utf-8"
    )
    feature_names = (
        [] if is_dummy else [str(name) for name in transformer.get_feature_names_out()]
    )

    diagnostic_train_count = min(len(train_rows), 2_000)
    diagnostic_train_indices = deterministic_sample_indices(
        len(train_rows), maximum=diagnostic_train_count, seed=int(config["seed"])
    )
    diagnostic_train_rows = train_rows[diagnostic_train_indices]
    if is_dummy:
        diagnostic_y_train = np.asarray(y_train)[diagnostic_train_indices]
        diagnostic_X_train = np.zeros((len(diagnostic_y_train), 1), dtype=np.float32)
    else:
        diagnostic_X_train, diagnostic_y_train, _ = load_features_from_parquet(
            args.data, preprocessing, problem, diagnostic_train_rows
        )
        if problem["task"] != "regression":
            diagnostic_y_train = encode_class_labels(
                diagnostic_y_train, list(problem["classes"])
            )
    diagnostic_train_predicted = predict_in_batches(
        pipeline, diagnostic_X_train, 50_000
    )
    diagnostic_train_scores = None
    if problem["task"] != "regression" and hasattr(pipeline, "predict_proba"):
        diagnostic_train_scores = predict_in_batches(
            pipeline, diagnostic_X_train, 50_000, method="predict_proba"
        )
        if problem["task"] == "binary_classification":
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
        problem["task"],
        diagnostic_y_train,
        diagnostic_train_predicted,
        diagnostic_train_scores,
        positive_class_code(problem),
        threshold,
    )
    diagnostic_baseline_metrics = None
    if problem["task"] == "regression":
        baseline_value = float(np.mean(np.asarray(y_train, dtype=np.float64)))
        diagnostic_baseline_metrics = compute_metrics(
            problem["task"],
            y_valid,
            np.full(len(y_valid), baseline_value, dtype=np.float64),
        )
    elif len(problem["classes"]) > 0:
        train_label_counts = np.bincount(
            np.asarray(y_train, dtype=np.int64), minlength=len(problem["classes"])
        )
        baseline_code = int(np.argmax(train_label_counts))
        diagnostic_baseline_metrics = compute_metrics(
            problem["task"],
            y_valid,
            np.full(len(y_valid), baseline_code, dtype=np.int64),
            positive_class=positive_class_code(problem),
        )
    diagnostic_classification_train = (
        classification_diagnostics(
            diagnostic_y_train,
            diagnostic_train_predicted,
            list(problem["classes"]),
        )
        if problem["task"] != "regression"
        else None
    )
    diagnostic_classification_validation = (
        classification_diagnostics(y_valid, y_pred, list(problem["classes"]))
        if problem["task"] != "regression"
        else None
    )
    diagnostic_regression_train = (
        regression_diagnostics(
            diagnostic_y_train,
            diagnostic_train_predicted,
            seed=int(config["seed"]),
        )
        if problem["task"] == "regression"
        else None
    )
    diagnostic_regression_validation = (
        regression_diagnostics(y_valid, y_pred, seed=int(config["seed"]))
        if problem["task"] == "regression"
        else None
    )
    feature_importance = compute_feature_importance(
        estimator, feature_names, str(model_spec["name"])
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
    classes = list(problem["classes"])
    class_distributions: dict[str, dict[str, int]] = {}
    if problem["task"] != "regression":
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
            "model_identity": str(model_spec["name"]),
            "model_configuration_sha256": hashlib.sha256(
                json.dumps(model_spec, sort_keys=True, separators=(",", ":")).encode(
                    "utf-8"
                )
            ).hexdigest(),
            "training_job_identity": args.training_job_id,
            "task": str(problem["task"]),
            "training_mode": str(config["training_mode"]),
            "metric_definitions": {
                "primary_metric": str(problem["primary_metric"]),
                "metric_direction": str(problem["metric_direction"]),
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
            primary_metric=str(problem["primary_metric"]),
            metric_direction=str(problem["metric_direction"]),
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
    feature_info = (
        {"input": [], "output": [], "reason": preprocessing["feature_use_reason"]}
        if is_dummy
        else {"input": preprocessing["included_columns"], "output": feature_names}
    )
    (out_dir / "features.json").write_text(
        json.dumps(feature_info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if feature_adapter is not None:
        state_document = feature_state_document(
            approved_config=(
                None
                if feature_config is None
                else feature_config.model_dump(mode="json")
            ),
            approved_identity=feature_config_identity,
            adapter=feature_adapter,
            dataset_fingerprint=str(config["dataset_hash"]),
            schema_fingerprint=str(config["schema_hash"]),
            partition_identity=partition_identity,
            training_subset_identity=training_subset_identity,
        )
        (out_dir / "feature_engineering_state.json").write_text(
            json.dumps(
                state_document,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
                allow_nan=False,
            )
            + "\n",
            encoding="utf-8",
        )
    logistic_diagnostics = None
    if (
        model_spec["name"] == "logistic"
        and problem["task"] != "regression"
        and hasattr(estimator, "coef_")
    ):
        coefficients = np.asarray(estimator.coef_).reshape(-1)
        order = np.argsort(np.abs(coefficients))[-10:][::-1]
        logistic_diagnostics = {
            "solver": estimator.solver,
            "C": float(estimator.C),
            "max_iter": int(estimator.max_iter),
            "n_iter": n_iter,
            "hit_max_iter": bool(
                n_iter is not None and n_iter >= int(estimator.max_iter)
            ),
            "positive_rate_train": (
                float(np.mean(np.asarray(y_train) == positive_class_code(problem)))
                if problem["task"] == "binary_classification"
                else None
            ),
            "validation_score_std": float(np.std(y_score))
            if y_score is not None
            else None,
            "validation_score_distinct": int(np.unique(y_score).size)
            if y_score is not None
            else None,
            "coefficient_l2_norm": float(np.linalg.norm(coefficients)),
            "coefficient_dtype": str(np.asarray(estimator.coef_).dtype),
            "largest_coefficients": [
                {
                    "feature": feature_names[int(index) % len(feature_names)],
                    "coefficient": float(coefficients[int(index)]),
                    **(
                        {
                            "class": str(
                                problem["classes"][int(index) // len(feature_names)]
                            )
                        }
                        if coefficients.size > len(feature_names)
                        else {}
                    ),
                }
                for index in order
                if feature_names
            ],
            "transformed_groups": group_stats,
        }
    preview_actual = np.asarray(y_valid)
    preview_predicted = np.asarray(y_pred)
    if problem["task"] != "regression":
        preview_actual = decode_class_labels(preview_actual, problem["classes"])
        preview_predicted = decode_class_labels(preview_predicted, problem["classes"])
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
        "transformer_fit_seconds": (
            getattr(transformer, "_glassbox_group_fit_seconds", {})
            if transformer is not None
            else {}
        ),
        "transformer_transform_seconds": (
            getattr(transformer, "_glassbox_group_transform_seconds", {})
            if transformer is not None
            else {}
        ),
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
        "threads": args.threads or model_spec["threads"],
        "rows_used": len(y_train),
        "model_input_features": model_input_features,
        "training_mode": config["training_mode"],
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
    if feature_adapter is not None:
        run_info["feature_engineering"] = {
            "approved_config_identity": feature_config_identity,
            "transformation_state_identity": feature_adapter.state_identity,
            "operation_order": [
                operation.operation_id
                for operation in (
                    []
                    if feature_config is None
                    else feature_config.transformations.operations
                )
            ],
            "generated_feature_names": list(feature_adapter.output_names),
            "selected_feature_names": list(feature_adapter.selected_names),
            "feature_lineage": feature_adapter.feature_lineage,
        }
        if cleaning_pipeline is not None:
            run_info["cleaning"] = {
                "approved_config_identity": cleaning_config.identity,
                "state_identity": cleaning_pipeline.state_identity,
                "operation_count": len(cleaning_config.columns),
                "fitted_columns": [
                    policy.column for policy in cleaning_pipeline.config.columns
                ],
            }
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

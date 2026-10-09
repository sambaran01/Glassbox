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
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.pipeline import Pipeline

from sklearn.linear_model import LogisticRegression
from preprocessing import (
    build_preprocessor_from_dict,
    fit_preprocessor_in_groups,
    load_features_from_parquet,
    split_indices,
    nested_training_sample,
    transform_in_batches,
)
from evaluation import compute_metrics, predict_in_batches, tune_threshold

"""Streaming content and schema identities for Parquet and source files."""


import codecs
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq

LOGICAL_BATCH_ROWS = 65_536
HASH_BLOCK_BYTES = 1024 * 1024


def source_sha256(path: Path, *, validate_utf8: bool = False) -> str:
    """Hash a source file in bounded blocks, optionally validating CSV UTF-8."""
    return _source_hash(path, validate_utf8=validate_utf8)[0]


def source_sha256_with_line_count(
    path: Path, *, validate_utf8: bool = False
) -> tuple[str, int]:
    """Return the source digest and physical line count in the same pass."""
    return _source_hash(path, validate_utf8=validate_utf8)


def _source_hash(path: Path, *, validate_utf8: bool) -> tuple[str, int]:
    digest = hashlib.sha256()
    decoder = codecs.getincrementaldecoder("utf-8")() if validate_utf8 else None
    newline_count = 0
    last_byte = b""
    with path.open("rb") as stream:
        while block := stream.read(HASH_BLOCK_BYTES):
            digest.update(block)
            newline_count += block.count(b"\n")
            last_byte = block[-1:]
            if decoder is not None:
                try:
                    decoder.decode(block)
                except UnicodeDecodeError as exc:
                    raise ValueError("CSV input is not valid UTF-8") from exc
    if decoder is not None:
        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError as exc:
            raise ValueError("CSV input is not valid UTF-8") from exc
    return digest.hexdigest(), newline_count + int(last_byte not in (b"", b"\n"))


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
    # pre_buffer=True retains column chunks for the whole file; disabling it is
    # essential for bounded-memory hashing on large Parquet inputs.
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
    schema_digest = schema_hash(schema)
    digest = hashlib.sha256()
    digest.update(bytes.fromhex(schema_digest))
    names = [str(column["name"]) for column in schema]
    for arrays in _logical_batches(path, LOGICAL_BATCH_ROWS, batch_rows):
        digest.update(len(arrays[0]).to_bytes(8, "big"))
        for name, array in zip(names, arrays, strict=True):
            encoded = _array_bytes(name, array)
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
    return digest.hexdigest()


MODEL_CLASS = LogisticRegression


def _progress(stage: str, **details: object) -> None:
    print(json.dumps({"stage": stage, **details}, ensure_ascii=False), flush=True)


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
    args = parser.parse_args()
    started = time.perf_counter()
    source_dir = Path(__file__).resolve().parent
    config_path = source_dir / "config.json"
    if not config_path.is_file():
        config_path = source_dir.parent / "config" / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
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
    _progress(
        "hash_verification", status="skipped" if args.skip_hash_check else "verified"
    )
    problem = config["problem"]
    preprocessing = config["preprocessing"]
    target_name = problem["target"]
    all_labels = pq.read_table(args.data, columns=[target_name])[
        target_name
    ].to_pandas()
    non_null_rows = np.flatnonzero(all_labels.notna().to_numpy()).astype(np.int64)
    labels = all_labels.dropna().to_numpy()
    train_indices, valid_indices, _test_indices, fallback = split_indices(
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
    train_rows = non_null_rows[train_selection]
    valid_rows = non_null_rows[valid_indices]
    out_dir = args.out.resolve()
    (out_dir / "model").mkdir(parents=True, exist_ok=True)
    timer = time.perf_counter()
    is_dummy = config["model"]["name"] == "dummy"
    if is_dummy:
        y_train = pd.Series(labels[train_selection]).reset_index(drop=True)
        y_valid = pd.Series(labels[valid_indices]).reset_index(drop=True)
        # Dummy estimators require one feature for sklearn's validation, but do
        # not inspect its values. The same one-column input is used at predict.
        X_train = np.zeros((len(y_train), 1), dtype=np.float32)
        X_valid = np.zeros((len(y_valid), 1), dtype=np.float32)
    else:
        X_train, y_train, _ = load_features_from_parquet(
            args.data, preprocessing, problem, train_rows
        )
    date_parse_failures = {
        name: dict(values)
        for name, values in getattr(X_train, "attrs", {}).get(
            "date_parse_failures", {}
        ).items()
    }
    load_seconds = time.perf_counter() - timer
    _progress("load_features", rows=len(X_train), seconds=load_seconds)
    timer = time.perf_counter()
    transformer = None if is_dummy else build_preprocessor_from_dict(preprocessing)
    if transformer is not None:
        fit_preprocessor_in_groups(
            transformer,
            X_train,
            y_train,
            stage_callback=lambda stage: _progress(stage),
        )
    fit_preprocessor_seconds = time.perf_counter() - timer
    _progress("fit_preprocessor", seconds=fit_preprocessor_seconds)
    timer = time.perf_counter()
    group_stats: dict[str, object] = {}
    object_sizes: dict[str, int] = {}
    if is_dummy:
        train_matrix = X_train
        valid_matrix = X_valid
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
    transform_seconds = time.perf_counter() - timer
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
        for name, values in getattr(X_valid, "attrs", {}).get(
            "date_parse_failures", {}
        ).items():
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
        if preprocessing["model_family"] == "gbdt":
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
    if model_spec["name"] == "dummy":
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
        classes = np.asarray(pipeline.classes_)
        pos = problem.get("positive_class")
        pos_idx = int(np.flatnonzero(classes.astype(str) == str(pos))[0])
        positive_label = classes[pos_idx]
        y_score = probabilities[:, pos_idx]
        threshold = tune_threshold(y_valid, y_score)
        negative = next(value for value in classes if str(value) != str(pos))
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
    predict_seconds = time.perf_counter() - timer
    if not is_dummy:
        del X_valid
        if valid_matrix is not None:
            del valid_matrix
        import gc

        gc.collect()
        pa.default_memory_pool().release_unused()
    metrics = compute_metrics(
        problem["task"],
        y_valid,
        y_pred,
        y_score,
        problem.get("positive_class"),
        threshold,
    )
    metrics.update(
        {"n_iter": n_iter, "converged": converged, "warnings": warning_messages}
    )
    metrics["date_parse_failures"] = date_parse_failures
    if not converged:
        warning_messages.append(
            "Estimator reached max_iter; convergence is not confirmed"
        )
        metrics["warnings"] = warning_messages
    joblib.dump(pipeline, out_dir / "model" / "model.joblib")
    (out_dir / "metrics.json").write_text(
        json.dumps({"validation": metrics}, allow_nan=False, indent=2), encoding="utf-8"
    )
    feature_names = (
        [] if is_dummy else [str(name) for name in transformer.get_feature_names_out()]
    )
    feature_info = (
        {"input": [], "output": [], "reason": preprocessing["feature_use_reason"]}
        if is_dummy
        else {"input": preprocessing["included_columns"], "output": feature_names}
    )
    (out_dir / "features.json").write_text(
        json.dumps(feature_info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logistic_diagnostics = None
    if model_spec["name"] == "logistic" and hasattr(estimator, "coef_"):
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
            "positive_rate_train": float(
                np.mean(
                    np.asarray(y_train).astype(str)
                    == str(problem.get("positive_class"))
                )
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
                    "feature": feature_names[int(index)],
                    "coefficient": float(coefficients[int(index)]),
                }
                for index in order
            ],
            "transformed_groups": group_stats,
        }
    preview = {
        "actual": np.asarray(y_valid)[:1000].tolist(),
        "predicted": np.asarray(y_pred)[:1000].tolist(),
    }
    if y_score is not None:
        preview["score"] = np.asarray(y_score)[:1000].tolist()
    pq.write_table(
        pa.Table.from_pydict(preview), out_dir / "predictions_validation_sample.parquet"
    )
    run_info = {
        "seconds": {
            "load": load_seconds,
            "fit_preprocessor": fit_preprocessor_seconds,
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
        "training_mode": config["training_mode"],
        "split_fallback": fallback,
        "date_parse_failures": date_parse_failures,
    }
    if logistic_diagnostics is not None:
        run_info["logistic_diagnostics"] = logistic_diagnostics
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

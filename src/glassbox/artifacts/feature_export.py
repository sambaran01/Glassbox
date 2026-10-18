"""Bounded, package-based transformed-feature export."""

from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import joblib  # type: ignore[import-untyped]
import numpy as np
import pandas as pd
import psutil
import pyarrow as pa
import pyarrow.parquet as pq
from scipy import sparse  # type: ignore[import-untyped]

from glassbox.artifacts.package import verify_manifest
from glassbox.core.staging import (
    create_staging_directory,
    remove_staging_metadata,
    rename_staged_directory,
)

MAX_EXPORT_ROWS = 2_000_000
MAX_MANIFEST_BYTES = 16 * 1024 * 1024


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _matrix_bytes(matrix: Any) -> int:
    if sparse.issparse(matrix):
        value = sparse.csr_matrix(matrix)
        return int(value.data.nbytes + value.indices.nbytes + value.indptr.nbytes)
    if isinstance(matrix, pd.DataFrame):
        return int(matrix.memory_usage(index=True, deep=True).sum())
    return int(np.asarray(matrix).nbytes)


def _feature_names(preprocessor: Any) -> list[str]:
    names = [str(value) for value in preprocessor.get_feature_names_out()]
    if not names or len(names) != len(set(names)):
        raise ValueError("package preprocessor has an invalid output feature schema")
    return names


def _load_packaged_model(package: Path, model_path: Path) -> Any:
    """Load a trusted generated model with its packaged preprocessing module.

    Generated estimators may pickle classes from ``preprocessing.py``.  The
    export command runs inside the Glassbox process, whose import path does not
    include the package's source directory, so resolve that module from the
    manifest-verified package while loading the model.
    """
    source = package / "source"
    preprocessing = source / "preprocessing.py"
    if not preprocessing.is_file():
        raise ValueError("package is missing its generated preprocessing runtime")
    source_text = str(source)
    previous = sys.modules.get("preprocessing")
    previous_file = getattr(previous, "__file__", None)
    replace_module = previous is not None and (
        previous_file is None
        or Path(previous_file).resolve() != preprocessing.resolve()
    )
    if replace_module:
        del sys.modules["preprocessing"]
    sys.path.insert(0, source_text)
    try:
        importlib.import_module("preprocessing")
        return joblib.load(model_path)
    finally:
        if sys.path and sys.path[0] == source_text:
            sys.path.pop(0)
        if replace_module:
            sys.modules.pop("preprocessing", None)
            assert previous is not None
            sys.modules["preprocessing"] = previous


def export_package_features(
    package_dir: str | Path,
    input_path: str | Path,
    output_dir: str | Path,
    *,
    chunk_rows: int = 10_000,
    max_output_bytes: int = 512 * 1024**2,
) -> dict[str, Any]:
    """Apply the package's frozen preprocessor and atomically publish an export.

    The model artifact is joblib and therefore trusted local code. Input must be
    Parquet. Dense results stream to Parquet; sparse results are accumulated in
    CSR under the explicit output-byte cap and saved as NPZ.
    """
    package = Path(package_dir).expanduser().resolve()
    source = Path(input_path).expanduser().resolve()
    destination = Path(output_dir).expanduser().resolve()
    if chunk_rows < 1 or max_output_bytes < 1024:
        raise ValueError("chunk_rows and max_output_bytes must be positive")
    if destination.exists():
        raise FileExistsError(f"export destination already exists: {destination}")
    failures = verify_manifest(package)
    if failures:
        raise ValueError("package manifest verification failed: " + ", ".join(failures))
    if source.suffix.lower() != ".parquet":
        raise ValueError("feature export currently accepts Parquet input only")
    config = json.loads(
        (package / "config" / "config.json").read_text(encoding="utf-8")
    )
    parquet = pq.ParquetFile(source, pre_buffer=False)
    rows = int(parquet.metadata.num_rows)
    if rows > MAX_EXPORT_ROWS:
        raise ValueError(f"export row count {rows} exceeds cap {MAX_EXPORT_ROWS}")
    budget = config["budget"]
    budget_cap = int(float(budget["memory_gb"]) * 1024**3 * 0.70)
    allowed = min(max_output_bytes, budget_cap)
    model_path = package / "model" / "model.joblib"
    # Explicitly trusted model-package boundary, consistent with predict.py.
    model = _load_packaged_model(package, model_path)
    estimator = model.named_steps["preprocessor"]
    names = _feature_names(estimator)
    if len(names) > int(
        config.get("feature_engineering", {})
        .get("transformations", {})
        .get("max_output_features", 100_000)
    ) and config.get("feature_engineering"):
        raise ValueError("package feature width exceeds approved cap")
    required = list(config["preprocessing"]["included_columns"])
    required = [name for name in required if name != config["preprocessing"]["target"]]
    missing = sorted(set(required) - set(parquet.schema_arrow.names))
    if missing:
        raise ValueError(f"input schema is missing required columns: {missing}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = create_staging_directory(
        destination.parent, kind="feature-export", destination=destination
    )
    started = time.perf_counter()
    dense_writer: pq.ParquetWriter | None = None
    sparse_blocks: list[Any] = []
    sparse_bytes = 0
    offset = 0
    peak_rss_bytes = 0
    representation = (
        "sparse_npz"
        if getattr(estimator, "feature_pipeline", None) is not None
        and getattr(estimator.feature_pipeline, "sparse_output", False)
        else "dense_parquet"
    )
    try:
        for batch in parquet.iter_batches(batch_size=chunk_rows, columns=required):
            peak_rss_bytes = max(
                peak_rss_bytes, int(psutil.Process().memory_info().rss)
            )
            frame = batch.to_pandas()
            transformed = estimator.transform(frame)
            count = len(frame)
            if sparse.issparse(transformed):
                representation = "sparse_npz"
                block = sparse.csr_matrix(transformed, dtype=np.float32)
                sparse_bytes += _matrix_bytes(block)
                if sparse_bytes * 2 > allowed:
                    raise MemoryError(
                        f"sparse blocks plus assembly need {sparse_bytes * 2} bytes, "
                        f"over cap {allowed}"
                    )
                sparse_blocks.append(block)
            else:
                if sparse_blocks:
                    raise ValueError(
                        "package output representation changed between batches"
                    )
                representation = "dense_parquet"
                if isinstance(transformed, pd.DataFrame):
                    values = transformed
                    values.columns = names
                    table = pa.Table.from_pandas(values, preserve_index=False)
                else:
                    array = np.asarray(transformed)
                    if array.ndim != 2 or array.shape[1] != len(names):
                        raise ValueError(
                            "package produced an unexpected dense output schema"
                        )
                    table = pa.Table.from_pandas(
                        pd.DataFrame(array, columns=names), preserve_index=False
                    )
                table = table.append_column(
                    "_glassbox_row_index", pa.array(np.arange(offset, offset + count))
                )
                if table.nbytes > allowed:
                    raise MemoryError(
                        "one dense export batch exceeds configured output cap"
                    )
                if dense_writer is None:
                    dense_writer = pq.ParquetWriter(
                        stage / "features.parquet", table.schema
                    )
                dense_writer.write_table(table)
                if (stage / "features.parquet").stat().st_size > max_output_bytes:
                    raise ValueError("dense export exceeded max_output_bytes")
            offset += count
        if dense_writer is not None:
            dense_writer.close()
            dense_writer = None
        if sparse_blocks:
            matrix = sparse.vstack(sparse_blocks, format="csr", dtype=np.float32)
            actual_sparse_bytes = _matrix_bytes(matrix)
            if actual_sparse_bytes + sparse_bytes > allowed:
                raise MemoryError(
                    f"sparse blocks plus assembled matrix need "
                    f"{actual_sparse_bytes + sparse_bytes} bytes, over cap {allowed}"
                )
            sparse.save_npz(stage / "features.npz", matrix, compressed=True)
            if (stage / "features.npz").stat().st_size > max_output_bytes:
                raise ValueError("sparse export exceeded max_output_bytes")
            (stage / "sparse-schema.json").write_text(
                json.dumps(
                    {
                        "shape": list(matrix.shape),
                        "feature_names": names,
                        "row_index": "zero-based input row order",
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            if (stage / "sparse-schema.json").stat().st_size > MAX_MANIFEST_BYTES:
                raise ValueError("sparse schema exceeds manifest size cap")
        if offset != rows:
            raise ValueError(f"export row count {offset} differs from input {rows}")
        elapsed = time.perf_counter() - started
        output_name = (
            "features.npz" if representation == "sparse_npz" else "features.parquet"
        )
        output_file = stage / output_name
        payload: dict[str, Any] = {
            "schema_version": 1,
            "dataset_fingerprint": config["dataset_hash"],
            "schema_fingerprint": config["schema_hash"],
            "source_package_manifest_sha256": _sha256_file(package / "manifest.json"),
            "source_input_sha256": _sha256_file(source),
            "cleaning_state_hash": None,
            "feature_state_hash": None,
            "selected_schema_identity": hashlib.sha256(_canonical(names)).hexdigest(),
            "output_feature_names": names,
            "feature_lineage": [],
            "row_count": offset,
            "column_count": len(names),
            "representation": representation,
            "output_file": output_name,
            "output_sha256": _sha256_file(output_file),
            "output_size_bytes": output_file.stat().st_size,
            "resource": {
                "configured_budget_gb": budget["memory_gb"],
                "output_byte_cap": allowed,
                "chunk_rows": chunk_rows,
                "elapsed_seconds": elapsed,
                "sampled_peak_process_rss_bytes": peak_rss_bytes,
                "dense_batch_estimate_bytes": chunk_rows * len(names) * 16,
            },
        }
        feature_state_path = package / "metadata" / "feature-engineering.json"
        if feature_state_path.is_file():
            state = json.loads(feature_state_path.read_text(encoding="utf-8"))
            payload["feature_state_hash"] = _sha256_file(feature_state_path)
            payload["feature_lineage"] = state.get("feature_lineage", [])
            payload["cleaning_lineage"] = state.get("cleaning_lineage", [])
            cleaning_state = state.get("cleaning_state")
            if cleaning_state is not None:
                payload["cleaning_state_hash"] = hashlib.sha256(
                    _canonical(cleaning_state)
                ).hexdigest()
        else:
            payload["cleaning_lineage"] = []
        payload["integrity_sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
        manifest = stage / "export-manifest.json"
        content = (
            json.dumps(
                payload, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False
            )
            + "\n"
        )
        if len(content.encode("utf-8")) > MAX_MANIFEST_BYTES:
            raise ValueError("export manifest exceeds configured size cap")
        manifest.write_text(content, encoding="utf-8")
        rename_staged_directory(stage, destination)
        remove_staging_metadata(stage)
        return payload
    except Exception:
        if dense_writer is not None:
            dense_writer.close()
        shutil.rmtree(stage, ignore_errors=True)
        remove_staging_metadata(stage)
        raise


def verify_export(path: str | Path) -> list[str]:
    """Verify export sidecar integrity and exported file checksum."""
    root = Path(path).expanduser().resolve()
    manifest_path = root / "export-manifest.json"
    try:
        if manifest_path.stat().st_size > MAX_MANIFEST_BYTES:
            return ["export-manifest.json exceeds size cap"]
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        identity = payload.pop("integrity_sha256", None)
        if (
            not isinstance(identity, str)
            or hashlib.sha256(_canonical(payload)).hexdigest() != identity
        ):
            return ["export manifest integrity check failed"]
        output = root / str(payload["output_file"])
        resolved_output = output.resolve()
        if (
            output.parent != root
            or output.is_symlink()
            or not resolved_output.is_relative_to(root)
            or not output.is_file()
        ):
            return ["export output file is missing or unsafe"]
        if _sha256_file(output) != payload.get("output_sha256"):
            return ["export output checksum mismatch"]
        return []
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        return ["export manifest is missing or invalid"]

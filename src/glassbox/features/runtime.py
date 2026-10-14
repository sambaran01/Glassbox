"""Runtime adapter composing approved M3 transforms with legacy preprocessing."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any, cast

import numpy as np
import pandas as pd
from scipy import sparse  # type: ignore[import-untyped]


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _matrix_bytes(value: Any) -> int:
    if sparse.issparse(value):
        matrix = sparse.csr_matrix(value)
        return int(matrix.data.nbytes + matrix.indices.nbytes + matrix.indptr.nbytes)
    if isinstance(value, pd.DataFrame):
        return int(value.memory_usage(index=True, deep=True).sum())
    return int(np.asarray(value).nbytes)


def _is_categorical_frame(value: pd.DataFrame) -> bool:
    return any(not pd.api.types.is_numeric_dtype(dtype) for dtype in value.dtypes)


class FeatureEngineeringAdapter:
    """Inference adapter for already-fitted Part 2 and legacy transformers.

    Fitting deliberately occurs in generated ``training.py`` on its exact
    training rows. This adapter only transforms raw input and freezes the
    selected output columns for validation, test, prediction, and replay.
    """

    def __init__(
        self,
        *,
        feature_pipeline: Any,
        legacy_transformer: Any | None,
        legacy_columns: Sequence[str],
        legacy_output_names: Sequence[str],
        retained_features: Sequence[str] | None,
        max_feature_count: int,
        max_matrix_bytes: int,
        cleaning_pipeline: Any | None = None,
    ) -> None:
        if not feature_pipeline.fitted:
            raise ValueError(
                "approved feature pipeline must be fitted on training rows"
            )
        self.feature_pipeline = feature_pipeline
        self.cleaning_pipeline = cleaning_pipeline
        self.legacy_transformer = legacy_transformer
        self.legacy_columns = tuple(legacy_columns)
        self.legacy_output_names = tuple(str(name) for name in legacy_output_names)
        self.engineered_sources = tuple(
            dict.fromkeys(
                source
                for operation in feature_pipeline.spec.operations
                for source in operation.sources
            )
        )
        self.output_names = self.legacy_output_names + tuple(
            feature_pipeline.output_names
        )
        if len(self.output_names) != len(set(self.output_names)):
            raise ValueError("combined preprocessing output names are not unique")
        if not self.output_names:
            raise ValueError("feature engineering produced no model features")
        if len(self.output_names) > max_feature_count:
            raise ValueError(
                f"combined output width {len(self.output_names)} exceeds cap "
                f"{max_feature_count}"
            )
        requested = (
            tuple(retained_features)
            if retained_features is not None
            else self.output_names
        )
        if not requested:
            raise ValueError("explicit feature selection cannot be empty")
        if len(requested) != len(set(requested)):
            raise ValueError("retained output feature names must be unique")
        positions = {name: index for index, name in enumerate(self.output_names)}
        missing = [name for name in requested if name not in positions]
        if missing:
            raise ValueError(
                "approved retained feature outputs were not produced by training-only "
                f"fitting: {missing}"
            )
        self.selected_names = requested
        self.selected_indices = tuple(positions[name] for name in requested)
        self.max_matrix_bytes = max_matrix_bytes
        self.max_feature_count = max_feature_count

    def fit(self, *_args: Any, **_kwargs: Any) -> FeatureEngineeringAdapter:
        """Prevent downstream sklearn helpers from silently refitting state."""
        raise RuntimeError(
            "feature adapter is inference-only; generated training owns fitting"
        )

    def get_feature_names_out(
        self, _input_features: Any = None
    ) -> np.ndarray[Any, Any]:
        return np.asarray(self.selected_names, dtype=object)

    @property
    def feature_lineage(self) -> list[dict[str, Any]]:
        engineered = self.feature_pipeline.lineage
        legacy: list[dict[str, Any]] = []
        for name in self.legacy_output_names:
            legacy.append(
                {
                    "output_name": name,
                    "source_columns": list(self.legacy_columns),
                    "operation_id": "legacy_preprocessing",
                    "transformation": "legacy_preprocessing",
                    "parameters": {},
                    "fitted_state_identity": None,
                    "recommendation_id": None,
                    "source_leakage_warnings": [],
                    "source_excluded": False,
                    "output_dtype": "model_input",
                    "lineage_granularity": "legacy preprocessor output group",
                }
            )
        all_lineage = {item["output_name"]: item for item in [*legacy, *engineered]}
        return [
            all_lineage[name] for name in self.selected_names if name in all_lineage
        ]

    @property
    def state_identity(self) -> str:
        payload = {
            "feature": str(self.feature_pipeline.state_identity),
            "cleaning": (
                None
                if self.cleaning_pipeline is None
                else str(self.cleaning_pipeline.state_identity)
            ),
        }
        return hashlib.sha256(_canonical(payload)).hexdigest()

    def state_document(self) -> dict[str, Any]:
        return cast(dict[str, Any], self.feature_pipeline.state_document())

    def _estimated_output_bytes(self, rows: int) -> int:
        width = len(self.selected_indices)
        legacy_sparse = bool(
            getattr(self.legacy_transformer, "_glassbox_sparse_one_hot", False)
        )
        if not legacy_sparse and not self.feature_pipeline.sparse_output:
            return rows * width * 4
        engineered_entries = sum(
            1
            if operation.type in {"one_hot", "hashing"}
            else len(operation.params.get("parts", []))
            if operation.type == "datetime_parts"
            else 1
            for operation in self.feature_pipeline.spec.operations
        )
        nnz_per_row = min(width, engineered_entries + len(self.legacy_columns))
        return rows * nnz_per_row * 8 + (rows + 1) * 4

    def transform(self, frame: pd.DataFrame) -> Any:
        if self.cleaning_pipeline is not None:
            frame = self.cleaning_pipeline.transform(frame)
        required = set(self.engineered_sources) | set(self.legacy_columns)
        missing = sorted(required - set(frame.columns))
        if missing:
            raise ValueError(f"prediction input is missing required sources: {missing}")
        estimated = self._estimated_output_bytes(len(frame))
        if estimated > self.max_matrix_bytes:
            raise MemoryError(
                f"estimated transformed matrix {estimated} bytes exceeds "
                f"approved limit {self.max_matrix_bytes} bytes"
            )
        blocks: list[Any] = []
        names: list[str] = []
        if self.legacy_transformer is not None:
            legacy = self.legacy_transformer.transform(
                frame.loc[:, self.legacy_columns]
            )
            blocks.append(legacy)
            names.extend(self.legacy_output_names)
        engineered = self.feature_pipeline.transform(
            frame.loc[:, self.engineered_sources]
        )
        blocks.append(engineered)
        names.extend(self.feature_pipeline.output_names)
        if tuple(names) != self.output_names:
            raise RuntimeError("runtime feature output order changed after fitting")
        rows = len(frame)
        widths = [block.shape[1] for block in blocks]
        if sum(widths) > self.max_feature_count:
            raise ValueError("runtime feature width exceeds approved cap")
        has_sparse = any(sparse.issparse(block) for block in blocks)
        if has_sparse:
            dense_frame = next(
                (
                    block
                    for block in blocks
                    if isinstance(block, pd.DataFrame) and _is_categorical_frame(block)
                ),
                None,
            )
            if dense_frame is not None:
                raise ValueError(
                    "sparse transformed output cannot be combined with unencoded "
                    "categorical GBDT features"
                )
            estimated = 0
            for block in blocks:
                if sparse.issparse(block):
                    estimated += _matrix_bytes(block)
                else:
                    estimated += rows * int(block.shape[1]) * 4
            estimated += rows * 4 * len(blocks)
            if estimated > self.max_matrix_bytes:
                raise MemoryError(
                    f"estimated combined sparse feature matrix {estimated} bytes "
                    f"exceeds approved limit {self.max_matrix_bytes} bytes"
                )
            normalized = [
                sparse.csr_matrix(block, dtype=np.float32)
                if not sparse.issparse(block)
                else sparse.csr_matrix(block, dtype=np.float32)
                for block in blocks
            ]
            combined = sparse.hstack(normalized, format="csr", dtype=np.float32)
            return combined[:, self.selected_indices]
        if all(isinstance(block, pd.DataFrame) for block in blocks):
            combined_frame = pd.concat(cast(list[pd.DataFrame], blocks), axis=1)
            combined_frame.columns = names
            if _matrix_bytes(combined_frame) > self.max_matrix_bytes:
                raise MemoryError(
                    "combined dataframe exceeds approved feature memory limit"
                )
            return combined_frame.loc[:, self.selected_names]
        estimated = rows * sum(widths) * 4
        if estimated > self.max_matrix_bytes:
            raise MemoryError(
                f"estimated dense feature matrix {estimated} bytes exceeds "
                f"approved limit {self.max_matrix_bytes} bytes"
            )
        arrays = [
            block.to_numpy(dtype=np.float32)
            if isinstance(block, pd.DataFrame)
            else np.asarray(block, dtype=np.float32)
            for block in blocks
        ]
        combined_array = np.hstack(arrays)
        return combined_array[:, self.selected_indices]


def feature_state_document(
    *,
    approved_config: dict[str, Any] | None,
    approved_identity: str | None,
    adapter: FeatureEngineeringAdapter,
    dataset_fingerprint: str,
    schema_fingerprint: str,
    partition_identity: str,
    training_subset_identity: str,
) -> dict[str, Any]:
    """Build safe, integrity-hashed JSON provenance for the fitted state."""
    payload: dict[str, Any] = {
        "schema_version": 1,
        "execution_status": "generated_training_executed",
        "approved_config": approved_config,
        "approved_config_identity": approved_identity,
        "dataset_fingerprint": dataset_fingerprint,
        "schema_fingerprint": schema_fingerprint,
        "partition_identity": partition_identity,
        "training_subset_identity": training_subset_identity,
        "transformation_state_identity": adapter.state_identity,
        "feature_pipeline_state_identity": adapter.feature_pipeline.state_identity,
        "cleaning_state_identity": (
            None
            if adapter.cleaning_pipeline is None
            else adapter.cleaning_pipeline.state_identity
        ),
        "cleaning_config_identity": (
            None
            if adapter.cleaning_pipeline is None
            else adapter.cleaning_pipeline.config.identity
        ),
        "cleaning_lineage": (
            []
            if adapter.cleaning_pipeline is None
            else [
                {
                    "source_column": policy.column,
                    "output_column": policy.column,
                    "policy": policy.model_dump(mode="json"),
                    "cleaning_state_identity": adapter.cleaning_pipeline.state_identity,
                }
                for policy in adapter.cleaning_pipeline.config.columns
            ]
        ),
        "fitted_state": adapter.state_document(),
        "cleaning_state": (
            None
            if adapter.cleaning_pipeline is None
            else adapter.cleaning_pipeline.state_document()
        ),
        "generated_feature_names": list(adapter.output_names),
        "selected_feature_names": list(adapter.selected_names),
        "feature_lineage": adapter.feature_lineage,
    }
    payload["integrity_sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
    return payload


def verify_feature_state_document(document: dict[str, Any]) -> bool:
    """Check plain-JSON feature state integrity without loading Python objects."""
    payload = dict(document)
    identity = payload.pop("integrity_sha256", None)
    return (
        isinstance(identity, str)
        and hashlib.sha256(_canonical(payload)).hexdigest() == identity
    )

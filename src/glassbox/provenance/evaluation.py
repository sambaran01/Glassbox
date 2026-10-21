"""Versioned prediction evidence contracts and package verification."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Literal

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, model_validator

from glassbox.artifacts.package import verify_manifest
from glassbox.modeling.diagnostics import deterministic_sample_indices
from glassbox.provenance.runtime import evaluation_row_identity

MAX_EVALUATION_ROWS = 20_000
EVALUATION_MANIFEST_NAME = "evaluation-evidence.json"
EVALUATION_PREDICTIONS_PATH = "metadata/evaluation-predictions.parquet"
EVALUATION_ROW_IDENTITY_SCHEME = (
    "sha256(dataset_fingerprint,split_identity,partition,source_row_id)/1"
)
_HASH_PATTERN = r"^[0-9a-f]{64}$"


class EvaluationPredictionArtifact(BaseModel):
    """Integrity and sampling details for a bounded held-out prediction file."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    path: Literal["metadata/evaluation-predictions.parquet"]
    format: Literal["parquet"] = "parquet"
    sha256: str = Field(pattern=_HASH_PATTERN)
    size_bytes: int = Field(gt=0)
    rows: int = Field(gt=0, le=MAX_EVALUATION_ROWS)
    source_partition_rows: int = Field(gt=0)
    coverage: Literal["complete_partition", "deterministic_sample"]
    sampling_method: Literal["glassbox.deterministic_sample_indices/1"]
    sampling_seed: int = Field(ge=0)
    row_identity_scheme: Literal[
        "sha256(dataset_fingerprint,split_identity,partition,source_row_id)/1"
    ]

    @model_validator(mode="after")
    def validate_coverage(self) -> EvaluationPredictionArtifact:
        expected_rows = min(self.source_partition_rows, MAX_EVALUATION_ROWS)
        expected_coverage = (
            "complete_partition"
            if self.source_partition_rows <= MAX_EVALUATION_ROWS
            else "deterministic_sample"
        )
        if self.rows != expected_rows or self.coverage != expected_coverage:
            raise ValueError("prediction coverage does not match the bounded sample")
        return self


class EvaluationEvidenceManifest(BaseModel):
    """Strict, additive manifest for executed held-out prediction evidence."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    status: Literal["available", "unsupported"]
    unsupported_reason: str | None = None
    experiment_id: str = Field(min_length=1, max_length=128)
    model_name: str = Field(min_length=1, max_length=128)
    estimator_class: str | None = Field(default=None, min_length=1, max_length=256)
    metric: str = Field(min_length=1, max_length=64)
    training_run_id: str = Field(min_length=1, max_length=128)
    training_job_id: str | None = Field(default=None, max_length=64)
    task: Literal["binary_classification", "multiclass_classification", "regression"]
    training_mode: Literal["IN_MEMORY", "SAMPLED", "OUT_OF_CORE"]
    dataset_fingerprint: str = Field(pattern=_HASH_PATTERN)
    dataset_sha256: str = Field(pattern=_HASH_PATTERN)
    schema_fingerprint: str = Field(pattern=_HASH_PATTERN)
    approved_plan_identity: str | None = Field(default=None, pattern=_HASH_PATTERN)
    approved_plan_sha256: str | None = Field(default=None, pattern=_HASH_PATTERN)
    model_artifact_path: Literal["model/model.joblib", "model/model.ubj"] | None = None
    model_sha256: str | None = Field(default=None, pattern=_HASH_PATTERN)
    generated_source_sha256: str | None = Field(default=None, pattern=_HASH_PATTERN)
    split_identity: str | None = Field(default=None, pattern=_HASH_PATTERN)
    split_assignments_sha256: str | None = Field(default=None, pattern=_HASH_PATTERN)
    evaluation_partition: Literal["validation"] = "validation"
    class_labels: list[Any] = Field(default_factory=list)
    probability_columns: list[str] = Field(default_factory=list)
    probability_class_labels: list[Any] = Field(default_factory=list)
    predictions: EvaluationPredictionArtifact | None = None
    integrity_sha256: str = Field(pattern=_HASH_PATTERN)

    @model_validator(mode="after")
    def validate_contract(self) -> EvaluationEvidenceManifest:
        if self.dataset_sha256 != self.dataset_fingerprint:
            raise ValueError(
                "dataset_sha256 must bind the registered logical dataset fingerprint"
            )
        if self.status == "unsupported":
            if not self.unsupported_reason or self.predictions is not None:
                raise ValueError(
                    "unsupported evidence requires a reason and no prediction artifact"
                )
            return self

        if self.unsupported_reason is not None:
            raise ValueError("available evidence cannot include an unsupported reason")
        required = (
            self.approved_plan_identity,
            self.approved_plan_sha256,
            self.model_artifact_path,
            self.model_sha256,
            self.generated_source_sha256,
            self.split_identity,
            self.split_assignments_sha256,
            self.predictions,
        )
        if any(value is None for value in required):
            raise ValueError(
                "available evidence is missing a required provenance binding"
            )
        if self.estimator_class is None:
            raise ValueError(
                "available evidence requires the fitted estimator identity"
            )

        if self.task == "regression":
            if (
                self.class_labels
                or self.probability_columns
                or self.probability_class_labels
            ):
                raise ValueError(
                    "regression evidence cannot contain class probabilities"
                )
        else:
            if not self.class_labels:
                raise ValueError(
                    "classification evidence requires ordered class labels"
                )
            if self.task == "binary_classification" and len(self.class_labels) != 2:
                raise ValueError("binary classification evidence requires two labels")
            if self.task == "multiclass_classification" and len(self.class_labels) < 3:
                raise ValueError(
                    "multiclass classification evidence requires at least three labels"
                )
            if len({canonical_json_bytes(label) for label in self.class_labels}) != len(
                self.class_labels
            ):
                raise ValueError("classification labels must be unique")
            if self.probability_columns:
                expected_columns = [
                    f"probability_{index}" for index in range(len(self.class_labels))
                ]
                if (
                    self.probability_columns != expected_columns
                    or self.probability_class_labels != self.class_labels
                ):
                    raise ValueError(
                        "probability columns must match the approved class ordering"
                    )
            elif self.probability_class_labels:
                raise ValueError(
                    "probability class labels require actual probability columns"
                )
        return self


@dataclass(frozen=True)
class EvaluationEvidenceResult:
    """Inspection result that distinguishes unsupported history from failure."""

    status: Literal["available", "unsupported"]
    reason: str | None
    manifest: EvaluationEvidenceManifest | None


class EvaluationEvidenceError(ValueError):
    """Raised when prediction evidence or its package bindings are invalid."""


def canonical_json_bytes(value: Any) -> bytes:
    """Serialize finite JSON values deterministically for content identities."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def package_metadata_sha256(value: Any) -> str:
    """Hash metadata using the exact JSON representation written by build_package."""
    content = (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            default=str,
        )
        + "\n"
    ).encode("utf-8")
    return hashlib.sha256(content).hexdigest()


def create_evaluation_evidence_manifest(
    *,
    experiment_id: str,
    model_name: str,
    estimator_class: str | None = None,
    metric: str,
    training_run_id: str,
    training_job_id: str | None,
    task: Literal["binary_classification", "multiclass_classification", "regression"],
    training_mode: Literal["IN_MEMORY", "SAMPLED", "OUT_OF_CORE"],
    dataset_fingerprint: str,
    schema_fingerprint: str,
    class_labels: list[Any],
    approved_plan_identity: str | None = None,
    approved_plan_sha256: str | None = None,
    model_artifact_path: Literal["model/model.joblib", "model/model.ubj"] | None = None,
    model_path: Path | None = None,
    generated_source_path: Path | None = None,
    split_identity: str | None = None,
    split_assignments_path: Path | None = None,
    predictions_path: Path | None = None,
    unsupported_reason: str | None = None,
) -> EvaluationEvidenceManifest:
    """Build a manifest from artifacts produced by the generated execution."""
    payload: dict[str, Any] = {
        "schema_version": 1,
        "status": "unsupported" if unsupported_reason is not None else "available",
        "unsupported_reason": unsupported_reason,
        "experiment_id": experiment_id,
        "model_name": model_name,
        "estimator_class": estimator_class,
        "metric": metric,
        "training_run_id": training_run_id,
        "training_job_id": training_job_id,
        "task": task,
        "training_mode": training_mode,
        "dataset_fingerprint": dataset_fingerprint,
        "dataset_sha256": dataset_fingerprint,
        "schema_fingerprint": schema_fingerprint,
        "approved_plan_identity": approved_plan_identity,
        "approved_plan_sha256": approved_plan_sha256,
        "model_artifact_path": model_artifact_path,
        "model_sha256": _hash_required_file(model_path),
        "generated_source_sha256": _hash_required_file(generated_source_path),
        "split_identity": split_identity,
        "split_assignments_sha256": _hash_required_file(split_assignments_path),
        "evaluation_partition": "validation",
        "class_labels": class_labels if task != "regression" else [],
        "probability_columns": [],
        "probability_class_labels": [],
        "predictions": None,
    }

    if unsupported_reason is None:
        if predictions_path is None or not predictions_path.is_file():
            raise EvaluationEvidenceError(
                "generated training omitted the evaluation prediction artifact"
            )
        parquet = pq.ParquetFile(predictions_path, pre_buffer=False)
        columns = parquet.schema_arrow.names
        probability_columns = sorted(
            (name for name in columns if name.startswith("probability_")),
            key=lambda name: int(name.removeprefix("probability_")),
        )
        prediction_rows = int(parquet.metadata.num_rows)
        if prediction_rows < 1 or prediction_rows > MAX_EVALUATION_ROWS:
            raise EvaluationEvidenceError(
                "generated evaluation prediction artifact exceeds the row bound"
            )
        schema_metadata = parquet.schema_arrow.metadata or {}
        try:
            source_partition_rows = int(
                schema_metadata[b"glassbox.source_partition_rows"]
            )
            sampling_seed = int(schema_metadata[b"glassbox.sampling_seed"])
            row_identity_scheme = schema_metadata[
                b"glassbox.row_identity_scheme"
            ].decode("ascii")
            probability_class_labels = json.loads(
                schema_metadata[b"glassbox.probability_class_labels"]
            )
        except (KeyError, ValueError) as exc:
            raise EvaluationEvidenceError(
                "generated evaluation artifact omitted sampling metadata"
            ) from exc
        if (
            not isinstance(probability_class_labels, list)
            or row_identity_scheme != EVALUATION_ROW_IDENTITY_SCHEME
            or (not probability_columns and probability_class_labels)
            or (probability_columns and not probability_class_labels)
        ):
            raise EvaluationEvidenceError(
                "generated probability metadata does not match the output"
            )
        payload["probability_columns"] = probability_columns
        payload["probability_class_labels"] = probability_class_labels
        payload["predictions"] = {
            "path": EVALUATION_PREDICTIONS_PATH,
            "format": "parquet",
            "sha256": sha256_file(predictions_path),
            "size_bytes": predictions_path.stat().st_size,
            "rows": prediction_rows,
            "source_partition_rows": source_partition_rows,
            "coverage": (
                "complete_partition"
                if source_partition_rows <= MAX_EVALUATION_ROWS
                else "deterministic_sample"
            ),
            "sampling_method": "glassbox.deterministic_sample_indices/1",
            "sampling_seed": sampling_seed,
            "row_identity_scheme": EVALUATION_ROW_IDENTITY_SCHEME,
        }

    integrity_sha256 = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
    payload["integrity_sha256"] = integrity_sha256
    return EvaluationEvidenceManifest.model_validate(payload)


def verify_evaluation_evidence(
    package_root: str | Path,
    *,
    expected_package_manifest_sha256: str | None = None,
) -> EvaluationEvidenceResult:
    """Verify package integrity, provenance bindings, row identities and values.

    Older packages without this additive component are returned as unsupported;
    their evaluation outputs are never reconstructed from metrics or a seed.
    """
    package_path = Path(package_root)
    if package_path.is_symlink():
        raise EvaluationEvidenceError("package root is invalid")
    root = package_path.resolve(strict=True)
    if not root.is_dir():
        raise EvaluationEvidenceError("package root is invalid")
    package_manifest = root / "manifest.json"
    if expected_package_manifest_sha256 is not None:
        if sha256_file(package_manifest) != expected_package_manifest_sha256:
            raise EvaluationEvidenceError(
                "package manifest differs from the trusted reference"
            )
    failures = verify_manifest(root)
    if failures:
        raise EvaluationEvidenceError(
            "package integrity verification failed: " + ", ".join(failures)
        )

    manifest_path = root / "metadata" / EVALUATION_MANIFEST_NAME
    if not manifest_path.is_file():
        return EvaluationEvidenceResult(
            status="unsupported",
            reason=(
                "Historical package predates evaluation evidence; prediction "
                "provenance is not reconstructed."
            ),
            manifest=None,
        )
    document = _load_strict_json(manifest_path)
    try:
        manifest = EvaluationEvidenceManifest.model_validate(document)
    except ValueError as exc:
        raise EvaluationEvidenceError(
            "evaluation evidence manifest is invalid"
        ) from exc
    unsigned = manifest.model_dump(mode="json")
    recorded_integrity = unsigned.pop("integrity_sha256")
    if hashlib.sha256(canonical_json_bytes(unsigned)).hexdigest() != recorded_integrity:
        raise EvaluationEvidenceError("evaluation evidence manifest checksum mismatch")
    if manifest.status == "unsupported":
        return EvaluationEvidenceResult(
            status="unsupported",
            reason=manifest.unsupported_reason,
            manifest=manifest,
        )

    _verify_bindings(root, manifest)
    return EvaluationEvidenceResult(status="available", reason=None, manifest=manifest)


def _verify_bindings(root: Path, manifest: EvaluationEvidenceManifest) -> None:
    assert manifest.predictions is not None
    assert manifest.approved_plan_identity is not None
    assert manifest.approved_plan_sha256 is not None
    assert manifest.model_artifact_path is not None
    assert manifest.model_sha256 is not None
    assert manifest.generated_source_sha256 is not None
    assert manifest.split_identity is not None
    assert manifest.split_assignments_sha256 is not None

    dataset = _load_strict_json(root / "metadata" / "dataset.json")
    if (
        dataset.get("dataset_hash") != manifest.dataset_fingerprint
        or dataset.get("schema_hash") != manifest.schema_fingerprint
    ):
        raise EvaluationEvidenceError("evaluation evidence dataset binding mismatch")

    plan_path = root / "metadata" / "plan.json"
    if (
        not plan_path.is_file()
        or sha256_file(plan_path) != manifest.approved_plan_sha256
    ):
        raise EvaluationEvidenceError("approved plan artifact binding mismatch")
    plan = _load_strict_json(plan_path)
    configurations = plan.get("resolved_configurations")
    configuration = (
        configurations.get(manifest.model_name)
        if isinstance(configurations, dict)
        else None
    )
    if (
        plan.get("plan_identity") != manifest.approved_plan_identity
        or plan.get("approval_status") != "approved"
        or plan.get("winner") != manifest.model_name
        or not isinstance(configuration, dict)
    ):
        raise EvaluationEvidenceError("approved plan identity mismatch")
    problem = configuration.get("problem")
    if (
        not isinstance(problem, dict)
        or problem.get("task") != manifest.task
        or problem.get("classes") != manifest.class_labels
        or configuration.get("primary_metric") != manifest.metric
    ):
        raise EvaluationEvidenceError("approved plan prediction contract mismatch")

    model_path = _safe_package_file(root, manifest.model_artifact_path)
    if sha256_file(model_path) != manifest.model_sha256:
        raise EvaluationEvidenceError("model artifact binding mismatch")
    model = _load_strict_json(root / "metadata" / "model.json")
    if (
        model.get("task") != manifest.task
        or model.get("training_mode") != manifest.training_mode
        or model.get("name") != manifest.model_name
        or model.get("estimator_class") != manifest.estimator_class
    ):
        raise EvaluationEvidenceError(
            "model task or fitted estimator differs from prediction contract"
        )
    experiment = _load_strict_json(root / "metadata" / "experiment.json")
    metrics = _load_strict_json(root / "metrics.json")
    if (
        experiment.get("experiment_id") != manifest.experiment_id
        or experiment.get("winner") != manifest.model_name
        or manifest.metric not in metrics.get("validation", {})
    ):
        raise EvaluationEvidenceError(
            "evaluation evidence run or metric binding mismatch"
        )

    source_path = root / "source" / "training.py"
    execution = _load_strict_json(root / "metadata" / "execution-provenance.json")
    if (
        not source_path.is_file()
        or sha256_file(source_path) != manifest.generated_source_sha256
        or execution.get("generated_script_sha256") != manifest.generated_source_sha256
        or execution.get("executed_script_sha256") != manifest.generated_source_sha256
        or execution.get("dataset_fingerprint") != manifest.dataset_fingerprint
        or execution.get("schema_fingerprint") != manifest.schema_fingerprint
        or execution.get("training_run_id") != manifest.training_run_id
        or execution.get("training_job_id") != manifest.training_job_id
        or execution.get("plan_identity") != manifest.approved_plan_identity
    ):
        raise EvaluationEvidenceError("generated training provenance binding mismatch")

    split = _load_strict_json(root / "metadata" / "split-provenance.json")
    assignments_path = root / "metadata" / "split-assignments.bin"
    execution_split = execution.get("split")
    if (
        split.get("split_identity") != manifest.split_identity
        or split.get("dataset_fingerprint") != manifest.dataset_fingerprint
        or split.get("schema_fingerprint") != manifest.schema_fingerprint
        or split.get("training_run_id") != manifest.training_run_id
        or split.get("training_job_id") != manifest.training_job_id
        or split.get("plan_identity") != manifest.approved_plan_identity
        or split.get("sha256") != manifest.split_assignments_sha256
        or split.get("row_identity") != "registered_parquet_physical_ordinal"
        or not isinstance(execution_split, dict)
        or execution_split.get("split_identity") != manifest.split_identity
        or execution_split.get("sha256") != manifest.split_assignments_sha256
        or not assignments_path.is_file()
        or sha256_file(assignments_path) != manifest.split_assignments_sha256
    ):
        raise EvaluationEvidenceError("held-out split binding mismatch")

    prediction_path = _safe_package_file(root, manifest.predictions.path)
    if (
        prediction_path.stat().st_size != manifest.predictions.size_bytes
        or sha256_file(prediction_path) != manifest.predictions.sha256
    ):
        raise EvaluationEvidenceError("prediction artifact binding mismatch")
    _verify_prediction_rows(
        prediction_path,
        assignments_path,
        int(split.get("row_count", -1)),
        manifest,
    )


def _verify_prediction_rows(
    prediction_path: Path,
    assignments_path: Path,
    expected_source_rows: int,
    manifest: EvaluationEvidenceManifest,
) -> None:
    artifact = manifest.predictions
    assert artifact is not None
    try:
        table = pq.read_table(prediction_path)
    except (OSError, pa.ArrowException) as exc:
        raise EvaluationEvidenceError(
            "prediction Parquet artifact is corrupt or unreadable"
        ) from exc
    expected_columns = [
        "evaluation_position",
        "evaluation_row_id",
        "source_row_id",
        "actual",
        "predicted",
        *manifest.probability_columns,
    ]
    if table.column_names != expected_columns or table.num_rows != artifact.rows:
        raise EvaluationEvidenceError(
            "prediction artifact schema or row count mismatch"
        )
    columns = {name: table[name].to_pylist() for name in table.column_names}
    schema_metadata = table.schema.metadata or {}
    try:
        source_partition_rows = int(schema_metadata[b"glassbox.source_partition_rows"])
        sampling_seed = int(schema_metadata[b"glassbox.sampling_seed"])
        row_identity_scheme = schema_metadata[b"glassbox.row_identity_scheme"].decode(
            "ascii"
        )
        probability_class_labels = json.loads(
            schema_metadata[b"glassbox.probability_class_labels"]
        )
    except (KeyError, ValueError, UnicodeError) as exc:
        raise EvaluationEvidenceError(
            "prediction artifact metadata is unavailable"
        ) from exc
    if probability_class_labels != manifest.probability_class_labels:
        raise EvaluationEvidenceError("prediction probability class ordering mismatch")
    if (
        source_partition_rows != artifact.source_partition_rows
        or sampling_seed != artifact.sampling_seed
        or row_identity_scheme != artifact.row_identity_scheme
    ):
        raise EvaluationEvidenceError("prediction sampling metadata binding mismatch")
    positions = columns["evaluation_position"]
    if any(
        type(value) is not int or value < 0 or value >= artifact.source_partition_rows
        for value in positions
    ) or len(set(positions)) != len(positions):
        raise EvaluationEvidenceError("evaluation positions are invalid")
    expected_positions = deterministic_sample_indices(
        artifact.source_partition_rows,
        maximum=MAX_EVALUATION_ROWS,
        seed=artifact.sampling_seed,
    ).tolist()
    if positions != expected_positions:
        raise EvaluationEvidenceError("prediction sample is not deterministic")

    source_row_ids = columns["source_row_id"]
    if any(type(value) is not int or value < 0 for value in source_row_ids) or len(
        set(source_row_ids)
    ) != len(source_row_ids):
        raise EvaluationEvidenceError("source row identities are invalid")
    _verify_validation_assignments(
        assignments_path,
        positions,
        source_row_ids,
        expected_rows=expected_source_rows,
        expected_validation_rows=artifact.source_partition_rows,
    )

    evaluation_row_ids = columns["evaluation_row_id"]
    expected_ids = [
        evaluation_row_identity(
            manifest.dataset_fingerprint,
            manifest.split_identity or "",
            manifest.evaluation_partition,
            source_row_id,
        )
        for source_row_id in source_row_ids
    ]
    if evaluation_row_ids != expected_ids:
        raise EvaluationEvidenceError("evaluation row identities are invalid")

    actual = columns["actual"]
    predicted = columns["predicted"]
    if any(value is None for value in actual + predicted):
        raise EvaluationEvidenceError("predictions cannot contain null values")
    if manifest.task == "regression":
        for column in ("actual", "predicted"):
            if not pa.types.is_integer(table[column].type) and not pa.types.is_floating(
                table[column].type
            ):
                raise EvaluationEvidenceError("regression predictions must be numeric")
            if not np.all(np.isfinite(np.asarray(columns[column], dtype=np.float64))):
                raise EvaluationEvidenceError("regression predictions must be finite")
    else:
        allowed = {canonical_json_bytes(label) for label in manifest.class_labels}
        if any(
            canonical_json_bytes(value) not in allowed for value in actual + predicted
        ):
            raise EvaluationEvidenceError("classification prediction label is invalid")

    if manifest.probability_columns:
        try:
            probabilities = np.column_stack(
                [
                    np.asarray(columns[name], dtype=np.float64)
                    for name in manifest.probability_columns
                ]
            )
        except (TypeError, ValueError) as exc:
            raise EvaluationEvidenceError(
                "class probabilities must be numeric"
            ) from exc
        if (
            not np.all(np.isfinite(probabilities))
            or np.any(probabilities < 0.0)
            or np.any(probabilities > 1.0)
            or not np.allclose(probabilities.sum(axis=1), 1.0, rtol=0.0, atol=1e-6)
        ):
            raise EvaluationEvidenceError("class probabilities are invalid")


def _verify_validation_assignments(
    path: Path,
    positions: list[int],
    source_row_ids: list[int],
    *,
    expected_rows: int,
    expected_validation_rows: int,
) -> None:
    if path.is_symlink() or path.stat().st_size < 16:
        raise EvaluationEvidenceError("split assignment artifact is invalid")
    wanted_positions = set(positions)
    expected_source_rows: dict[int, int] = {}
    try:
        with path.open("rb") as stream:
            header = stream.read(16)
            if len(header) != 16 or header[:8] != b"GBXSPLT1":
                raise EvaluationEvidenceError("split assignment header is invalid")
            row_count = int.from_bytes(header[8:], "big")
            if row_count != expected_rows or row_count != path.stat().st_size - 16:
                raise EvaluationEvidenceError("split assignment length is invalid")
            physical_row = 0
            validation_position = 0
            remaining = row_count
            while remaining:
                block = stream.read(min(1024 * 1024, remaining))
                if not block:
                    raise EvaluationEvidenceError(
                        "split assignment artifact is truncated"
                    )
                for offset, assignment in enumerate(block):
                    if assignment > 5:
                        raise EvaluationEvidenceError(
                            "split assignment artifact contains invalid codes"
                        )
                    if assignment == 2:
                        if validation_position in wanted_positions:
                            expected_source_rows[validation_position] = (
                                physical_row + offset
                            )
                        validation_position += 1
                physical_row += len(block)
                remaining -= len(block)
            if stream.read(1):
                raise EvaluationEvidenceError(
                    "split assignment artifact contains trailing bytes"
                )
    except OSError as exc:
        raise EvaluationEvidenceError(
            "split assignment artifact is unreadable"
        ) from exc
    if validation_position != expected_validation_rows:
        raise EvaluationEvidenceError(
            "prediction source rows are not held out for validation or their "
            "evaluation positions do not match the split"
        )
    expected_source_ids = [expected_source_rows.get(position) for position in positions]
    if expected_source_ids != source_row_ids:
        raise EvaluationEvidenceError(
            "prediction source rows are not held out for validation or their "
            "evaluation positions do not match the split"
        )


def _safe_package_file(root: Path, relative_path: str) -> Path:
    relative = PurePosixPath(relative_path)
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or relative.as_posix() != relative_path
    ):
        raise EvaluationEvidenceError("package artifact path is invalid")
    candidate = root.joinpath(*relative.parts)
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise EvaluationEvidenceError("package artifact is unavailable") from exc
    if (
        candidate.is_symlink()
        or not resolved.is_relative_to(root)
        or not resolved.is_file()
    ):
        raise EvaluationEvidenceError("package artifact path is unsafe")
    return resolved


def _load_strict_json(path: Path) -> dict[str, Any]:
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 32 * 1024 * 1024
    ):
        raise EvaluationEvidenceError("required evidence metadata is unavailable")

    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise EvaluationEvidenceError("evidence JSON contains duplicate keys")
            result[key] = value
        return result

    try:
        document = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=lambda value: (_ for _ in ()).throw(
                EvaluationEvidenceError(f"non-finite JSON value: {value}")
            ),
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvaluationEvidenceError("evidence JSON is invalid") from exc
    if not isinstance(document, dict):
        raise EvaluationEvidenceError("evidence JSON must be an object")
    return document


def _hash_required_file(path: Path | None) -> str | None:
    if path is None:
        return None
    if path.is_symlink() or not path.is_file():
        raise EvaluationEvidenceError(
            f"required generated artifact is missing: {path.name}"
        )
    return sha256_file(path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()

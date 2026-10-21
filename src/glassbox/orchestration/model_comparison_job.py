"""Worker entry point for immutable, verified model-comparison reports."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from glassbox.core.settings import Settings
from glassbox.core.staging import publish_file_no_replace
from glassbox.reporting.failure_analysis import FailureAnalysisReport
from glassbox.reporting.model_comparison import (
    ModelComparisonConfig,
    compare_verified_models,
)


class ModelComparisonJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    baseline_experiment_id: str = Field(pattern=r"^EXP-\d{4}-\d{5}$")
    candidate_experiment_id: str = Field(pattern=r"^EXP-\d{4}-\d{5}$")
    baseline_training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    candidate_training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    baseline_package_path: str
    candidate_package_path: str
    baseline_dataset_path: str
    candidate_dataset_path: str
    expected_baseline_package_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_candidate_package_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    comparison_config: ModelComparisonConfig
    baseline_failure_report_path: str | None = None
    baseline_failure_report_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    candidate_failure_report_path: str | None = None
    candidate_failure_report_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    report_path: str
    row_index_path: str


def _owned_path(value: str, home: Path, label: str, *, file: bool) -> Path:
    candidate = Path(value)
    try:
        root = home.resolve(strict=True)
        absolute = candidate.absolute()
        relative = absolute.relative_to(root)
        current = root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError(f"{label} cannot traverse a symlink")
        resolved = candidate.resolve(strict=True)
    except (OSError, ValueError) as exc:
        raise ValueError(f"{label} is unavailable under GLASSBOX_HOME") from exc
    if not resolved.is_relative_to(root):
        raise ValueError(f"{label} is unavailable under GLASSBOX_HOME")
    if file and not resolved.is_file() or not file and not resolved.is_dir():
        raise ValueError(f"{label} is unavailable under GLASSBOX_HOME")
    return resolved


def _failure_report(
    path_value: str | None,
    expected_sha256: str | None,
    home: Path,
    label: str,
) -> FailureAnalysisReport | None:
    if path_value is None or expected_sha256 is None:
        if path_value is not None or expected_sha256 is not None:
            raise ValueError(f"{label} report path and digest must be paired")
        return None
    path = _owned_path(path_value, home, label, file=True)
    content = path.read_bytes()
    if len(content) > 4 * 1024 * 1024:
        raise ValueError(f"{label} report exceeds the size limit")
    if hashlib.sha256(content).hexdigest() != expected_sha256:
        raise ValueError(f"{label} report artifact digest mismatch")
    report = FailureAnalysisReport.model_validate_json(content)
    if not report.verify_hash():
        raise ValueError(f"{label} report content hash mismatch")
    return report


def run_request(request_path: Path) -> dict[str, Any]:
    settings = Settings()
    home = settings.home.expanduser().resolve(strict=True)
    request_file = _owned_path(str(request_path), home, "comparison request", file=True)
    if request_file.stat().st_size > 1024 * 1024:
        raise ValueError("model comparison request exceeds the size limit")
    request = ModelComparisonJobRequest.model_validate_json(request_file.read_bytes())
    if request.baseline_training_job_id == request.candidate_training_job_id:
        raise ValueError("baseline and candidate training jobs must differ")
    baseline_package = _owned_path(
        request.baseline_package_path, home, "baseline package", file=False
    )
    candidate_package = _owned_path(
        request.candidate_package_path, home, "candidate package", file=False
    )
    baseline_dataset = _owned_path(
        request.baseline_dataset_path, home, "baseline registered dataset", file=True
    )
    candidate_dataset = _owned_path(
        request.candidate_dataset_path,
        home,
        "candidate registered dataset",
        file=True,
    )
    output = Path(request.report_path).absolute()
    row_index = Path(request.row_index_path).absolute()
    if (
        output.parent.resolve(strict=True) != request_file.parent
        or output.exists()
        or output.is_symlink()
        or row_index.parent.resolve(strict=True) != request_file.parent
        or row_index.exists()
        or row_index.is_symlink()
    ):
        raise ValueError("model comparison output path is invalid or already exists")
    baseline_report = _failure_report(
        request.baseline_failure_report_path,
        request.baseline_failure_report_sha256,
        home,
        "baseline F1-B",
    )
    candidate_report = _failure_report(
        request.candidate_failure_report_path,
        request.candidate_failure_report_sha256,
        home,
        "candidate F1-B",
    )
    report = compare_verified_models(
        baseline_package,
        candidate_package,
        baseline_dataset,
        candidate_dataset,
        request.comparison_config,
        expected_baseline_package_manifest_sha256=(
            request.expected_baseline_package_manifest_sha256
        ),
        expected_candidate_package_manifest_sha256=(
            request.expected_candidate_package_manifest_sha256
        ),
        baseline_failure_report=baseline_report,
        candidate_failure_report=candidate_report,
        row_index_path=row_index,
    )
    if (
        report.baseline.experiment_id != request.baseline_experiment_id
        or report.candidate.experiment_id != request.candidate_experiment_id
        or report.baseline.training_job_id != request.baseline_training_job_id
        or report.candidate.training_job_id != request.candidate_training_job_id
    ):
        raise ValueError("comparison evidence does not match selected training jobs")
    content = report.canonical_bytes() + b"\n"
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=request_file.parent,
            prefix=".model-comparison-",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary_name = stream.name
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        publish_file_no_replace(temporary_name, output)
        Path(temporary_name).unlink(missing_ok=True)
        temporary_name = None
    finally:
        if temporary_name is not None:
            Path(temporary_name).unlink(missing_ok=True)
    return {
        "baseline_experiment_id": request.baseline_experiment_id,
        "candidate_experiment_id": request.candidate_experiment_id,
        "baseline_training_job_id": request.baseline_training_job_id,
        "candidate_training_job_id": request.candidate_training_job_id,
        "report_sha256": hashlib.sha256(content).hexdigest(),
        "report_hash": report.report_sha256,
        "compatibility_outcome": report.compatibility.outcome,
        "alignment_sha256": report.alignment_sha256,
        "row_index_sha256": report.row_index_sha256,
        "row_index_path": str(row_index) if report.row_index_sha256 else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        result = run_request(arguments.request)
    except Exception as exc:
        print(f"Model comparison failed: {exc}", file=sys.stderr, flush=True)
        return 2
    print(json.dumps(result, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

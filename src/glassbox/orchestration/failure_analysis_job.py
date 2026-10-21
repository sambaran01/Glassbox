"""Isolated worker entry point for a queued, read-only Failure Lab analysis."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from glassbox.core.settings import Settings
from glassbox.core.staging import publish_file_no_replace
from glassbox.provenance.evaluation import verify_evaluation_evidence
from glassbox.reporting.failure_analysis import (
    FailureAnalysisConfig,
    analyze_model_failures,
)


class FailureAnalysisJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    experiment_id: str = Field(pattern=r"^EXP-\d{4}-\d{5}$")
    training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    package_path: str
    dataset_path: str
    expected_package_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    analysis_config: FailureAnalysisConfig
    report_path: str


def _owned_file(value: str, home: Path, label: str) -> Path:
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
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise ValueError(f"{label} is unavailable under GLASSBOX_HOME")
    return resolved


def run_request(request_path: Path) -> dict[str, str]:
    settings = Settings()
    home = settings.home.expanduser().resolve(strict=True)
    request_file = _owned_file(str(request_path), home, "failure analysis request")
    if request_file.stat().st_size > 1024 * 1024:
        raise ValueError("failure analysis request exceeds the size limit")
    request = FailureAnalysisJobRequest.model_validate_json(request_file.read_bytes())
    package = request.package_path
    dataset = request.dataset_path
    package_root = Path(package).resolve(strict=True)
    dataset_file = _owned_file(dataset, home, "registered dataset")
    if not package_root.is_relative_to(home) or package_root.is_symlink():
        raise ValueError("model package is not owned by GLASSBOX_HOME")
    report_path = Path(request.report_path).absolute()
    if (
        report_path.parent.resolve(strict=True) != request_file.parent
        or report_path.exists()
        or report_path.is_symlink()
    ):
        raise ValueError("failure analysis output path is invalid or already exists")

    report = analyze_model_failures(
        package_root,
        dataset_file,
        request.analysis_config,
        expected_package_manifest_sha256=(request.expected_package_manifest_sha256),
    )
    evidence = verify_evaluation_evidence(
        package_root,
        expected_package_manifest_sha256=(request.expected_package_manifest_sha256),
    )
    manifest = evidence.manifest
    if (
        evidence.status != "available"
        or manifest is None
        or manifest.experiment_id != request.experiment_id
        or manifest.training_job_id != request.training_job_id
        or report.evidence_identity.experiment_id != request.experiment_id
    ):
        raise ValueError("analysis evidence does not match the selected training job")
    content = report.canonical_bytes() + b"\n"
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=request_file.parent,
            prefix=".failure-analysis-",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary_name = stream.name
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        publish_file_no_replace(temporary_name, report_path)
        temporary_name = None
    finally:
        if temporary_name is not None:
            Path(temporary_name).unlink(missing_ok=True)
    return {
        "experiment_id": request.experiment_id,
        "training_job_id": request.training_job_id,
        "report_sha256": hashlib.sha256(content).hexdigest(),
        "report_hash": report.report_hash,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        result = run_request(arguments.request)
    except Exception as exc:
        print(f"Failure analysis failed: {exc}", file=sys.stderr, flush=True)
        return 2
    print(json.dumps(result, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

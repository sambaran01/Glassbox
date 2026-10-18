"""Atomic, job-scoped leakage evidence publication and verification."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from glassbox.core.staging import rename_staged_directory
from glassbox.leakage.models import canonical_bytes
from glassbox.leakage.scan_models import LeakageScanResult

_FILES = ("scan.json", "provenance.json")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def scan_artifact_path(home: Path, job_id: str) -> Path:
    if len(job_id) != 32 or any(char not in "0123456789abcdef" for char in job_id):
        raise ValueError("scan job identity must be lowercase UUID hex")
    root = home.resolve() / "leakage"
    if root.is_symlink():
        raise ValueError("scan artifact directory cannot be a symlink")
    return root / job_id


def verify_scan_artifact(
    home: Path,
    job_id: str,
    *,
    expected_project_id: str | None = None,
    expected_dataset_fingerprint: str | None = None,
    expected_manifest_sha256: str | None = None,
) -> tuple[LeakageScanResult, dict[str, Any]]:
    root = scan_artifact_path(home, job_id)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("scan artifact is unavailable")
    if {item.name for item in root.iterdir()} != {*_FILES, "manifest.json"}:
        raise ValueError("scan artifact files differ from manifest layout")
    if any((root / name).is_symlink() for name in (*_FILES, "manifest.json")):
        raise ValueError("scan artifact contains a symlink")
    manifest_path = root / "manifest.json"
    if (
        expected_manifest_sha256 is not None
        and _sha256(manifest_path) != expected_manifest_sha256
    ):
        raise ValueError("scan artifact manifest checksum mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or manifest.get("job_id") != job_id:
        raise ValueError("scan artifact identity is invalid")
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != set(_FILES):
        raise ValueError("scan artifact manifest is invalid")
    for name in _FILES:
        info = files[name]
        path = root / name
        if (
            not isinstance(info, dict)
            or path.stat().st_size != info.get("size_bytes")
            or _sha256(path) != info.get("sha256")
        ):
            raise ValueError("scan artifact checksum mismatch")
    scan = LeakageScanResult.model_validate_json((root / "scan.json").read_bytes())
    provenance = json.loads((root / "provenance.json").read_text(encoding="utf-8"))
    if (
        provenance.get("schema_version") != 1
        or provenance.get("job_id") != job_id
        or provenance.get("dataset_fingerprint") != scan.dataset_fingerprint
        or provenance.get("schema_fingerprint") != scan.schema_fingerprint
        or provenance.get("target") != scan.target
        or provenance.get("task") != scan.task
        or provenance.get("split_identity") != scan.split_identity
    ):
        raise ValueError("scan artifact provenance mismatch")
    if (
        expected_project_id is not None
        and provenance.get("project_id") != expected_project_id
    ):
        raise ValueError("scan artifact belongs to another project")
    if (
        expected_dataset_fingerprint is not None
        and scan.dataset_fingerprint != expected_dataset_fingerprint
    ):
        raise ValueError("scan artifact belongs to another dataset")
    return scan, provenance


def publish_scan_artifact(
    home: Path,
    job_id: str,
    *,
    project_id: str,
    scan: LeakageScanResult,
    request_identity: str,
    plan_identity: str | None,
    execution_provenance: dict[str, object] | None = None,
) -> Path:
    destination = scan_artifact_path(home, job_id)
    if destination.exists():
        _, provenance = verify_scan_artifact(
            home,
            job_id,
            expected_project_id=project_id,
            expected_dataset_fingerprint=scan.dataset_fingerprint,
        )
        if provenance.get("request_identity") != request_identity:
            raise ValueError("existing scan artifact conflicts with this execution")
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(
        tempfile.mkdtemp(prefix=f".glassbox-leakage-{job_id}-", dir=destination.parent)
    )
    try:
        provenance = {
            "schema_version": 1,
            "job_id": job_id,
            "project_id": project_id,
            "dataset_fingerprint": scan.dataset_fingerprint,
            "schema_fingerprint": scan.schema_fingerprint,
            "target": scan.target,
            "task": scan.task,
            "split_identity": scan.split_identity,
            "plan_identity": plan_identity,
            "request_identity": request_identity,
            "scanner_version": 1,
            "detector_versions": {
                item.detector: item.detector_version for item in scan.coverage
            },
            "limits": scan.limits.model_dump(mode="json"),
            "execution_evidence": execution_provenance
            or {
                "status": "unsupported",
                "training_job_id": None,
                "reason": "no training execution was selected for this scan",
            },
        }
        (stage / "scan.json").write_bytes(canonical_bytes(scan.model_dump(mode="json")))
        (stage / "provenance.json").write_bytes(canonical_bytes(provenance))
        manifest = {
            "schema_version": 1,
            "job_id": job_id,
            "files": {
                name: {
                    "size_bytes": (stage / name).stat().st_size,
                    "sha256": _sha256(stage / name),
                }
                for name in _FILES
            },
        }
        (stage / "manifest.json").write_bytes(canonical_bytes(manifest))
        try:
            rename_staged_directory(stage, destination)
        except FileExistsError:
            _, published = verify_scan_artifact(
                home,
                job_id,
                expected_project_id=project_id,
                expected_dataset_fingerprint=scan.dataset_fingerprint,
            )
            if published.get("request_identity") != request_identity:
                raise ValueError("concurrent scan publication conflicts") from None
        verify_scan_artifact(home, job_id, expected_project_id=project_id)
        return destination
    finally:
        if stage.exists():
            shutil.rmtree(stage)

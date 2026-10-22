"""Safe, job-scoped access to persisted Glassbox artifacts."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from glassbox.artifacts.package import verify_manifest
from glassbox.orchestration.jobs import Job, JobStatus
from glassbox.plans.schema import load_plan, validate_approved_plan

_PACKAGE_FILES: tuple[tuple[str, str, str, str], ...] = (
    ("training-script", "Generated training.py", "source/training.py", "text/x-python"),
    (
        "configuration",
        "Experiment configuration",
        "config/config.json",
        "application/json",
    ),
    ("metrics", "Training metrics", "metrics.json", "application/json"),
    (
        "preprocessing",
        "Preprocessing metadata",
        "metadata/features.json",
        "application/json",
    ),
    (
        "decision-ledger",
        "Decision Ledger export",
        "metadata/ledger.json",
        "application/json",
    ),
    (
        "diagnostics",
        "Model diagnostics report",
        "metadata/diagnostics.json",
        "application/json",
    ),
    (
        "feature-importance",
        "Full feature importance report",
        "metadata/feature-importance.json",
        "application/json",
    ),
)
_MAX_PACKAGE_BYTES = 2 * 1024**3


class ArtifactAccessError(Exception):
    """An artifact is unavailable or does not satisfy its integrity contract."""

    def __init__(self, code: str, message: str, status_code: int = 404) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class JobArtifact:
    """A file selected by a fixed artifact identifier, never by a path."""

    artifact_id: str
    label: str
    filename: str
    media_type: str
    path: Path | None
    size_bytes: int
    identity_sha256: str | None = None
    package_root: Path | None = None
    available: bool = True
    unavailable_message: str | None = None

    def document(self, job_id: str) -> dict[str, object]:
        return {
            "id": self.artifact_id,
            "label": self.label,
            "filename": self.filename,
            "content_type": self.media_type,
            "size_bytes": self.size_bytes,
            "identity_sha256": self.identity_sha256,
            "available": self.available,
            "unavailable_message": self.unavailable_message,
            "download_url": f"/api/v1/jobs/{job_id}/artifacts/{self.artifact_id}",
        }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _owned_path(value: object, home: Path, label: str) -> Path:
    if not isinstance(value, str):
        raise ArtifactAccessError("artifact_unavailable", f"{label} is unavailable.")
    candidate = Path(value).expanduser()
    try:
        root = home.resolve(strict=True)
        absolute = candidate.absolute()
        relative = absolute.relative_to(root)
        if any(part in {".", ".."} for part in relative.parts):
            raise ValueError("unsafe artifact path")
        current = root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError("artifact path traverses a symlink")
        resolved = candidate.resolve(strict=True)
    except ValueError as exc:
        raise ArtifactAccessError(
            "artifact_unavailable", f"{label} is unavailable."
        ) from exc
    except OSError as exc:
        raise ArtifactAccessError(
            "artifact_unavailable", f"{label} is unavailable."
        ) from exc
    if not resolved.is_relative_to(root):
        raise ArtifactAccessError("artifact_unavailable", f"{label} is unavailable.")
    return resolved


def _owned_file(value: object, home: Path, label: str) -> Path:
    path = _owned_path(value, home, label)
    if not path.is_file():
        raise ArtifactAccessError("artifact_unavailable", f"{label} is unavailable.")
    return path


def _training_package(job: Job, home: Path) -> tuple[Path, dict[str, Any]]:
    if job.status is not JobStatus.SUCCEEDED or job.result is None:
        raise ArtifactAccessError(
            "artifact_unavailable", "Job artifacts are unavailable.", 409
        )
    raw = job.result.get("package_path")
    if not isinstance(raw, str):
        raise ArtifactAccessError(
            "artifact_unavailable", "Model package is unavailable."
        )
    package = _owned_path(raw, home, "Model package")
    if not package.is_dir():
        raise ArtifactAccessError(
            "artifact_unavailable", "Model package is unavailable."
        )
    if verify_manifest(package):
        raise ArtifactAccessError(
            "package_integrity_failure",
            "The model package failed manifest verification.",
            409,
        )
    manifest_path = package / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise ArtifactAccessError(
            "package_integrity_failure",
            "The model package manifest is unavailable.",
            409,
        ) from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
        raise ArtifactAccessError(
            "package_integrity_failure", "The model package manifest is invalid.", 409
        )
    return package, manifest


def list_job_artifacts(job: Job, home: Path) -> list[JobArtifact]:
    """Return only fixed, known artifacts owned by the selected completed job."""
    if job.status is not JobStatus.SUCCEEDED or job.result is None:
        raise ArtifactAccessError(
            "artifact_unavailable", "Job artifacts are unavailable.", 409
        )

    if job.kind == "training":
        package, manifest = _training_package(job, home)
        files = manifest["files"]
        assert isinstance(files, dict)
        artifacts: list[JobArtifact] = []
        for artifact_id, label, relative, media_type in _PACKAGE_FILES:
            detail = files.get(relative)
            path = package.joinpath(*PurePosixPath(relative).parts)
            if not isinstance(detail, dict) or not path.is_file():
                continue
            sha = detail.get("sha256")
            size = detail.get("size_bytes")
            if isinstance(sha, str) and type(size) is int:
                artifacts.append(
                    JobArtifact(
                        artifact_id,
                        label,
                        PurePosixPath(relative).name,
                        media_type,
                        path,
                        size,
                        sha,
                    )
                )
        manifest_path = package / "manifest.json"
        manifest_size = manifest_path.stat().st_size
        manifest_sha = _sha256(manifest_path)
        artifacts.extend(
            [
                JobArtifact(
                    "manifest",
                    "Package manifest",
                    "manifest.json",
                    "application/json",
                    manifest_path,
                    manifest_size,
                    manifest_sha,
                ),
                JobArtifact(
                    "model-package",
                    "Portable model package (ZIP)",
                    "glassbox-model-package.zip",
                    "application/zip",
                    None,
                    sum(
                        int(detail["size_bytes"])
                        for detail in files.values()
                        if isinstance(detail, dict)
                        and type(detail.get("size_bytes")) is int
                    )
                    + manifest_size,
                    manifest_sha,
                    package,
                ),
            ]
        )
        plan_path_value = job.payload.get("plan_path")
        if isinstance(plan_path_value, str):
            try:
                plan_path = _owned_file(plan_path_value, home, "Approved plan")
                plan = load_plan(plan_path)
                validate_approved_plan(plan)
                artifacts.append(
                    JobArtifact(
                        "approved-plan",
                        "Approved plan",
                        "plan.yaml",
                        "application/yaml",
                        plan_path,
                        plan_path.stat().st_size,
                        _sha256(plan_path),
                    )
                )
            except (ArtifactAccessError, OSError, ValueError):
                artifacts.append(
                    JobArtifact(
                        "approved-plan",
                        "Approved plan",
                        "plan.yaml",
                        "application/yaml",
                        None,
                        0,
                        available=False,
                        unavailable_message=(
                            "The original approved plan is missing or its "
                            "approval is stale."
                        ),
                    )
                )
        return artifacts

    fields: dict[str, tuple[str, str, str]] = {
        "eda": ("evidence_path", "EDA report", "application/json"),
        "verification": (
            "verification_report",
            "Package verification report",
            "application/json",
        ),
        "prediction": (
            "prediction_path",
            "Raw-input prediction output",
            "text/csv; charset=utf-8",
        ),
    }
    selected = fields.get(job.kind)
    if selected is None:
        return []
    field, label, media_type = selected
    path = _owned_file(job.result.get(field), home, label)
    if path.stat().st_size > _MAX_PACKAGE_BYTES:
        raise ArtifactAccessError(
            "artifact_too_large", "Artifact exceeds the download limit.", 413
        )
    artifact_id = {
        "eda": "eda-report",
        "verification": "verification-report",
        "prediction": "predictions",
    }[job.kind]
    return [
        JobArtifact(
            artifact_id, label, path.name, media_type, path, path.stat().st_size
        )
    ]


def get_job_artifact(job: Job, home: Path, artifact_id: str) -> JobArtifact:
    for artifact in list_job_artifacts(job, home):
        if artifact.artifact_id == artifact_id:
            if not artifact.available:
                raise ArtifactAccessError(
                    "artifact_unavailable",
                    artifact.unavailable_message or "Artifact is unavailable.",
                    409,
                )
            return artifact
    raise ArtifactAccessError("artifact_not_found", "Artifact was not found.")


def create_package_archive(
    package: Path,
    home: Path,
    *,
    trust_document: dict[str, object] | None = None,
) -> Path:
    """Package verified bytes plus optional external trust history."""
    if verify_manifest(package):
        raise ArtifactAccessError(
            "package_integrity_failure",
            "The model package failed manifest verification.",
            409,
        )
    manifest_path = package / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest["files"]
        entries = sorted(str(name) for name in files)
        expected_size = manifest_path.stat().st_size + sum(
            int(files[name]["size_bytes"]) for name in entries
        )
    except (
        OSError,
        UnicodeError,
        ValueError,
        KeyError,
        TypeError,
        json.JSONDecodeError,
    ) as exc:
        raise ArtifactAccessError(
            "package_integrity_failure", "The model package manifest is invalid.", 409
        ) from exc
    if expected_size > _MAX_PACKAGE_BYTES:
        raise ArtifactAccessError(
            "artifact_too_large", "Model package exceeds the download limit.", 413
        )

    temporary_root = home / "tmp"
    temporary_root.mkdir(parents=True, exist_ok=True)
    try:
        resolved_home = home.resolve(strict=True)
        resolved_tmp = temporary_root.resolve(strict=True)
        if temporary_root.is_symlink() or not resolved_tmp.is_relative_to(
            resolved_home
        ):
            raise OSError("temporary directory is not owned")
        with tempfile.NamedTemporaryFile(
            mode="wb",
            suffix=".zip",
            prefix=f"glassbox-{uuid4().hex}-",
            dir=resolved_tmp,
            delete=False,
        ) as handle:
            archive_path = Path(handle.name)
        with zipfile.ZipFile(
            archive_path, mode="w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            for name in [*entries, "manifest.json"]:
                relative = PurePosixPath(name)
                if (
                    relative.is_absolute()
                    or "\\" in name
                    or any(part in {"", ".", ".."} for part in relative.parts)
                    or relative.as_posix() != name
                ):
                    raise ArtifactAccessError(
                        "package_integrity_failure",
                        "The model package contains an unsafe path.",
                        409,
                    )
                path = package.joinpath(*relative.parts)
                resolved = path.resolve(strict=True)
                if not resolved.is_relative_to(package.resolve()) or path.is_symlink():
                    raise ArtifactAccessError(
                        "package_integrity_failure",
                        "The model package contains an unsafe path.",
                        409,
                    )
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                with path.open("rb") as source, archive.open(info, "w") as destination:
                    shutil.copyfileobj(source, destination, length=1024 * 1024)
            if trust_document is not None:
                trust_bytes = json.dumps(
                    trust_document,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
                info = zipfile.ZipInfo(
                    "glassbox-artifact-trust.json",
                    date_time=(1980, 1, 1, 0, 0, 0),
                )
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, trust_bytes)
        return archive_path
    except Exception:
        if "archive_path" in locals():
            archive_path.unlink(missing_ok=True)
        raise

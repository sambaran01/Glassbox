"""Assemble portable experiment packages and verify their file manifests."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
from importlib import metadata
from pathlib import Path, PurePosixPath
from typing import Any

from glassbox.artifacts.generator import _template
from glassbox.core.errors import DataError
from glassbox.core.staging import create_staging_directory, remove_staging_metadata

_BASE_REQUIREMENTS = {
    "numpy": "numpy",
    "pandas": "pandas",
    "pyarrow": "pyarrow",
    "scikit-learn": "scikit-learn",
    "joblib": "joblib",
}


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        content.replace("\r\n", "\n").replace("\r", "\n"),
        encoding="utf-8",
        newline="\n",
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify_manifest(package_dir: str | Path) -> list[str]:
    """Return missing or modified manifest paths; empty means valid package."""
    root = Path(package_dir).resolve()
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    failures: list[str] = []
    expected = manifest.get("files", {})
    for name, detail in expected.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            failures.append(str(name))
            continue
        if (
            path.stat().st_size != detail["size_bytes"]
            or _sha256(path) != detail["sha256"]
        ):
            failures.append(str(name))
    actual = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
        and path.name != "manifest.json"
        and path.suffix != ".pyc"
        and "__pycache__" not in path.relative_to(root).parts
    }
    failures.extend(sorted(actual - set(expected)))
    return sorted(set(failures))


def build_package(
    package_dir: str | Path,
    *,
    source_files: dict[str, str],
    config_json: str,
    model_dir: str | Path,
    metadata_files: dict[str, Any],
    comparison: dict[str, Any],
    metrics: dict[str, Any],
    environment: dict[str, Any],
    model_name: str,
    additional_files: dict[str, str] | None = None,
) -> Path:
    """Write the documented package layout using only generated hash paths."""
    destination = Path(package_dir).resolve()
    if destination.exists():
        raise DataError(f"Package destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    root = create_staging_directory(
        destination.parent, kind="package", destination=destination
    )
    try:
        (root / "model").mkdir(parents=True)
        model_filename = "model.ubj" if model_name == "xgboost" else "model.joblib"
        shutil.copyfile(
            Path(model_dir) / model_filename, root / "model" / model_filename
        )
        for name, source in source_files.items():
            relative = PurePosixPath(name)
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or not name.endswith(".py")
            ):
                raise DataError("Generated source filename is invalid")
            _write(root / "source" / name, source)
        for name, content in (additional_files or {}).items():
            relative = PurePosixPath(name)
            if relative.is_absolute() or ".." in relative.parts:
                raise DataError("Generated package file path is invalid")
            _write(root / name, content)
        package_config = json.loads(config_json)
        package_config["validation_threshold"] = metrics.get("validation", {}).get(
            "threshold"
        )
        _write(
            root / "config" / "config.json",
            json.dumps(package_config, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n",
        )
        for name, value in metadata_files.items():
            if Path(name).name != name or not name.endswith(".json"):
                raise DataError("Metadata filename is invalid")
            _write(
                root / "metadata" / name,
                json.dumps(
                    value,
                    ensure_ascii=False,
                    sort_keys=True,
                    indent=2,
                    default=str,
                )
                + "\n",
            )
        _write(
            root / "comparison.json",
            json.dumps(comparison, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        )
        _write(
            root / "metrics.json",
            json.dumps(
                metrics, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
            )
            + "\n",
        )
        package_requirements = dict(_BASE_REQUIREMENTS)
        if (
            package_config.get("feature_engineering") is not None
            or package_config.get("cleaning") is not None
            or package_config.get("training_mode") == "OUT_OF_CORE"
        ):
            package_requirements["pydantic"] = "pydantic"
            package_requirements["scipy"] = "scipy"
        if any(PurePosixPath(name).name == "search.py" for name in source_files):
            package_requirements["psutil"] = "psutil"
        if model_name == "lightgbm" or any(
            name.startswith("candidates/lightgbm/") for name in source_files
        ):
            package_requirements["lightgbm"] = "lightgbm"
        if model_name == "xgboost":
            package_requirements["xgboost"] = "xgboost"
        lines = [
            f"{name}=={metadata.version(distribution)}"
            for name, distribution in sorted(package_requirements.items())
        ]
        _write(root / "requirements.txt", "\n".join(lines) + "\n")
        package_environment = {
            **environment,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": __import__("os").cpu_count(),
            "packages": {
                name: metadata.version(distribution)
                for name, distribution in package_requirements.items()
            },
            "threads": environment.get("threads"),
            "seed": environment.get("seed"),
        }
        _write(
            root / "environment.json",
            json.dumps(
                package_environment, ensure_ascii=False, sort_keys=True, indent=2
            )
            + "\n",
        )
        readme = _template(
            "README.md.j2",
            {
                "search_package": any(
                    PurePosixPath(name).name == "search.py" for name in source_files
                )
            },
        )
        _write(root / "README.md", readme)
        files = {
            path.relative_to(root).as_posix(): {
                "sha256": _sha256(path),
                "size_bytes": path.stat().st_size,
            }
            for path in sorted(root.rglob("*"))
            if path.is_file() and path.name != "manifest.json"
        }
        _write(
            root / "manifest.json",
            json.dumps(
                {"manifest_schema_version": 1, "files": files},
                sort_keys=True,
                indent=2,
            )
            + "\n",
        )
        manifest_failures = verify_manifest(root)
        if manifest_failures:
            raise DataError(
                "Package manifest verification failed before publication: "
                + ", ".join(manifest_failures)
            )
        os.rename(root, destination)
        remove_staging_metadata(root)
        return destination
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        remove_staging_metadata(root)
        raise

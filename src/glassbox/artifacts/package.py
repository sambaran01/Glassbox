"""Assemble portable experiment packages and verify their file manifests."""

from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import uuid
from importlib import metadata
from pathlib import Path, PurePosixPath
from typing import Any

from glassbox.artifacts.generator import _template
from glassbox.core.errors import DataError
from glassbox.core.staging import (
    create_staging_directory,
    remove_staging_metadata,
    rename_staged_directory,
)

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
    failures: list[str] = []
    root = Path(package_dir).resolve()
    manifest_path = root / "manifest.json"
    if not root.is_dir() or not manifest_path.is_file() or manifest_path.is_symlink():
        return ["manifest.json"]
    try:
        manifest = _load_strict_json(manifest_path)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        return [f"manifest.json: invalid JSON ({exc})"]
    if (
        not isinstance(manifest, dict)
        or type(manifest.get("manifest_schema_version")) is not int
        or manifest.get("manifest_schema_version") != 1
    ):
        return ["manifest.json: unsupported schema version"]
    expected = manifest.get("files")
    if not isinstance(expected, dict) or not expected:
        return ["manifest.json: files must be a non-empty object"]
    portable_names: set[str] = set()
    for name, detail in expected.items():
        if not isinstance(name, str) or not _safe_manifest_name(name):
            failures.append(f"invalid manifest path: {name!r}")
            continue
        portable_name = name.casefold()
        if portable_name in portable_names:
            failures.append(f"conflicting manifest path: {name}")
            continue
        portable_names.add(portable_name)
        if (
            not isinstance(detail, dict)
            or set(detail) != {"sha256", "size_bytes"}
            or not isinstance(detail.get("sha256"), str)
            or re.fullmatch(r"[0-9a-f]{64}", detail["sha256"]) is None
            or type(detail.get("size_bytes")) is not int
            or detail["size_bytes"] < 0
        ):
            failures.append(f"invalid manifest entry: {name}")
            continue
        candidate = root.joinpath(*PurePosixPath(name).parts)
        try:
            path = candidate.resolve(strict=True)
            if (
                not path.is_relative_to(root)
                or not path.is_file()
                or candidate.is_symlink()
            ):
                failures.append(name)
                continue
            if (
                path.stat().st_size != detail["size_bytes"]
                or _sha256(path) != detail["sha256"]
            ):
                failures.append(name)
        except (OSError, RuntimeError):
            failures.append(name)
    actual = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and path.name != "manifest.json"
        and path.suffix != ".pyc"
        and "__pycache__" not in path.relative_to(root).parts
    }
    failures.extend(sorted(actual - set(expected)))
    for path in root.rglob("*"):
        if path.is_symlink():
            failures.append(
                f"symlink not permitted: {path.relative_to(root).as_posix()}"
            )
    return sorted(set(failures))


def _safe_manifest_name(name: str) -> bool:
    """Accept normalized relative POSIX paths only."""
    relative = PurePosixPath(name)
    return bool(
        name
        and "\\" not in name
        and ":" not in name
        and "\x00" not in name
        and not relative.is_absolute()
        and all(part not in {"", ".", ".."} for part in relative.parts)
        and relative.as_posix() == name
    )


def _load_strict_json(path: Path) -> Any:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("manifest exceeds the 32 MiB parsing limit")

    def reject_constant(value: str) -> None:
        raise ValueError(f"non-finite JSON number: {value}")

    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )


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
    additional_paths: dict[str, str | Path] | None = None,
) -> Path:
    """Write the documented package layout using only generated hash paths."""
    destination = Path(package_dir).resolve()
    if destination.exists():
        raise DataError(f"Package destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    root = create_staging_directory(
        destination.parent,
        kind="package",
        destination=destination,
        operation_id=uuid.uuid4().hex,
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
        for name, source_path in (additional_paths or {}).items():
            relative = PurePosixPath(name)
            if relative.is_absolute() or ".." in relative.parts or not relative.parts:
                raise DataError("Generated package file path is invalid")
            original_source = Path(source_path)
            if original_source.is_symlink():
                raise DataError("Generated package source must be a regular file")
            source_file_path = original_source.resolve(strict=True)
            if not source_file_path.is_file():
                raise DataError("Generated package source must be a regular file")
            destination_path = root.joinpath(*relative.parts)
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_file_path, destination_path)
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
            portable_value = value
            if name == "dataset.json" and isinstance(value, dict):
                dataset_source = value.get("source")
                if isinstance(dataset_source, dict) and "storage_uri" in dataset_source:
                    portable_value = {
                        **value,
                        "source": {
                            key: item
                            for key, item in dataset_source.items()
                            if key != "storage_uri"
                        },
                    }
            _write(
                root / "metadata" / name,
                json.dumps(
                    portable_value,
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
        model_config = package_config.get("model", {})
        model_params = (
            model_config.get("params", {}) if isinstance(model_config, dict) else {}
        )
        plugin_binding = (
            model_params.get("__glassbox_plugin__")
            if isinstance(model_params, dict)
            else None
        )
        if isinstance(plugin_binding, dict):
            distribution = plugin_binding.get("distribution")
            version = plugin_binding.get("distribution_version")
            if not isinstance(distribution, str) or not isinstance(version, str):
                raise ValueError("approved plugin distribution identity is incomplete")
            installed_version = metadata.version(distribution)
            if installed_version != version:
                raise ValueError("installed plugin version changed before packaging")
            package_requirements[distribution] = distribution
            package_requirements["glassbox"] = "glassbox"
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
        rename_staged_directory(root, destination)
        remove_staging_metadata(root)
        return destination
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        remove_staging_metadata(root)
        raise

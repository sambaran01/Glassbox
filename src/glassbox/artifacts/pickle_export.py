"""Explicit optional pickle export with a non-executable hash sidecar."""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import platform
import re
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from glassbox import __version__
from glassbox.artifacts.feature_export import _load_packaged_model
from glassbox.artifacts.package import verify_manifest
from glassbox.core.staging import publish_file_no_replace
from glassbox.modeling.labels import decode_class_labels, positive_class_code

EXPORT_SCHEMA_VERSION = 1
MAX_SIDECAR_BYTES = 1024 * 1024
_SUPPORTED_BUILTINS = {
    "dummy",
    "logistic",
    "random_forest",
    "hist_gradient_boosting",
    "sgd_classifier",
    "sgd_regressor",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _rebind_generated_transformers(value: Any) -> None:
    """Replace generated-module transformer classes with stable Glassbox types."""
    from glassbox.modeling.preprocessing import transformers as stable

    seen: set[int] = set()
    stable_types = {
        name: getattr(stable, name)
        for name in (
            "BoundedQuantileTransformer",
            "FrequencyEncoder",
            "DatetimeFeatures",
            "CategoryCaster",
            "MissingIndicator",
            "BooleanCaster",
        )
    }

    def visit(current: Any) -> None:
        identity = id(current)
        if identity in seen:
            return
        seen.add(identity)
        current_type = type(current)
        if current_type.__module__ == "preprocessing":
            replacement = stable_types.get(current_type.__name__)
            if replacement is None:
                raise ValueError(
                    "package uses a generated preprocessing class that "
                    "cannot be exported"
                )
            current.__class__ = replacement
        if isinstance(current, dict):
            for item in current.values():
                visit(item)
        elif isinstance(current, (list, tuple, set)):
            for item in current:
                visit(item)
        elif hasattr(current, "__dict__") and current_type.__module__.startswith(
            ("sklearn.", "preprocessing")
        ):
            for item in vars(current).values():
                visit(item)

    visit(value)


@dataclass
class PortableModelExport:
    """Raw-input prediction adapter stored inside an explicit trusted pickle."""

    estimator: Any
    feature_names: list[str]
    preprocessing: dict[str, Any]
    problem: dict[str, Any]
    training_mode: str
    incremental_state: dict[str, Any] | None
    threshold: float | None
    metadata: dict[str, Any]

    def _model_input(self, frame: pd.DataFrame) -> Any:
        missing = sorted(set(self.feature_names) - set(frame.columns))
        if missing:
            raise ValueError(f"input is missing required features: {missing}")
        ordered = frame.loc[:, self.feature_names]
        if self.training_mode == "OUT_OF_CORE":
            if self.incremental_state is None:
                raise ValueError("out-of-core export is missing frozen preprocessing")
            from glassbox.modeling.incremental import IncrementalPreprocessor
            from glassbox.modeling.preprocessing.spec import PreprocessingSpec

            preprocessing = PreprocessingSpec.model_validate(self.preprocessing)
            transform = IncrementalPreprocessor.from_state_document(
                preprocessing, self.incremental_state
            )
            return transform.transform(ordered)
        from glassbox.modeling.preprocessing.portable import cast_feature_frame

        return cast_feature_frame(ordered, self.preprocessing)

    def predict(self, frame: pd.DataFrame) -> np.ndarray[Any, Any]:
        model_input = self._model_input(frame)
        prediction = np.asarray(self.estimator.predict(model_input))
        if self.problem.get("task") != "regression":
            prediction = decode_class_labels(
                prediction, list(self.problem.get("classes", []))
            )
            if self.threshold is not None and hasattr(self.estimator, "predict_proba"):
                index = positive_class_code(self.problem)
                if index is not None:
                    probabilities = np.asarray(
                        self.estimator.predict_proba(model_input)
                    )
                    classes = list(self.problem.get("classes", []))
                    negative = next(
                        value
                        for position, value in enumerate(classes)
                        if position != index
                    )
                    prediction = np.where(
                        probabilities[:, index] >= self.threshold,
                        classes[index],
                        negative,
                    )
        return prediction

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray[Any, Any]:
        if not hasattr(self.estimator, "predict_proba"):
            raise ValueError("exported estimator does not provide probabilities")
        return np.asarray(self.estimator.predict_proba(self._model_input(frame)))


def export_package_pickle(
    package_dir: str | Path,
    output: str | Path,
    *,
    overwrite: bool = False,
) -> tuple[Path, Path]:
    """Verify and atomically publish a compatible package model plus sidecar.

    Package/model artifacts are executable pickle/joblib inputs. Callers must
    only export packages they trust.
    """
    package = Path(package_dir).expanduser().resolve(strict=True)
    supplied_destination = Path(output).expanduser()
    if supplied_destination.is_symlink():
        raise ValueError("export output cannot be a symlink")
    destination = supplied_destination.absolute()
    if destination.suffix.lower() != ".pkl":
        raise ValueError("pickle export output must have a .pkl extension")
    if not package.is_dir():
        raise ValueError("package path must be a directory")
    failures = verify_manifest(package)
    if failures:
        raise ValueError(
            "package integrity verification failed: " + ", ".join(failures[:10])
        )
    config_path = package / "config" / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    model_config = config.get("model", {})
    model_name = model_config.get("name") if isinstance(model_config, dict) else None
    params = model_config.get("params", {}) if isinstance(model_config, dict) else {}
    plugin_binding = (
        params.get("__glassbox_plugin__") if isinstance(params, dict) else None
    )
    if model_name not in _SUPPORTED_BUILTINS and not isinstance(plugin_binding, dict):
        raise ValueError(f"model backend {model_name!r} does not support .pkl export")
    if isinstance(plugin_binding, dict):
        capabilities = plugin_binding.get("capabilities", {})
        if (
            not isinstance(capabilities, dict)
            or capabilities.get("serialization") != "joblib"
        ):
            raise ValueError("plugin did not explicitly declare joblib serialization")
        from glassbox.plugins.runtime import validate_binding

        validate_binding(plugin_binding)
    if model_name in {"lightgbm", "xgboost"}:
        raise ValueError(
            f"native {model_name} models are not supported for .pkl export"
        )
    if (
        config.get("feature_engineering") is not None
        or config.get("cleaning") is not None
    ):
        raise ValueError(
            ".pkl export does not yet support cleaning or feature engineering"
        )
    if model_name == "dummy":
        raise ValueError("dummy baseline packages do not support .pkl export")

    model_path = package / "model" / "model.joblib"
    if not model_path.is_file():
        raise ValueError("package does not contain a supported joblib estimator")
    packaged_model = _load_packaged_model(package, model_path)
    training_mode = str(config.get("training_mode"))
    if isinstance(plugin_binding, dict):
        estimator = packaged_model
    elif training_mode == "IN_MEMORY":
        # Generated pipelines use equivalent classes from package-local
        # ``preprocessing.py``. Rebind those instances to Glassbox's stable
        # public transformer module before serializing the self-contained
        # fitted pipeline.
        steps = getattr(packaged_model, "named_steps", None)
        if not isinstance(steps, dict) or not steps:
            raise ValueError("in-memory package lacks a supported estimator pipeline")
        _rebind_generated_transformers(packaged_model)
        estimator = packaged_model
    else:
        estimator = packaged_model
    preprocessing = config.get("preprocessing")
    problem = config.get("problem")
    if not isinstance(preprocessing, dict) or not isinstance(problem, dict):
        raise ValueError("package config lacks preprocessing or task metadata")
    feature_names = preprocessing.get("included_columns")
    if not isinstance(feature_names, list) or not feature_names:
        raise ValueError("package has no compatible raw-input feature schema")
    incremental_state = None
    if training_mode == "OUT_OF_CORE":
        if model_name not in {"sgd_classifier", "sgd_regressor"}:
            raise ValueError("only out-of-core SGD supports .pkl export")
        state_path = package / "metadata" / "incremental-preprocessing.json"
        if not state_path.is_file():
            raise ValueError("package lacks frozen out-of-core preprocessing state")
        incremental_state = json.loads(state_path.read_text(encoding="utf-8"))
    elif training_mode != "IN_MEMORY":
        raise ValueError(f"training mode {training_mode!r} is not exportable")

    environment_path = package / "environment.json"
    environment = (
        json.loads(environment_path.read_text(encoding="utf-8"))
        if environment_path.is_file()
        else {}
    )
    packages = environment.get("packages", {})
    source_dependencies = (
        {
            name: str(version)
            for name, version in packages.items()
            if name
            in {"numpy", "pandas", "scikit-learn", "joblib", "scipy", "glassbox"}
        }
        if isinstance(packages, dict)
        else {}
    )
    export_distributions = {
        "numpy": "numpy",
        "pandas": "pandas",
        "scikit-learn": "scikit-learn",
        "joblib": "joblib",
        "scipy": "scipy",
        "glassbox": "glassbox",
    }
    dependencies: dict[str, str] = {}
    for name, distribution in export_distributions.items():
        if name != "glassbox" and name not in source_dependencies:
            continue
        try:
            dependencies[name] = metadata.version(distribution)
        except metadata.PackageNotFoundError as exc:
            raise ValueError(
                f"export dependency is unavailable: {distribution}"
            ) from exc
    if plugin_binding is not None:
        distribution = plugin_binding.get("distribution")
        version = plugin_binding.get("distribution_version")
        if isinstance(distribution, str) and isinstance(version, str):
            dependencies[distribution] = version
    dependencies.setdefault("glassbox", __version__)
    for dependency, version in dependencies.items():
        try:
            if metadata.version(dependency) != version:
                raise ValueError(
                    f"export dependency mismatch for {dependency}: "
                    f"requires {version}, found {metadata.version(dependency)}"
                )
        except metadata.PackageNotFoundError as exc:
            raise ValueError(f"export dependency is unavailable: {dependency}") from exc

    manifest_bytes = (package / "manifest.json").read_bytes()
    package_identity = hashlib.sha256(manifest_bytes).hexdigest()
    export_metadata = {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "source_package_identity": package_identity,
        "model_name": model_name,
        "task": problem.get("task"),
        "target": problem.get("target"),
        "classes": problem.get("classes", []),
        "feature_names": feature_names,
        "preprocessing": preprocessing,
        "model_config": model_config,
        "training_mode": training_mode,
        "dependencies": dependencies,
        "source_dependencies": source_dependencies,
        "source_python_version": environment.get("python"),
        "source_platform": environment.get("platform"),
        "python_version": platform.python_version(),
        "platform": platform.system(),
        "plugin_identity": plugin_binding,
    }
    portable = PortableModelExport(
        estimator=estimator,
        feature_names=list(feature_names),
        preprocessing=preprocessing,
        problem=problem,
        training_mode=training_mode,
        incremental_state=incremental_state,
        threshold=config.get("validation_threshold"),
        metadata=export_metadata,
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination = destination.parent.resolve() / destination.name
    sidecar = Path(str(destination) + ".manifest.json")
    if not overwrite and (destination.exists() or sidecar.exists()):
        raise FileExistsError("export output or sidecar already exists")
    if destination.is_symlink() or sidecar.is_symlink():
        raise ValueError("export outputs cannot be symlinks")
    pickle_tmp: Path | None = None
    sidecar_tmp: Path | None = None
    published_pickle = False
    published_sidecar = False
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=destination.parent, prefix=".glassbox-pkl-", delete=False
        ) as stream:
            pickle_tmp = Path(stream.name)
            pickle.dump(portable, stream, protocol=pickle.HIGHEST_PROTOCOL)
            stream.flush()
            os.fsync(stream.fileno())
        sidecar_payload = {
            "schema_version": EXPORT_SCHEMA_VERSION,
            "artifact": destination.name,
            "sha256": _sha256(pickle_tmp),
            "size_bytes": pickle_tmp.stat().st_size,
            "metadata": export_metadata,
            "metadata_sha256": hashlib.sha256(
                json.dumps(
                    export_metadata, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest(),
            "created_at_utc": datetime.now(UTC).isoformat(),
            "warning": "A valid digest does not make pickle content trustworthy.",
        }
        binding = {
            "schema_version": sidecar_payload["schema_version"],
            "artifact": sidecar_payload["artifact"],
            "sha256": sidecar_payload["sha256"],
            "metadata_sha256": sidecar_payload["metadata_sha256"],
            "source_package_identity": export_metadata["source_package_identity"],
        }
        sidecar_payload["binding_sha256"] = hashlib.sha256(
            json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=destination.parent,
            prefix=".glassbox-pkl-manifest-",
            delete=False,
        ) as stream:
            sidecar_tmp = Path(stream.name)
            json.dump(sidecar_payload, stream, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(pickle_tmp, destination)
            pickle_tmp = None
        else:
            publish_file_no_replace(pickle_tmp, destination)
        published_pickle = True
        if overwrite:
            os.replace(sidecar_tmp, sidecar)
            sidecar_tmp = None
        else:
            publish_file_no_replace(sidecar_tmp, sidecar)
        published_sidecar = True
        return destination, sidecar
    except BaseException:
        if published_pickle:
            destination.unlink(missing_ok=True)
        if published_sidecar:
            sidecar.unlink(missing_ok=True)
        raise
    finally:
        if pickle_tmp is not None:
            pickle_tmp.unlink(missing_ok=True)
        if sidecar_tmp is not None:
            sidecar_tmp.unlink(missing_ok=True)


def verify_pickle_export(path: str | Path) -> list[str]:
    """Hash-check a pickle and its JSON sidecar without importing/unpickling it."""
    supplied = Path(path).expanduser()
    if supplied.is_symlink():
        return ["pickle artifact cannot be a symlink"]
    artifact = supplied.resolve()
    sidecar = Path(str(artifact) + ".manifest.json")
    if sidecar.is_symlink():
        return ["pickle sidecar cannot be a symlink"]
    failures: list[str] = []
    try:
        if sidecar.stat().st_size > MAX_SIDECAR_BYTES:
            return ["export sidecar exceeds the JSON size limit"]

        def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError(f"duplicate JSON key: {key}")
                result[key] = value
            return result

        payload = json.loads(
            sidecar.read_text(encoding="utf-8"), object_pairs_hook=unique_object
        )
        if (
            not isinstance(payload, dict)
            or payload.get("schema_version") != EXPORT_SCHEMA_VERSION
        ):
            return ["unsupported or invalid export sidecar schema"]
        if payload.get("artifact") != artifact.name:
            failures.append("sidecar artifact name mismatch")
        if not artifact.is_file() or artifact.is_symlink():
            failures.append("pickle artifact is missing or not a regular file")
        else:
            if payload.get("size_bytes") != artifact.stat().st_size:
                failures.append("pickle size mismatch")
            if payload.get("sha256") != _sha256(artifact):
                failures.append("pickle SHA-256 mismatch")
        metadata_value = payload.get("metadata")
        if not isinstance(metadata_value, dict):
            failures.append("sidecar metadata is invalid")
        else:
            metadata_hash = hashlib.sha256(
                json.dumps(
                    metadata_value, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest()
            if metadata_hash != payload.get("metadata_sha256"):
                failures.append("export metadata SHA-256 mismatch")
            if metadata_value.get("schema_version") != EXPORT_SCHEMA_VERSION:
                failures.append("unsupported export metadata schema")
            package_identity = metadata_value.get("source_package_identity")
            if (
                not isinstance(package_identity, str)
                or re.fullmatch(r"[0-9a-f]{64}", package_identity) is None
            ):
                failures.append("source package identity is invalid")
            feature_names = metadata_value.get("feature_names")
            if not isinstance(feature_names, list) or not all(
                isinstance(name, str) for name in feature_names
            ):
                failures.append("export feature schema is invalid")
            if not isinstance(metadata_value.get("dependencies"), dict):
                failures.append("export dependency metadata is invalid")
            binding = {
                "schema_version": payload.get("schema_version"),
                "artifact": payload.get("artifact"),
                "sha256": payload.get("sha256"),
                "metadata_sha256": payload.get("metadata_sha256"),
                "source_package_identity": metadata_value.get(
                    "source_package_identity"
                ),
            }
            expected_binding = hashlib.sha256(
                json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            if payload.get("binding_sha256") != expected_binding:
                failures.append("export artifact/metadata binding mismatch")
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        failures.append(f"invalid export sidecar: {exc}")
    return sorted(failures)

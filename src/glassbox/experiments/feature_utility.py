"""Controlled validation-only baseline versus approved feature comparison."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import joblib  # type: ignore[import-untyped]

from glassbox.artifacts.generator import generate_sources
from glassbox.artifacts.package import build_package, verify_manifest
from glassbox.ingest.hashing import dataset_hash, parquet_schema, schema_hash
from glassbox.modeling.experiment import ExperimentConfig
from glassbox.modeling.trainers import default_registry
from glassbox.orchestration.runner import run_subprocess
from glassbox.plans import PlanDocument, validate_approved_plan

MAX_UTILITY_JSON_BYTES = 4 * 1024 * 1024


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _directory_bytes(path: Path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def _arm(
    config: ExperimentConfig,
    data: Path,
    work: Path,
    *,
    label: str,
) -> dict[str, Any]:
    trainer = default_registry().get(config.model.name)
    source = work / "source"
    output = work / "output"
    source.mkdir(parents=True)
    source_files, config_json = generate_sources(config, config.model, trainer)
    for name, content in source_files.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
    (source / "config.json").write_text(config_json, encoding="utf-8")
    result = run_subprocess(
        [
            sys.executable,
            "-B",
            str(source / "training.py"),
            "--data",
            str(data),
            "--out",
            str(output),
            "--threads",
            str(config.budget.threads),
            "--skip-hash-check",
            "--runner-hash-verified",
        ],
        cwd=source,
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=config.budget.time_minutes * 60,
        budget=config.budget,
    )
    metrics = json.loads((output / "metrics.json").read_text(encoding="utf-8"))
    info = json.loads((output / "run_info.json").read_text(encoding="utf-8"))
    fitted = joblib.load(output / "model" / "model.joblib")
    feature_count = len(fitted.named_steps["preprocessor"].get_feature_names_out())
    package = work / "package"
    build_package(
        package,
        source_files=source_files,
        config_json=config_json,
        model_dir=output / "model",
        metadata_files={
            "feature-engineering.json": info.get("feature_engineering", {})
        },
        comparison={"selected_model": config.model.name, "utility_arm": label},
        metrics=metrics,
        environment={"seed": config.seed, "threads": config.budget.threads},
        model_name=config.model.name,
    )
    failures = verify_manifest(package)
    if failures:
        raise ValueError(f"{label} package manifest failed: {failures}")
    return {
        "status": "succeeded",
        "validation_metrics": metrics["validation"],
        "training_seconds": info["seconds"].get("fit_model"),
        "prediction_seconds": info["seconds"].get("predict_validation"),
        "wall_seconds": result.wall_seconds,
        "peak_process_tree_rss_mb": result.peak_rss_mb,
        "feature_count": feature_count,
        "package_size_bytes": _directory_bytes(package),
        "config_identity": config.config_hash,
        "manifest_verified": True,
        "training_rows": info.get("rows_used"),
        "validation_rows": info.get("partition_rows", {}).get("validation"),
        "partition_identity": info.get("partition_identity"),
    }


def compare_approved_feature_utility(
    plan: PlanDocument,
    model_name: str,
    dataset_path: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    """Compare legacy preprocessing with the approved FE plan on validation.

    The generated training entrypoint is used for both arms. It reads the
    validation partition only; this function never calls final test evaluation.
    The baseline is derived by removing only the approved cleaning and feature
    configuration from the selected, approval-validated model configuration.
    """
    plan_identity = validate_approved_plan(plan)
    if model_name not in plan.configurations:
        raise ValueError(f"model {model_name!r} is not in the approved plan")
    engineered = plan.configurations[model_name]
    if engineered.model.name == "dummy":
        raise ValueError("utility comparison requires a feature-using model")
    if engineered.feature_engineering is None and engineered.cleaning is None:
        raise ValueError("approved plan has no cleaning or feature engineering")
    baseline = engineered.model_copy(
        update={"feature_engineering": None, "cleaning": None}
    )
    baseline_payload = baseline.model_dump(mode="json")
    engineered_payload = engineered.model_dump(mode="json")
    for config_payload in (baseline_payload, engineered_payload):
        config_payload.pop("feature_engineering", None)
        config_payload.pop("cleaning", None)
    if baseline_payload != engineered_payload:
        raise ValueError("comparison arms differ outside cleaning/feature settings")

    data = Path(dataset_path).expanduser().resolve(strict=True)
    destination = Path(output_path).expanduser().resolve()
    if destination.exists():
        raise FileExistsError(f"utility output exists: {destination}")
    measured_hash = dataset_hash(data)
    measured_schema = schema_hash(parquet_schema(data))
    if measured_hash != plan.dataset.fingerprint:
        raise ValueError("dataset fingerprint does not match approved plan")
    if measured_schema != plan.dataset.schema_fingerprint:
        raise ValueError("dataset schema fingerprint does not match approved plan")

    started = time.perf_counter()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="glassbox-utility-", dir=destination.parent
    ) as temporary:
        root = Path(temporary)
        arms: dict[str, dict[str, Any]] = {}
        for label, config in (("baseline", baseline), ("engineered", engineered)):
            try:
                arms[label] = _arm(config, data, root / label, label=label)
            except Exception as exc:
                arms[label] = {"status": "failed", "failure_reason": str(exc)}
    metric = engineered.primary_metric
    direction = engineered.problem.metric_direction
    same_partition = (
        arms["baseline"].get("partition_identity")
        == arms["engineered"].get("partition_identity")
        and arms["baseline"].get("partition_identity") is not None
    )
    baseline_value = arms["baseline"].get("validation_metrics", {}).get(metric)
    engineered_value = arms["engineered"].get("validation_metrics", {}).get(metric)
    if not same_partition:
        baseline_value = engineered_value = None
    if not isinstance(baseline_value, (int, float)) or not isinstance(
        engineered_value, (int, float)
    ):
        difference = relative = None
    else:
        difference = float(engineered_value) - float(baseline_value)
        relative = (
            difference / abs(float(baseline_value))
            if float(baseline_value) != 0
            else None
        )
    payload: dict[str, Any] = {
        "schema_version": 1,
        "dataset_fingerprint": measured_hash,
        "schema_fingerprint": measured_schema,
        "plan_identity": plan_identity,
        "partition_identity": arms["engineered"].get("partition_identity"),
        "model": engineered.model.model_dump(mode="json"),
        "metric": metric,
        "metric_direction": direction,
        "seed": engineered.seed,
        "budget": engineered.budget.model_dump(mode="json"),
        "arms": arms,
        "comparable": same_partition
        and all(arm.get("status") == "succeeded" for arm in arms.values()),
        "comparison_limitation": (
            None
            if same_partition
            else "Generated arms did not report the same partition identity."
        ),
        "metric_difference_engineered_minus_baseline": difference,
        "relative_metric_difference": relative,
        "elapsed_seconds": time.perf_counter() - started,
        "test_partition_accessed": False,
        "limitations": [
            "Validation comparison only; no test lockbox evaluation was run.",
            "A single controlled fixture comparison is not a significance test.",
        ],
    }
    payload["integrity_sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
    content = json.dumps(payload, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if len(content.encode("utf-8")) > MAX_UTILITY_JSON_BYTES:
        raise ValueError("utility comparison artifact exceeds size limit")
    temporary_output = destination.with_name(
        f".{destination.name}.{os.getpid()}.{time.time_ns()}.tmp"
    )
    try:
        temporary_output.write_text(content, encoding="utf-8", newline="\n")
        os.replace(temporary_output, destination)
    except BaseException:
        temporary_output.unlink(missing_ok=True)
        raise
    return payload


def verify_utility_comparison(path: str | Path) -> list[str]:
    """Validate canonical integrity of a bounded utility artifact."""
    source = Path(path).expanduser().resolve()
    try:
        if source.stat().st_size > MAX_UTILITY_JSON_BYTES:
            return ["utility artifact exceeds size limit"]
        payload = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            return ["utility artifact schema is invalid"]
        identity = payload.pop("integrity_sha256", None)
        if (
            not isinstance(identity, str)
            or hashlib.sha256(_canonical(payload)).hexdigest() != identity
        ):
            return ["utility artifact integrity check failed"]
        return []
    except (OSError, ValueError, json.JSONDecodeError):
        return ["utility artifact is missing or invalid"]

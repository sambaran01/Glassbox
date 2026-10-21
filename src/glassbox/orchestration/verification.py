"""Package integrity and approval-bound generated-execution verification."""

from __future__ import annotations

import hashlib
import json
import platform
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

from glassbox.artifacts.package import verify_manifest
from glassbox.core.budget import ResourceBudget
from glassbox.core.settings import Settings
from glassbox.engine.batches import verify_shard_collection
from glassbox.modeling.experiment import ExperimentConfig
from glassbox.orchestration.coordinator import (
    CoordinationError,
    coordinated_operation,
)
from glassbox.orchestration.metadata.factory import open_metadata_store_for_home
from glassbox.orchestration.runner import RunnerFailure, run_subprocess
from glassbox.storage.local import LocalDatasetStorage

T2_BINARY_SCORE_POLICY_VERSION = "glassbox.t2.binary-score.v1"
T2_BINARY_SCORE_RTOL = 4e-6
T2_BINARY_SCORE_ATOL = 1e-12
_CLASSIFICATION_TASKS = {"binary_classification", "multiclass_classification"}

VerifyTier = Literal["T1", "T2", "T3"]
VerifyStatus = Literal[
    "passed",
    "failed",
    "missing_evidence",
    "unsupported",
    "resource_rejected",
    "execution_error",
]
EXIT_CODES = {
    "passed": 0,
    "failed": 2,
    "missing_evidence": 3,
    "unsupported": 4,
    "resource_rejected": 5,
    "execution_error": 6,
}


def integrity_report(package_dir: str | Path) -> dict[str, Any]:
    """Safely verify a package offline without loading or executing artifacts."""
    root = Path(package_dir).resolve()
    failures = verify_manifest(root)
    checks: list[dict[str, Any]] = [
        {
            "id": "package.manifest",
            "result": "passed" if not failures else "failed",
            "evidence": {"failure_count": len(failures), "failures": failures[:30]},
        }
    ]
    required = [
        "manifest.json",
        "config/config.json",
        "metrics.json",
        "environment.json",
        "model/model.joblib",
        "source/training.py",
        "source/predict.py",
        "metadata/model.json",
        "metadata/features.json",
    ]
    config_path = root / "config" / "config.json"
    if config_path.is_file():
        try:
            config = _strict_json(config_path)
            model_name = config.get("model", {}).get("name")
            if model_name == "xgboost":
                required.remove("model/model.joblib")
                required.append("model/model.ubj")
            if config.get("training_mode") == "OUT_OF_CORE" and model_name != "dummy":
                required.append("source/out_of_core.py")
                required.append("metadata/incremental-preprocessing.json")
            if (root / "source" / "search.py").is_file():
                required.append("source/search-plan.json")
        except (OSError, ValueError, json.JSONDecodeError, AttributeError):
            checks.append(
                {
                    "id": "package.config",
                    "result": "failed",
                    "evidence": {"reason": "invalid config JSON"},
                }
            )
    absent = [name for name in required if not (root / name).is_file()]
    checks.append(
        {
            "id": "package.required_files",
            "result": "passed" if not absent else "failed",
            "evidence": {"missing": absent},
        }
    )
    metadata_issues: list[str] = []
    if not absent and not failures:
        try:
            config = _strict_json(config_path)
            model_metadata = _strict_json(root / "metadata" / "model.json")
            metrics = _strict_json(root / "metrics.json")
            environment = _strict_json(root / "environment.json")
            model_config = config.get("model")
            if not isinstance(model_config, dict) or not isinstance(
                config.get("preprocessing"), dict
            ):
                metadata_issues.append("config is missing model/preprocessing")
            elif model_config.get("name") != model_metadata.get("name"):
                metadata_issues.append("model name differs from model metadata")
            plugin_binding = (
                model_config.get("params", {}).get("__glassbox_plugin__")
                if isinstance(model_config.get("params", {}), dict)
                else None
            )
            plugin_config = (
                model_config.get("params", {}).get("__glassbox_plugin_config__")
                if isinstance(model_config.get("params", {}), dict)
                else None
            )
            if plugin_binding is not None:
                required_plugin_fields = {
                    "plugin_id",
                    "kind",
                    "api_version",
                    "implementation_version",
                    "distribution",
                    "distribution_version",
                    "entry_point",
                    "capabilities",
                    "required_dependencies",
                    "configuration_schema",
                }
                if (
                    not isinstance(plugin_binding, dict)
                    or not required_plugin_fields.issubset(plugin_binding)
                    or plugin_binding.get("plugin_id") != model_config.get("name")
                    or plugin_binding.get("kind") != "trainer"
                    or not isinstance(plugin_config, dict)
                ):
                    metadata_issues.append(
                        "approved trainer plugin metadata is inconsistent"
                    )
                elif not isinstance(environment.get("packages"), dict) or environment[
                    "packages"
                ].get(plugin_binding.get("distribution")) != plugin_binding.get(
                    "distribution_version"
                ):
                    metadata_issues.append(
                        "plugin distribution version differs from packaged environment"
                    )
            if not isinstance(metrics.get("validation"), dict):
                metadata_issues.append("metrics has no validation object")
            if not isinstance(environment.get("packages"), dict):
                metadata_issues.append("environment has no package map")
            plan_file = root / "metadata" / "plan.json"
            if plan_file.is_file():
                plan = _strict_json(plan_file)
                payload = plan.get("executable_payload")
                if not isinstance(payload, dict):
                    # Older packages remain integrity-verifiable; reproduction
                    # will report the missing approval evidence explicitly.
                    pass
                else:
                    identity = hashlib.sha256(
                        json.dumps(
                            payload,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                            allow_nan=False,
                        ).encode("utf-8")
                    ).hexdigest()
                    approval = hashlib.sha256(
                        f"glassbox-approval-v1:{identity}".encode("ascii")
                    ).hexdigest()
                    approved_dataset = payload.get("dataset")
                    if (
                        plan.get("approval_status") != "approved"
                        or plan.get("plan_identity") != identity
                        or plan.get("approval_identity") != approval
                        or plan.get("dataset_fingerprint") != config.get("dataset_hash")
                        or plan.get("schema_fingerprint") != config.get("schema_hash")
                        or not isinstance(approved_dataset, dict)
                        or approved_dataset.get("fingerprint")
                        != config.get("dataset_hash")
                        or approved_dataset.get("schema_fingerprint")
                        != config.get("schema_hash")
                    ):
                        metadata_issues.append(
                            "approved plan identity/status does not match "
                            "package config"
                        )
                    normalized_config = dict(config)
                    normalized_config.pop("validation_threshold", None)
                    winner_config_hash = ExperimentConfig.model_validate(
                        normalized_config
                    ).config_hash
                    if winner_config_hash != plan.get(
                        "executed_winner_configuration_hash"
                    ):
                        metadata_issues.append(
                            "executed config differs from approved winner config"
                        )
        except (OSError, ValueError, json.JSONDecodeError, AttributeError) as exc:
            metadata_issues.append(
                f"required metadata is invalid ({type(exc).__name__})"
            )
    checks.append(
        {
            "id": "package.metadata_consistency",
            "result": "passed" if not metadata_issues else "failed",
            "evidence": {"issues": metadata_issues},
        }
    )
    status: VerifyStatus = (
        "passed" if not failures and not absent and not metadata_issues else "failed"
    )
    return _report(
        requested="integrity",
        achieved="integrity" if status == "passed" else None,
        status=status,
        package=root,
        checks=checks,
        limitations=[
            "Integrity verification parses JSON and hashes files; it never loads "
            "model/pickle artifacts or executes package code."
        ],
    )


def reproduce_package(
    package_dir: str | Path,
    *,
    tier: VerifyTier,
    dataset_prefix: str | None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Execute packaged generated training against an exact registered dataset."""
    settings = settings or Settings()
    integrity = integrity_report(package_dir)
    if integrity["status"] != "passed":
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=Path(package_dir),
            checks=integrity["checks"],
            limitations=["Package integrity must pass before reproduction."],
        )
    root = Path(package_dir).resolve()
    checks: list[dict[str, Any]] = list(integrity["checks"])
    plan_path = root / "metadata" / "plan.json"
    if not plan_path.is_file():
        return _report(
            requested=tier,
            achieved=None,
            status="missing_evidence",
            package=root,
            checks=checks
            + [
                _check(
                    "approval.plan",
                    "missing_evidence",
                    "Package has no approved plan evidence",
                )
            ],
        )
    try:
        plan = _strict_json(plan_path)
    except (OSError, ValueError, json.JSONDecodeError):
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [_check("approval.plan", "failed", "Packaged plan metadata is invalid")],
        )
    payload = plan.get("executable_payload")
    if not isinstance(payload, dict):
        return _report(
            requested=tier,
            achieved=None,
            status="missing_evidence",
            package=root,
            checks=checks
            + [
                _check(
                    "approval.payload",
                    "missing_evidence",
                    "Legacy plan metadata has no canonical executable payload",
                )
            ],
        )
    try:
        expected_identity = hashlib.sha256(
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        ).hexdigest()
    except (TypeError, ValueError):
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [
                _check(
                    "approval.payload",
                    "failed",
                    "Approved payload is not canonical JSON",
                )
            ],
        )
    expected_approval = hashlib.sha256(
        f"glassbox-approval-v1:{expected_identity}".encode("ascii")
    ).hexdigest()
    if (
        expected_identity != plan.get("plan_identity")
        or expected_approval != plan.get("approval_identity")
        or plan.get("approval_status") != "approved"
    ):
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [
                _check(
                    "approval.identity",
                    "failed",
                    "Approved plan identity or status is inconsistent",
                )
            ],
        )
    if not dataset_prefix:
        return _report(
            requested=tier,
            achieved=None,
            status="missing_evidence",
            package=root,
            checks=checks
            + [
                _check(
                    "dataset.input",
                    "missing_evidence",
                    "An explicit registered dataset prefix is required",
                )
            ],
        )
    config = _strict_json(root / "config" / "config.json")
    model_config = config.get("model", {})
    model_params = (
        model_config.get("params", {}) if isinstance(model_config, dict) else {}
    )
    model_task = model_params.get("task") if isinstance(model_params, dict) else None
    plugin_binding = (
        model_params.get("__glassbox_plugin__")
        if isinstance(model_params, dict)
        else None
    )
    if plugin_binding is not None:
        try:
            from glassbox.plugins.runtime import validate_binding

            validate_binding(plugin_binding)
        except Exception as exc:
            return _report(
                requested=tier,
                achieved=None,
                status="unsupported",
                package=root,
                checks=checks
                + [
                    _check(
                        "plugin.identity",
                        "unsupported",
                        "The approved trainer plugin is unavailable or incompatible: "
                        + f"{type(exc).__name__}: {exc}",
                    )
                ],
            )
    try:
        config_for_hash = dict(config)
        config_for_hash.pop("validation_threshold", None)
        computed_config_hash = ExperimentConfig.model_validate(
            config_for_hash
        ).config_hash
    except Exception:
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [
                _check(
                    "approval.configuration",
                    "failed",
                    "Generated configuration does not validate against the "
                    "training schema",
                )
            ],
        )
    winner = plan.get("winner")
    resolved_hashes = plan.get("resolved_configuration_hashes")
    if (
        not isinstance(resolved_hashes, dict)
        or resolved_hashes.get(winner) != plan.get("executed_winner_configuration_hash")
        or computed_config_hash != plan.get("executed_winner_configuration_hash")
    ):
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [
                _check(
                    "approval.configuration",
                    "failed",
                    "Generated configuration differs from the approved winner "
                    "configuration",
                )
            ],
        )
    dataset_hash = str(config.get("dataset_hash", ""))
    if plan.get("dataset_fingerprint") != dataset_hash or plan.get(
        "schema_fingerprint"
    ) != config.get("schema_hash"):
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [
                _check(
                    "approval.dataset_identity",
                    "failed",
                    "Packaged plan and generated config dataset identities differ",
                )
            ],
        )
    with open_metadata_store_for_home(settings.home) as store:
        versions = store.find_versions_by_prefix(dataset_prefix)
    matches = [row for row in versions if row.get("dataset_hash") == dataset_hash]
    if len(versions) != 1 or len(matches) != 1:
        status: VerifyStatus = "missing_evidence" if not versions else "failed"
        return _report(
            requested=tier,
            achieved=None,
            status=status,
            package=root,
            checks=checks
            + [
                _check(
                    "dataset.identity",
                    status,
                    "Registered dataset prefix does not resolve to the package's "
                    "exact dataset identity",
                )
            ],
        )
    data_path = (
        LocalDatasetStorage(settings.home).dataset_path(dataset_hash) / "data.parquet"
    )
    if not data_path.is_file():
        return _report(
            requested=tier,
            achieved=None,
            status="missing_evidence",
            package=root,
            checks=checks
            + [
                _check(
                    "dataset.storage",
                    "missing_evidence",
                    "Registered dataset content is unavailable",
                )
            ],
        )
    is_out_of_core = config.get("training_mode") == "OUT_OF_CORE"
    if (root / "source" / "search.py").is_file():
        return _report(
            requested=tier,
            achieved=None,
            status="missing_evidence",
            package=root,
            checks=checks
            + [
                _check(
                    "replay.search_evidence",
                    "missing_evidence",
                    "Search reproduction requires the original rung source "
                    "identities and reproducible search results.",
                )
            ],
        )
    expected_environment = _strict_json(root / "environment.json")
    current_environment = _environment(expected_environment, config)
    missing_packages = [
        name
        for name, version in current_environment["packages"].items()
        if version == "missing"
    ]
    if missing_packages:
        return _report(
            requested=tier,
            achieved=None,
            status="unsupported",
            package=root,
            checks=checks
            + [
                {
                    "id": "environment.dependencies",
                    "result": "unsupported",
                    "evidence": {"missing_packages": missing_packages},
                }
            ],
            environment=current_environment,
        )
    approved_threads = config.get("budget", {}).get("threads")
    approved_seed = config.get("seed")
    if (
        expected_environment.get("threads") != approved_threads
        or expected_environment.get("seed") != approved_seed
    ):
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [
                _check(
                    "environment.determinism",
                    "failed",
                    "Recorded thread count or seed differs from the approved "
                    "configuration",
                )
            ],
        )
    if tier == "T1" and not _same_environment(
        expected_environment, current_environment
    ):
        return _report(
            requested=tier,
            achieved=None,
            status="unsupported",
            package=root,
            checks=checks
            + [
                _check(
                    "environment.exact",
                    "unsupported",
                    "T1 requires identical Python, platform, and recorded package "
                    "versions",
                )
            ],
            environment={
                "recorded": {
                    key: expected_environment.get(key)
                    for key in (
                        "python",
                        "platform",
                        "packages",
                        "threads",
                        "seed",
                    )
                },
                "current": current_environment,
                "differences": _environment_differences(
                    expected_environment, current_environment
                ),
            },
        )
    if tier == "T2" and expected_environment.get("packages") != current_environment.get(
        "packages"
    ):
        return _report(
            requested=tier,
            achieved=None,
            status="unsupported",
            package=root,
            checks=checks
            + [
                _check(
                    "environment.packages",
                    "unsupported",
                    "T2 requires the same recorded package versions",
                )
            ],
            environment=current_environment,
        )
    full_reference = root / "metadata" / "validation-predictions.parquet"
    if tier == "T1" and not full_reference.is_file():
        return _report(
            requested=tier,
            achieved=None,
            status="missing_evidence",
            package=root,
            checks=checks
            + [
                _check(
                    "comparison.full_predictions",
                    "missing_evidence",
                    "This package records only a bounded prediction preview; full "
                    "reference predictions required for T1 exact comparison are "
                    "unavailable",
                )
            ],
            environment=current_environment,
        )
    raw_configs = payload.get("configurations")
    if not isinstance(raw_configs, dict) or not raw_configs:
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [
                _check(
                    "approval.configurations",
                    "failed",
                    "Approved configurations are missing",
                )
            ],
        )
    first_config = next(iter(raw_configs.values()))
    if not isinstance(first_config, dict):
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [
                _check(
                    "approval.configurations",
                    "failed",
                    "Approved configuration is malformed",
                )
            ],
        )
    budget_doc = first_config.get("budget", {})
    try:
        budget = ResourceBudget.model_validate(budget_doc)
    except Exception:
        return _report(
            requested=tier,
            achieved=None,
            status="failed",
            package=root,
            checks=checks
            + [
                _check(
                    "resource.approved_budget",
                    "failed",
                    "Approved resource budget is invalid",
                )
            ],
        )
    script = root / "source" / "training.py"
    if not script.is_file():
        return _report(
            requested=tier,
            achieved=None,
            status="missing_evidence",
            package=root,
            checks=checks
            + [
                _check(
                    "replay.generated_script",
                    "missing_evidence",
                    "Generated training script is missing",
                )
            ],
        )
    replay_args: list[str] = []
    if is_out_of_core:
        shard_root = root.parent / "out_of_core_partitions"
        train_path = shard_root / "train"
        validation_path = shard_root / "validation"
        try:
            run_info = _strict_json(root / "metadata" / "run-info.json")
            split_identity = str(run_info.get("split_identity", ""))
            if not split_identity:
                # The verified manifests are authoritative for the exact split;
                # the packaged run record binds the role partition identities.
                import json as _json

                split_identity = str(
                    _json.loads(
                        (train_path / "manifest.json").read_text(encoding="utf-8")
                    )["split_identity"]
                )
            expected_train = str(run_info["train_source_partition_identity"])
            expected_validation = str(run_info["validation_source_partition_identity"])
            train_collection = verify_shard_collection(
                train_path,
                budget=budget,
                expected_dataset_fingerprint=dataset_hash,
                expected_split_identity=split_identity,
            )
            validation_collection = verify_shard_collection(
                validation_path,
                budget=budget,
                expected_dataset_fingerprint=dataset_hash,
                expected_split_identity=split_identity,
            )
            if (
                train_collection.partition_identity != expected_train
                or validation_collection.partition_identity != expected_validation
                or train_collection.partition_role != "train"
                or validation_collection.partition_role != "validation"
            ):
                raise ValueError("verified shard identities differ from run evidence")
            replay_args = [
                "--train-shards",
                str(train_path),
                "--validation-shards",
                str(validation_path),
                "--split-identity",
                split_identity,
                "--partition-identity",
                str(run_info["partition_identity"]),
                "--expected-train-source-identity",
                expected_train,
                "--expected-validation-source-identity",
                expected_validation,
                "--plan-identity",
                str(plan["plan_identity"]),
            ]
        except (OSError, KeyError, ValueError, TypeError) as exc:
            return _report(
                requested=tier,
                achieved=None,
                status="missing_evidence",
                package=root,
                checks=checks
                + [
                    _check(
                        "replay.shards",
                        "missing_evidence",
                        "Original verified train/validation shards are unavailable "
                        f"or inconsistent ({type(exc).__name__})",
                    )
                ],
            )
    with tempfile.TemporaryDirectory(prefix="glassbox-verify-") as temporary:
        output = Path(temporary) / "reproduction"
        command = [
            sys.executable,
            "-B",
            str(script),
            "--data",
            str(data_path),
            "--out",
            str(output),
            "--threads",
            str(budget.threads),
            *replay_args,
        ]
        started = time.perf_counter()
        try:
            with coordinated_operation(settings.home, "verify", budget):
                run = run_subprocess(
                    command,
                    cwd=root / "source",
                    env={"PYTHONDONTWRITEBYTECODE": "1"},
                    timeout=budget.time_minutes * 60,
                    budget=budget,
                )
        except CoordinationError as exc:
            return _report(
                requested=tier,
                achieved=None,
                status="resource_rejected",
                package=root,
                checks=checks
                + [
                    _check(
                        "resource.admission",
                        "resource_rejected",
                        type(exc).__name__,
                    )
                ],
                environment=current_environment,
            )
        except RunnerFailure as exc:
            outcome: VerifyStatus = (
                "resource_rejected"
                if exc.reason.value in {"MEMORY_LIMIT", "TIMEOUT"}
                else "execution_error"
            )
            return _report(
                requested=tier,
                achieved=None,
                status=outcome,
                package=root,
                checks=checks
                + [_check("replay.generated_script", outcome, exc.reason.value)],
                environment=current_environment,
                reproduction={"elapsed_seconds": time.perf_counter() - started},
            )
        except Exception as exc:
            return _report(
                requested=tier,
                achieved=None,
                status="execution_error",
                package=root,
                checks=checks
                + [
                    _check(
                        "replay.generated_script", "execution_error", type(exc).__name__
                    )
                ],
                environment=current_environment,
            )
        if run.exit_code != 0:
            return _report(
                requested=tier,
                achieved=None,
                status="execution_error",
                package=root,
                checks=checks
                + [
                    _check(
                        "replay.generated_script",
                        "execution_error",
                        f"Generated script exited with code {run.exit_code}",
                    )
                ],
                environment=current_environment,
                reproduction={"exit_code": run.exit_code},
            )
        original_metrics = _strict_json(root / "metrics.json").get("validation", {})
        reproduced_metrics = _strict_json(output / "metrics.json").get("validation", {})
        tolerance = {"T1": 0.0, "T2": 1e-10, "T3": 0.05}[tier]
        comparisons = _compare_metrics(original_metrics, reproduced_metrics, tolerance)
        metrics_passed = bool(comparisons) and all(
            item["passed"] for item in comparisons
        )
        checks.append(
            {
                "id": "comparison.validation_metrics",
                "result": "passed" if metrics_passed else "failed",
                "evidence": {"tolerance_relative": tolerance, "metrics": comparisons},
            }
        )
        preview_path = (
            full_reference
            if full_reference.is_file()
            else root / "metadata" / "validation-predictions-sample.parquet"
        )
        reproduced_preview = output / "predictions_validation_sample.parquet"
        reproduced_full = output / "predictions_validation.parquet"
        reproduced_reference = (
            reproduced_full if full_reference.is_file() else reproduced_preview
        )
        if preview_path.is_file() and reproduced_reference.is_file():
            if preview_path == full_reference:
                prediction_check = _compare_prediction_files(
                    preview_path,
                    reproduced_reference,
                    tolerance,
                    exact=tier == "T1",
                    task=model_task if isinstance(model_task, str) else None,
                    t2_binary_score=tier == "T2"
                    and model_task == "binary_classification",
                )
            else:
                prediction_check = _compare_previews(
                    preview_path,
                    reproduced_reference,
                    tolerance,
                    task=model_task if isinstance(model_task, str) else None,
                    t2_binary_score=tier == "T2"
                    and model_task == "binary_classification",
                )
            checks.append(prediction_check)
            passed = _reproduction_comparisons_pass(metrics_passed, prediction_check)
        else:
            prediction_check = _check(
                "comparison.prediction_preview",
                "missing_evidence",
                "Packaged or reproduced validation prediction preview is unavailable",
            )
            checks.append(prediction_check)
            passed = False
        final_status: VerifyStatus = "passed" if passed else "failed"
        return _report(
            requested=tier,
            achieved=tier if passed else None,
            status=final_status,
            package=root,
            checks=checks,
            environment={
                "recorded": {
                    key: expected_environment.get(key)
                    for key in (
                        "python",
                        "platform",
                        "packages",
                        "threads",
                        "seed",
                    )
                },
                "current": current_environment,
                "differences": _environment_differences(
                    expected_environment, current_environment
                ),
            },
            reproduction={
                "elapsed_seconds": time.perf_counter() - started,
                "peak_process_tree_rss_mb": run.peak_rss_mb,
                "generated_script": "source/training.py",
                "comparison_policy": _prediction_comparison_policy(
                    tolerance=tolerance,
                    exact=tier == "T1",
                    task=model_task if isinstance(model_task, str) else None,
                    t2_binary_score=tier == "T2"
                    and model_task == "binary_classification",
                ),
            },
            comparison={
                "validation_metrics": comparisons,
                "prediction_check": checks[-1],
            },
            resource_measurements={
                "peak_process_tree_rss_mb": run.peak_rss_mb,
                "wall_seconds": run.wall_seconds,
            },
        )


def _reproduction_comparisons_pass(
    metrics_passed: bool, prediction_check: dict[str, Any]
) -> bool:
    """Require both the metric and applicable prediction comparisons to pass."""
    return metrics_passed and prediction_check.get("result") == "passed"


def _compare_metrics(
    expected: dict[str, Any], actual: dict[str, Any], tolerance: float
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for name, expected_value in sorted(expected.items()):
        actual_value = actual.get(name)
        if (
            isinstance(expected_value, (int, float))
            and not isinstance(expected_value, bool)
            and isinstance(actual_value, (int, float))
        ):
            difference = abs(float(expected_value) - float(actual_value))
            allowed = (
                0.0
                if tolerance == 0.0
                else max(1e-12, abs(float(expected_value)) * tolerance)
            )
            result.append(
                {
                    "metric": name,
                    "expected": expected_value,
                    "reproduced": actual_value,
                    "absolute_difference": difference,
                    "allowed_difference": allowed,
                    "passed": difference <= allowed,
                }
            )
    return result


def _compare_previews(
    expected_path: Path,
    actual_path: Path,
    tolerance: float,
    *,
    task: str | None = None,
    t2_binary_score: bool = False,
) -> dict[str, Any]:
    import numpy as np
    import pyarrow.parquet as pq

    expected_table = pq.read_table(expected_path)
    actual_table = pq.read_table(actual_path)
    if (
        expected_table.schema != actual_table.schema
        or expected_table.num_rows != actual_table.num_rows
    ):
        return _check(
            "comparison.prediction_preview",
            "failed",
            "Prediction preview schemas or row counts differ",
        )
    max_difference = 0.0
    max_relative_difference = 0.0
    column_evidence: list[dict[str, Any]] = []
    for name in expected_table.column_names:
        left = expected_table[name].to_numpy(zero_copy_only=False)
        right = actual_table[name].to_numpy(zero_copy_only=False)
        policy = _prediction_column_policy(
            name,
            tolerance=tolerance,
            task=task,
            exact=False,
            t2_binary_score=t2_binary_score,
        )
        try:
            finite = np.all(np.isfinite(left)) and np.all(np.isfinite(right))
        except (TypeError, ValueError):
            if not np.array_equal(left, right):
                return {
                    "id": "comparison.prediction_preview",
                    "result": "failed",
                    "evidence": {
                        "column": name,
                        "reason": "values differ or use an unsupported dtype",
                        "policy": policy,
                    },
                }
            column_evidence.append(
                {
                    "column": name,
                    "policy": policy,
                    "maximum_absolute_difference": None,
                    "maximum_relative_difference": None,
                }
            )
            continue
        if not finite:
            return _check(
                "comparison.prediction_preview",
                "failed",
                f"Prediction column {name!r} contains non-finite values",
            )
        matches = (
            np.array_equal(left, right)
            if policy["mode"] == "exact"
            else np.allclose(
                left,
                right,
                rtol=float(policy["rtol"]),
                atol=float(policy["atol"]),
                equal_nan=False,
            )
        )
        if not matches:
            return {
                "id": "comparison.prediction_preview",
                "result": "failed",
                "evidence": {
                    "column": name,
                    "reason": "values differ",
                    "policy": policy,
                    "maximum_absolute_difference": _maximum_absolute_difference(
                        left, right
                    ),
                    "maximum_relative_difference": _maximum_relative_difference(
                        left, right, float(policy.get("atol", 1e-12))
                    ),
                },
            }
        maximum_absolute = _maximum_absolute_difference(left, right)
        max_difference = max(max_difference, maximum_absolute or 0.0)
        column_max_relative = _maximum_relative_difference(
            left, right, float(policy.get("atol", 1e-12))
        )
        if column_max_relative is not None:
            max_relative_difference = max(max_relative_difference, column_max_relative)
        column_evidence.append(
            {
                "column": name,
                "policy": policy,
                "maximum_absolute_difference": maximum_absolute,
                "maximum_relative_difference": column_max_relative,
            }
        )
    return {
        "id": "comparison.prediction_preview",
        "result": "passed",
        "evidence": {
            "rows": expected_table.num_rows,
            "columns": expected_table.column_names,
            "maximum_absolute_difference": max_difference,
            "maximum_relative_difference": max_relative_difference,
            "columns_checked": column_evidence,
            "policy": _prediction_comparison_policy(
                tolerance=tolerance,
                exact=False,
                task=task,
                t2_binary_score=t2_binary_score,
            ),
        },
    }


def _compare_prediction_files(
    expected_path: Path,
    actual_path: Path,
    tolerance: float,
    *,
    exact: bool,
    task: str | None = None,
    t2_binary_score: bool = False,
) -> dict[str, Any]:
    """Compare complete prediction artifacts one bounded Arrow batch at a time."""
    import numpy as np
    import pyarrow.parquet as pq

    expected = pq.ParquetFile(expected_path)
    actual = pq.ParquetFile(actual_path)
    if (
        expected.schema_arrow != actual.schema_arrow
        or expected.metadata.num_rows != actual.metadata.num_rows
    ):
        return _check(
            "comparison.validation_predictions",
            "failed",
            "Full prediction schemas or row counts differ",
        )
    maximum_difference = 0.0
    maximum_relative_difference = 0.0
    maximum_score_difference = 0.0
    maximum_score_relative_difference = 0.0
    column_evidence: dict[str, dict[str, Any]] = {}
    compared_rows = 0
    expected_batches = expected.iter_batches(batch_size=65_536)
    actual_batches = actual.iter_batches(batch_size=65_536)
    while True:
        try:
            expected_batch = next(expected_batches)
        except StopIteration:
            try:
                next(actual_batches)
            except StopIteration:
                break
            return _check(
                "comparison.validation_predictions",
                "failed",
                "Reproduced prediction artifact has extra batches",
            )
        try:
            actual_batch = next(actual_batches)
        except StopIteration:
            return _check(
                "comparison.validation_predictions",
                "failed",
                "Reproduced prediction artifact ended early",
            )
        if expected_batch.num_rows != actual_batch.num_rows:
            return _check(
                "comparison.validation_predictions",
                "failed",
                "Prediction batch row counts differ",
            )
        for name in expected_batch.schema.names:
            left = expected_batch.column(name).to_numpy(zero_copy_only=False)
            right = actual_batch.column(name).to_numpy(zero_copy_only=False)
            policy = _prediction_column_policy(
                name,
                tolerance=tolerance,
                task=task,
                exact=exact,
                t2_binary_score=t2_binary_score,
            )
            try:
                if not np.all(np.isfinite(left)) or not np.all(np.isfinite(right)):
                    return _check(
                        "comparison.validation_predictions",
                        "failed",
                        f"Prediction column {name!r} contains non-finite values",
                    )
            except (TypeError, ValueError):
                pass
            if policy["mode"] == "exact":
                matches = np.array_equal(left, right)
            else:
                try:
                    matches = bool(
                        np.allclose(
                            left,
                            right,
                            rtol=float(policy["rtol"]),
                            atol=float(policy["atol"]),
                            equal_nan=False,
                        )
                    )
                except (TypeError, ValueError):
                    matches = np.array_equal(left, right)
            if not matches:
                try:
                    difference = np.abs(left.astype(float) - right.astype(float))
                    mismatch_difference: float | None = float(
                        np.nanmax(difference, initial=0.0)
                    )
                except (TypeError, ValueError):
                    mismatch_difference = None
                return {
                    "id": "comparison.validation_predictions",
                    "result": "failed",
                    "evidence": {
                        "column": name,
                        "rows_compared": compared_rows,
                        "mismatch_batch_rows": expected_batch.num_rows,
                        "maximum_absolute_difference": mismatch_difference,
                        "maximum_relative_difference": _maximum_relative_difference(
                            left, right, float(policy.get("atol", 1e-12))
                        ),
                        "policy": policy,
                    },
                }
            try:
                difference = np.abs(left.astype(float) - right.astype(float))
                column_maximum = float(np.max(difference, initial=0.0))
                column_relative = _maximum_relative_difference(
                    left, right, float(policy.get("atol", 1e-12))
                )
                maximum_difference = max(maximum_difference, column_maximum)
                if column_relative is not None:
                    maximum_relative_difference = max(
                        maximum_relative_difference, column_relative
                    )
                evidence = column_evidence.setdefault(
                    name,
                    {
                        "policy": policy,
                        "maximum_absolute_difference": 0.0,
                        "maximum_relative_difference": 0.0,
                    },
                )
                evidence["maximum_absolute_difference"] = max(
                    float(evidence["maximum_absolute_difference"]), column_maximum
                )
                if column_relative is not None:
                    evidence["maximum_relative_difference"] = max(
                        float(evidence["maximum_relative_difference"]),
                        column_relative,
                    )
                if name == "score" and t2_binary_score:
                    maximum_score_difference = max(
                        maximum_score_difference, column_maximum
                    )
                    if column_relative is not None:
                        maximum_score_relative_difference = max(
                            maximum_score_relative_difference, column_relative
                        )
            except (TypeError, ValueError):
                pass
        compared_rows += expected_batch.num_rows
    return {
        "id": "comparison.validation_predictions",
        "result": "passed",
        "evidence": {
            "rows": compared_rows,
            "columns": expected.schema_arrow.names,
            "maximum_absolute_difference": maximum_difference,
            "maximum_relative_difference": maximum_relative_difference,
            "maximum_score_absolute_difference": maximum_score_difference
            if t2_binary_score
            else None,
            "maximum_score_relative_difference": maximum_score_relative_difference
            if t2_binary_score
            else None,
            "columns_checked": column_evidence,
            "exact": exact,
            "policy": _prediction_comparison_policy(
                tolerance=tolerance,
                exact=exact,
                task=task,
                t2_binary_score=t2_binary_score,
            ),
            "batch_rows": 65_536,
        },
    }


def _prediction_column_policy(
    name: str,
    *,
    tolerance: float,
    task: str | None,
    exact: bool,
    t2_binary_score: bool,
) -> dict[str, Any]:
    if exact or (task in _CLASSIFICATION_TASKS and name in {"actual", "predicted"}):
        return {"mode": "exact"}
    if t2_binary_score and task == "binary_classification" and name == "score":
        return {
            "mode": "allclose",
            "rtol": T2_BINARY_SCORE_RTOL,
            "atol": T2_BINARY_SCORE_ATOL,
            "policy_version": T2_BINARY_SCORE_POLICY_VERSION,
        }
    return {"mode": "allclose", "rtol": tolerance, "atol": 1e-12}


def _prediction_comparison_policy(
    *, tolerance: float, exact: bool, task: str | None, t2_binary_score: bool
) -> dict[str, Any]:
    binary_score_allowed = t2_binary_score and task == "binary_classification"
    return {
        "version": T2_BINARY_SCORE_POLICY_VERSION
        if binary_score_allowed
        else "glassbox.predictions.exact-v1"
        if exact
        else "glassbox.predictions.tolerance-v1",
        "task": task,
        "label_columns_exact": ["actual", "predicted"]
        if task in _CLASSIFICATION_TASKS
        else [],
        "binary_score": {
            "column": "score",
            "rtol": T2_BINARY_SCORE_RTOL,
            "atol": T2_BINARY_SCORE_ATOL,
        }
        if binary_score_allowed
        else None,
        "default_numeric": {
            "rtol": 0.0 if exact else tolerance,
            "atol": 0.0 if exact else 1e-12,
        },
    }


def _maximum_absolute_difference(left: Any, right: Any) -> float | None:
    import numpy as np

    try:
        difference = np.abs(left.astype(float) - right.astype(float))
    except (AttributeError, TypeError, ValueError):
        return None
    return float(np.max(difference, initial=0.0))


def _maximum_relative_difference(
    left: Any, right: Any, absolute_floor: float
) -> float | None:
    import numpy as np

    try:
        expected = np.abs(left.astype(float))
        difference = np.abs(left.astype(float) - right.astype(float))
    except (AttributeError, TypeError, ValueError):
        return None
    denominator = np.maximum(expected, absolute_floor)
    return float(np.max(difference / denominator, initial=0.0))


def _environment(recorded: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    from importlib import metadata

    versions: dict[str, str] = {}
    for package in recorded.get("packages", {}):
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = "missing"
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "system": platform.system(),
        "architecture": platform.machine(),
        "packages": versions,
        "threads": config.get("budget", {}).get("threads"),
        "seed": config.get("seed"),
    }


def _same_environment(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    return (
        expected.get("python") == actual.get("python")
        and expected.get("platform") == actual.get("platform")
        and expected.get("packages") == actual.get("packages")
        and expected.get("threads") == actual.get("threads")
        and expected.get("seed") == actual.get("seed")
    )


def _environment_differences(
    expected: dict[str, Any], actual: dict[str, Any]
) -> dict[str, Any]:
    return {
        field: {"recorded": expected.get(field), "current": actual.get(field)}
        for field in ("python", "platform", "packages", "threads", "seed")
        if expected.get(field) != actual.get(field)
    }


def _strict_json(path: Path) -> Any:
    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("metadata JSON exceeds the 32 MiB parsing limit")

    def reject_constant(value: str) -> None:
        raise ValueError(f"non-finite JSON number: {value}")

    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=pairs,
        parse_constant=reject_constant,
    )


def _check(identifier: str, result: str, reason: str) -> dict[str, Any]:
    return {"id": identifier, "result": result, "evidence": {"reason": reason}}


def _report(
    *,
    requested: str,
    achieved: str | None,
    status: VerifyStatus,
    package: Path,
    checks: list[dict[str, Any]],
    environment: dict[str, Any] | None = None,
    reproduction: dict[str, Any] | None = None,
    comparison: dict[str, Any] | None = None,
    resource_measurements: dict[str, Any] | None = None,
    limitations: list[str] | None = None,
) -> dict[str, Any]:
    manifest_digest = None
    manifest_path = package / "manifest.json"
    if manifest_path.is_file():
        manifest_digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    return {
        "schema_version": 1,
        "requested_tier": requested,
        "achieved_tier": achieved,
        "status": status,
        "package_identity": manifest_digest,
        "checks": checks,
        "environment": environment or {},
        "reproduction": reproduction or {},
        "comparison": comparison or {},
        "resource_measurements": resource_measurements or {},
        "limitations": limitations or [],
    }

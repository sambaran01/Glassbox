"""Paired, generated-script training benchmark for provenance overhead.

The no-capture side uses a benchmark-only ``sitecustomize`` hook in the child
process. It does not change the generated training source or any Glassbox
production setting. Both sides execute the same generated script, approved
plan, data, split seed, model, and process budget. The control does not publish
verified model packages and its empty provenance outputs must not be treated as
execution evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import statistics
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from typer.testing import CliRunner

from benchmarks.harness import measure_subprocess
from glassbox.artifacts.plan_aware_codegen import generate_approved_sources
from glassbox.artifacts.training_ir import compile_training_ir
from glassbox.cli.main import app
from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.experiments.run_experiment import _combined_memory
from glassbox.modeling.trainers import default_registry
from glassbox.orchestration.coordinator import require_estimated_headroom
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.plans.schema import load_plan, plan_identity
from glassbox.profiling.models import DatasetProfile
from glassbox.storage.local import LocalDatasetStorage

MIB = 1024 * 1024
REPO_ROOT = Path(__file__).resolve().parents[1]
DISABLED_HOOK = REPO_ROOT / "benchmarks" / "provenance_capture_disabled"


@dataclass(frozen=True)
class Workload:
    name: str
    rows: int
    features: int
    task: str
    model: str


WORKLOADS = (
    Workload("small_classification", 120, 4, "classification", "logistic"),
    Workload("small_regression", 120, 4, "regression", "logistic"),
    Workload("medium_tabular", 10_000, 8, "classification", "logistic"),
    Workload("million_row_classification", 1_000_000, 4, "classification", "logistic"),
)


def _write_dataset(path: Path, workload: Workload, seed: int) -> tuple[str, str]:
    rng = np.random.default_rng(seed)
    features = rng.normal(size=(workload.rows, workload.features)).astype(np.float32)
    values = {
        f"feature_{index}": features[:, index] for index in range(workload.features)
    }
    if workload.task == "classification":
        signal = 1.2 * features[:, 0] - 0.7 * features[:, 1]
        if workload.features > 2:
            signal += 0.35 * features[:, 2]
        labels = np.where(signal + rng.normal(0, 0.35, workload.rows) > 0, "yes", "no")
        values["target"] = labels.tolist()
    else:
        noise = rng.normal(0, 0.2, workload.rows)
        values["target"] = (2.0 * features[:, 0] - 1.5 * features[:, 1] + noise).astype(
            np.float32
        )
    pq.write_table(pa.Table.from_pydict(values), path, compression="zstd")
    return dataset_hash(path), schema_hash(parquet_schema(path))


def _create_plan(
    *, root: Path, workload: Workload, seed: int, memory_gb: float, threads: int
) -> tuple[Path, Path, str, str, str, dict[str, str]]:
    home = root / "h"
    home.mkdir()
    source = root / "d.parquet"
    fingerprint, schema_fingerprint = _write_dataset(source, workload, seed)
    registered = LocalDatasetStorage(home).dataset_path(fingerprint)
    registered.mkdir(parents=True)
    shutil.copyfile(source, registered / "data.parquet")
    metadata = SQLiteMetadataStore(home / "glassbox.db")
    try:
        metadata.register_dataset(
            name=workload.name,
            dataset_hash=fingerprint,
            schema_hash=schema_fingerprint,
            source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            rows=workload.rows,
            columns=workload.features + 1,
            size_bytes=source.stat().st_size,
            storage_uri=str(registered),
        )
    finally:
        metadata.close()

    environment = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_JOB_BACKEND": "sqlite",
        "GLASSBOX_MEMORY_GB": str(memory_gb),
        "GLASSBOX_THREADS": str(threads),
        "GLASSBOX_TIME_MINUTES": "5",
    }
    plan_path = root / "p.yaml"
    runner = CliRunner()
    planned = runner.invoke(
        app,
        [
            "plan",
            fingerprint[:12],
            "--target",
            "target",
            "--model",
            workload.model,
            "--training-mode",
            "in_memory",
            "--seed",
            str(seed),
            "--memory-gb",
            str(memory_gb),
            "--threads",
            str(threads),
            "--time-minutes",
            "5",
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        env=environment,
    )
    if planned.exit_code != 0:
        raise RuntimeError(
            f"plan generation failed for {workload.name}: {planned.output} "
            f"{planned.exception!r}"
        )
    approved = runner.invoke(
        app, ["plan-approve", str(plan_path), "--quiet"], env=environment
    )
    if approved.exit_code != 0:
        raise RuntimeError(
            f"plan approval failed for {workload.name}: {approved.output}"
        )
    return source, home, fingerprint, schema_fingerprint, str(plan_path), environment


def _load_profile(home: Path, fingerprint: str) -> DatasetProfile:
    for path in sorted((home / "analyses").rglob("*.json")):
        try:
            profile = DatasetProfile.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            continue
        if profile.dataset_hash == fingerprint:
            return profile
    raise RuntimeError("the registered dataset profile is unavailable for admission")


def _write_generated_source(
    *, root: Path, plan_path: Path, model_name: str
) -> tuple[Path, str, str, str]:
    plan = load_plan(plan_path)
    plan_hash = plan_identity(plan)
    trainer = default_registry().get(model_name)
    ir = compile_training_ir(plan, model_name)
    sources, config_json, generator_record = generate_approved_sources(ir, trainer)
    source_dir = root / "source"
    source_dir.mkdir()
    for name, source in sources.items():
        target = source_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.encode("utf-8"))
    (source_dir / "config.json").write_bytes(config_json.encode("utf-8"))
    script_path = source_dir / "training.py"
    script_hash = hashlib.sha256(script_path.read_bytes()).hexdigest()
    if script_hash != generator_record["training_sha256"]:
        raise RuntimeError("generated source hash differs from generator record")
    return source_dir, plan_hash, ir.identity, script_hash


def _directory_size(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                continue
    return total


def _run_measured(
    *,
    source_dir: Path,
    data_path: Path,
    output_dir: Path,
    plan_hash: str,
    ir_identity: str,
    script_hash: str,
    run_id: str,
    enabled: bool,
    hook_dir: Path,
    base_pythonpath: str,
    estimated_peak_bytes: int,
    home: Path,
) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"benchmark output path already exists: {output_dir}")
    require_estimated_headroom(
        estimated_peak_bytes,
        "paired provenance training benchmark",
        home=home,
    )
    output_dir.mkdir(parents=True)
    command = [
        sys.executable,
        "-B",
        str(source_dir / "training.py"),
        "--data",
        str(data_path),
        "--out",
        str(output_dir),
        "--threads",
        "1",
        "--plan-identity",
        plan_hash,
        "--training-run-id",
        run_id,
        "--expected-script-sha256",
        script_hash,
        "--canonical-ir-identity",
        ir_identity,
    ]
    pythonpath = base_pythonpath
    if not enabled:
        pythonpath = os.pathsep.join((str(hook_dir), str(source_dir), base_pythonpath))
    old_pythonpath = os.environ.get("PYTHONPATH")
    old_mode = os.environ.get("GLASSBOX_PROVENANCE_BENCHMARK_CAPTURE")
    old_marker = os.environ.get("GLASSBOX_PROVENANCE_BENCHMARK_HOOK_MARKER")
    hook_marker = home.parent / f"{run_id}.hook-loaded"
    os.environ["PYTHONPATH"] = pythonpath
    if enabled:
        os.environ.pop("GLASSBOX_PROVENANCE_BENCHMARK_CAPTURE", None)
        os.environ.pop("GLASSBOX_PROVENANCE_BENCHMARK_HOOK_MARKER", None)
    else:
        os.environ["GLASSBOX_PROVENANCE_BENCHMARK_CAPTURE"] = "disabled"
        os.environ["GLASSBOX_PROVENANCE_BENCHMARK_HOOK_MARKER"] = str(hook_marker)

    stop = threading.Event()
    disk_samples: list[int] = []

    def sample_output_size() -> None:
        while not stop.is_set():
            disk_samples.append(_directory_size(output_dir))
            stop.wait(0.025)

    sampler = threading.Thread(target=sample_output_size, daemon=True)
    try:
        sampler.start()
        measured = measure_subprocess(command, cwd=source_dir)
    finally:
        stop.set()
        if sampler.ident is not None:
            sampler.join(timeout=2)
        if old_pythonpath is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = old_pythonpath
        if old_mode is None:
            os.environ.pop("GLASSBOX_PROVENANCE_BENCHMARK_CAPTURE", None)
        else:
            os.environ["GLASSBOX_PROVENANCE_BENCHMARK_CAPTURE"] = old_mode
        if old_marker is None:
            os.environ.pop("GLASSBOX_PROVENANCE_BENCHMARK_HOOK_MARKER", None)
        else:
            os.environ["GLASSBOX_PROVENANCE_BENCHMARK_HOOK_MARKER"] = old_marker

    hook_loaded = hook_marker.is_file()
    if hook_marker.exists():
        hook_marker.unlink()
    if not enabled and not hook_loaded:
        raise RuntimeError("benchmark capture-disable startup hook did not load")

    if measured.exit_code != 0:
        raise RuntimeError(
            f"generated benchmark run failed ({measured.exit_code}): "
            f"{measured.stderr_tail[-4000:]} {measured.stdout_tail[-1000:]}"
        )
    metrics_path = output_dir / "metrics.json"
    predictions_path = output_dir / "predictions_validation.parquet"
    run_info_path = output_dir / "run_info.json"
    features_path = output_dir / "features.json"
    for path in (metrics_path, predictions_path, run_info_path, features_path):
        if not path.is_file():
            raise RuntimeError(f"generated benchmark omitted {path.name}")
    provenance_names = (
        "split-assignments.bin",
        "pipeline-events.jsonl",
        "split-provenance.json",
    )
    provenance_sizes = {
        name: (output_dir / name).stat().st_size if (output_dir / name).is_file() else 0
        for name in provenance_names
    }
    if enabled and any(size == 0 for size in provenance_sizes.values()):
        raise RuntimeError(
            f"capture-enabled run omitted a provenance artifact: {provenance_sizes}"
        )
    if not enabled and any(provenance_sizes.values()):
        raise RuntimeError(
            f"benchmark control wrote provenance artifacts: {provenance_sizes}"
        )
    provenance_bytes = sum(provenance_sizes.values())
    return {
        "capture": "enabled" if enabled else "disabled",
        "process_tree_wall_seconds": measured.wall_seconds,
        "in_script_total_seconds": json.loads(
            run_info_path.read_text(encoding="utf-8")
        )["seconds"]["total"],
        "process_tree_peak_rss_mb": measured.peak_rss_mb,
        "process_tree_cpu_seconds": measured.cpu_seconds,
        "process_tree_cpu_utilization": measured.cpu_utilization,
        "temporary_disk_peak_bytes": max(
            disk_samples, default=_directory_size(output_dir)
        ),
        "output_artifact_bytes": _directory_size(output_dir),
        "provenance_artifact_bytes": provenance_bytes,
        "provenance_artifact_sizes_bytes": provenance_sizes,
        "metrics": json.loads(metrics_path.read_text(encoding="utf-8")),
        "predictions_path": str(predictions_path),
        "features": json.loads(features_path.read_text(encoding="utf-8")),
        "run_info": json.loads(run_info_path.read_text(encoding="utf-8")),
        "training_rows_used": json.loads(run_info_path.read_text(encoding="utf-8"))[
            "rows_used"
        ],
        "run_id": run_id,
        "config_json_sha256": hashlib.sha256(
            (source_dir / "config.json").read_bytes()
        ).hexdigest(),
        "host_available_before_bytes": measured.host_available_before_bytes,
        "host_minimum_available_bytes": measured.minimum_host_available_bytes,
        "host_available_after_bytes": measured.host_available_after_bytes,
        "split_identity": json.loads(run_info_path.read_text(encoding="utf-8"))[
            "partition_identity"
        ],
        "dataset_fingerprint": dataset_hash(data_path),
        "training_script_sha256": hashlib.sha256(
            (source_dir / "training.py").read_bytes()
        ).hexdigest(),
    }


def _assert_json_equivalent(left: Any, right: Any, path: str = "metrics") -> float:
    if isinstance(left, dict) and isinstance(right, dict):
        if left.keys() != right.keys():
            raise AssertionError(f"{path} keys differ")
        return max(
            (
                _assert_json_equivalent(left[key], right[key], f"{path}.{key}")
                for key in left
            ),
            default=0.0,
        )
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            raise AssertionError(f"{path} lengths differ")
        return max(
            (
                _assert_json_equivalent(a, b, f"{path}[{index}]")
                for index, (a, b) in enumerate(zip(left, right, strict=True))
            ),
            default=0.0,
        )
    if isinstance(left, (int, float)) and not isinstance(left, bool):
        if not isinstance(right, (int, float)) or isinstance(right, bool):
            raise AssertionError(f"{path} types differ")
        delta = abs(float(left) - float(right))
        if not math.isclose(float(left), float(right), rel_tol=1e-12, abs_tol=1e-12):
            raise AssertionError(f"{path} differs by {delta}")
        return delta
    if left != right:
        raise AssertionError(f"{path} values differ")
    return 0.0


def _summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    wall = [float(item["process_tree_wall_seconds"]) for item in records]
    in_script = [float(item["in_script_total_seconds"]) for item in records]
    rss = [float(item["process_tree_peak_rss_mb"]) for item in records]
    cpu = [float(item["process_tree_cpu_seconds"]) for item in records]
    disk = [int(item["temporary_disk_peak_bytes"]) for item in records]
    output = [int(item["output_artifact_bytes"]) for item in records]
    provenance = [int(item["provenance_artifact_bytes"]) for item in records]
    return {
        "repetitions": len(records),
        "process_tree_wall_seconds_median": statistics.median(wall),
        "process_tree_wall_seconds_min": min(wall),
        "process_tree_wall_seconds_max": max(wall),
        "process_tree_wall_seconds_stdev": statistics.stdev(wall)
        if len(wall) > 1
        else 0.0,
        "in_script_total_seconds_median": statistics.median(in_script),
        "in_script_total_seconds_stdev": (
            statistics.stdev(in_script) if len(in_script) > 1 else 0.0
        ),
        "process_tree_peak_rss_mb_median": statistics.median(rss),
        "process_tree_peak_rss_mb_max": max(rss),
        "process_tree_cpu_seconds_median": statistics.median(cpu),
        "host_available_before_bytes_median": statistics.median(
            int(item["host_available_before_bytes"]) for item in records
        ),
        "host_minimum_available_bytes": min(
            int(item["host_minimum_available_bytes"]) for item in records
        ),
        "host_available_after_bytes_median": statistics.median(
            int(item["host_available_after_bytes"]) for item in records
        ),
        "temporary_disk_peak_bytes_median": statistics.median(disk),
        "output_artifact_bytes_median": statistics.median(output),
        "provenance_artifact_bytes_median": statistics.median(provenance),
    }


def _run_workload(
    workload: Workload, *, repetitions: int, memory_gb: float, seed: int
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=".h3e-bench-", dir=REPO_ROOT) as temp_name:
        root = Path(temp_name)
        data_path, home, fingerprint, _, plan_path_text, _ = _create_plan(
            root=root,
            workload=workload,
            seed=seed,
            memory_gb=memory_gb,
            threads=1,
        )
        plan_path = Path(plan_path_text)
        source_dir, plan_hash, ir_identity, script_hash = _write_generated_source(
            root=root, plan_path=plan_path, model_name=workload.model
        )
        plan = load_plan(plan_path)
        trainer = default_registry().get(workload.model)
        ir = compile_training_ir(plan, workload.model)
        profile = _load_profile(home, fingerprint)
        fit_rows = int(ir.execution_config.sample_rows or profile.rows)
        estimated_peak = _combined_memory(
            ir.preprocessing,
            trainer,
            ir.model,
            fit_rows,
            profile,
            ir.feature_engineering,
        )
        base_pythonpath = os.pathsep.join((str(source_dir), str(REPO_ROOT / "src")))
        records: dict[str, list[dict[str, Any]]] = {"enabled": [], "disabled": []}
        for repetition in range(repetitions):
            variants = (
                ("enabled", "disabled")
                if repetition % 2 == 0
                else ("disabled", "enabled")
            )
            for variant in variants:
                capture_enabled = variant == "enabled"
                run_id = f"{workload.name}-rep-{repetition}-{variant}"
                output_dir = root / "runs" / f"{repetition}-{variant}"
                result = _run_measured(
                    source_dir=source_dir,
                    data_path=data_path,
                    output_dir=output_dir,
                    plan_hash=plan_hash,
                    ir_identity=ir_identity,
                    script_hash=script_hash,
                    run_id=run_id,
                    enabled=capture_enabled,
                    hook_dir=DISABLED_HOOK,
                    base_pythonpath=base_pythonpath,
                    estimated_peak_bytes=estimated_peak,
                    home=home,
                )
                records[variant].append(result)

        metrics_delta = 0.0
        for enabled_record, disabled_record in zip(
            records["enabled"], records["disabled"], strict=True
        ):
            if (
                enabled_record["training_script_sha256"]
                != disabled_record["training_script_sha256"]
            ):
                raise AssertionError(
                    "paired runs used different generated training scripts"
                )
            if (
                enabled_record["config_json_sha256"]
                != disabled_record["config_json_sha256"]
            ):
                raise AssertionError(
                    "paired runs used different runtime configurations"
                )
            if (
                enabled_record["dataset_fingerprint"]
                != disabled_record["dataset_fingerprint"]
            ):
                raise AssertionError("paired runs used different datasets")
            if enabled_record["split_identity"] != disabled_record["split_identity"]:
                raise AssertionError("paired runs used different split identities")
            if (
                enabled_record["training_rows_used"]
                != disabled_record["training_rows_used"]
            ):
                raise AssertionError("paired runs used different training row counts")
            if (
                enabled_record["run_info"]["partition_rows"]
                != disabled_record["run_info"]["partition_rows"]
            ):
                raise AssertionError("paired runs used different partition membership")
            if enabled_record["features"] != disabled_record["features"]:
                raise AssertionError("paired runs changed feature schema")
            metrics_delta = max(
                metrics_delta,
                _assert_json_equivalent(
                    enabled_record["metrics"], disabled_record["metrics"]
                ),
            )
            if not pq.read_table(enabled_record["predictions_path"]).equals(
                pq.read_table(disabled_record["predictions_path"])
            ):
                raise AssertionError(
                    "paired runs produced different validation predictions"
                )

        enabled_summary = _summary(records["enabled"])
        disabled_summary = _summary(records["disabled"])
        disabled_median = float(disabled_summary["process_tree_wall_seconds_median"])
        enabled_median = float(enabled_summary["process_tree_wall_seconds_median"])
        overhead = 100.0 * (enabled_median - disabled_median) / disabled_median
        disabled_script_median = float(
            disabled_summary["in_script_total_seconds_median"]
        )
        enabled_script_median = float(enabled_summary["in_script_total_seconds_median"])
        script_overhead = (
            100.0
            * (enabled_script_median - disabled_script_median)
            / disabled_script_median
        )
        return {
            "workload": workload.name,
            "rows": workload.rows,
            "features": workload.features,
            "task": workload.task,
            "model": workload.model,
            "training_mode": "in_memory",
            "dataset_fingerprint": fingerprint,
            "plan_identity": plan_hash,
            "training_script_sha256": script_hash,
            "canonical_ir_identity": ir_identity,
            "config_json_sha256": hashlib.sha256(
                (source_dir / "config.json").read_bytes()
            ).hexdigest(),
            "training_rows_used": records["enabled"][0]["training_rows_used"],
            "partition_rows": records["enabled"][0]["run_info"]["partition_rows"],
            "estimated_peak_bytes": estimated_peak,
            "resource_admission": "passed before every run",
            "provenance_enabled": enabled_summary,
            "provenance_disabled": disabled_summary,
            "runtime_overhead_percent": overhead,
            "in_script_runtime_overhead_percent": script_overhead,
            "prediction_equivalence": "exact Parquet table equality",
            "metrics_max_absolute_delta": metrics_delta,
            "split_identity_equivalent": True,
            "feature_schema_equivalent": True,
            "repetition_order": "alternated enabled/disabled per repetition",
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--memory-gb", type=float, default=2.0)
    parser.add_argument("--seed", type=int, default=714)
    parser.add_argument(
        "--workloads", nargs="+", choices=[item.name for item in WORKLOADS]
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repetitions < 2:
        parser.error("--repetitions must be at least 2 to report variability")
    if args.memory_gb <= 0:
        parser.error("--memory-gb must be positive")
    selected = [
        item for item in WORKLOADS if not args.workloads or item.name in args.workloads
    ]
    results = [
        _run_workload(
            workload,
            repetitions=args.repetitions,
            memory_gb=args.memory_gb,
            seed=args.seed,
        )
        for workload in selected
    ]
    report = {
        "benchmark": "generated-training-provenance-overhead-v1",
        "benchmark_only_capture_disable": True,
        "provenance_trust": "disabled outputs are not verified artifacts",
        "measurement_method": (
            "process-tree wall/RSS/CPU; output-directory disk sampling every 25ms"
        ),
        "admission": (
            "existing Glassbox estimated-headroom guard before every measured run"
        ),
        "repetitions": args.repetitions,
        "resource_budget_memory_gb": args.memory_gb,
        "selected_workloads": [item.name for item in selected],
        "workloads": results,
        "out_of_core": (
            "not measured: coordinator-produced shard inputs are required for the "
            "generated OOC path"
        ),
        "one_million_rows": (
            "measured"
            if any(item.rows == 1_000_000 for item in selected)
            else "not selected"
        ),
    }
    encoded = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

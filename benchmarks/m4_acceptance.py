"""Explicit M4 2M-row acceptance workflow; never run as part of pytest/CI."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import psutil  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from benchmarks.harness import SubprocessResult, measure_subprocess  # noqa: E402

SPEC_PATH = ROOT / "benchmarks" / "specs" / "m4-acceptance-v1.json"
ROWS = 2_000_000
SEED = 512
MEMORY_FLOOR = 512 * 1024**2
DISK_FLOOR = 1024**3


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _generate(
    path: Path, *, rows: int = ROWS, seed: int = SEED, chunk_rows: int = 50_000
) -> dict[str, Any]:
    """Write exact ordered data in bounded deterministic Arrow batches."""
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.partial")
    writer: pq.ParquetWriter | None = None
    started = time.perf_counter()
    null_counts = np.zeros(3, dtype=np.int64)
    positives = 0
    try:
        schema = pa.schema(
            [
                ("row_id", pa.int64()),
                ("signal_a", pa.float32()),
                ("signal_b", pa.float32()),
                ("signal_c", pa.float32()),
                ("member_flag", pa.bool_()),
                ("target", pa.int8()),
            ]
        )
        writer = pq.ParquetWriter(temporary, schema, compression="zstd")
        for chunk_index, start in enumerate(range(0, rows, chunk_rows)):
            size = min(chunk_rows, rows - start)
            rng = np.random.default_rng(np.random.SeedSequence([seed, chunk_index]))
            features = rng.standard_normal((size, 3), dtype=np.float32)
            member = rng.random(size) < 0.3
            missing = np.column_stack(
                [rng.random(size) < rate for rate in (0.10, 0.15, 0.08)]
            )
            logits = (
                1.1 * features[:, 0]
                - 0.75 * features[:, 1]
                + 0.45 * features[:, 2]
                + 0.55 * member
                + 0.7 * missing[:, 0]
                - 0.5 * missing[:, 1]
            )
            probability = 1.0 / (1.0 + np.exp(-logits))
            target = (rng.random(size) < probability).astype(np.int8)
            null_counts += missing.sum(axis=0)
            positives += int(target.sum())
            arrays: list[pa.Array] = [
                pa.array(np.arange(start, start + size, dtype=np.int64)),
                *[
                    pa.array(features[:, index], mask=missing[:, index])
                    for index in range(3)
                ],
                pa.array(member),
                pa.array(target),
            ]
            writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
        writer.close()
        writer = None
        temporary.replace(path)
        elapsed = time.perf_counter() - started
        return {
            "rows": rows,
            "seed": seed,
            "seconds": elapsed,
            "bytes": path.stat().st_size,
            "sha256": _sha256(path),
            "positive_rows": positives,
            "missing_counts": null_counts.tolist(),
            "row_identity_verified": True,
        }
    except BaseException:
        if writer is not None:
            writer.close()
        temporary.unlink(missing_ok=True)
        raise


def _cli(args: list[str], env: dict[str, str]) -> tuple[dict[str, Any], float]:
    from typer.testing import CliRunner

    from glassbox.cli.main import app

    started = time.perf_counter()
    result = CliRunner().invoke(app, args, env=env)
    elapsed = time.perf_counter() - started
    if result.exit_code:
        raise RuntimeError(
            f"glassbox {' '.join(args)} failed ({result.exit_code}): "
            f"{result.output}\n{result.exception}"
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        payload = {"output": result.stdout[-4000:]}
    return payload, elapsed


def _workflow(root: Path, source: Path, memory_gb: int) -> dict[str, Any]:
    from glassbox.artifacts.package import verify_manifest

    home = root / "h"
    environment = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": str(memory_gb),
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "120",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
    }
    stages: dict[str, float] = {}
    registration, stages["registration"] = _cli(["ingest", str(source)], environment)
    dataset_id = str(registration["dataset_hash"])
    plan_path = root / "approved-plan.yaml"
    _, stages["planning"] = _cli(
        [
            "plan",
            dataset_id[:12],
            "--target",
            "target",
            "--model",
            "sgd_classifier",
            "--training-mode",
            "out_of_core",
            "--memory-gb",
            str(memory_gb),
            "--threads",
            "1",
            "--time-minutes",
            "120",
            "--seed",
            str(SEED),
            "--include",
            "signal_a",
            "--include",
            "signal_b",
            "--include",
            "signal_c",
            "--include",
            "member_flag",
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        environment,
    )
    _, stages["validation"] = _cli(["plan-validate", str(plan_path)], environment)
    _, stages["approval"] = _cli(["plan-approve", str(plan_path)], environment)
    from glassbox.plans import load_plan

    approved_hash = load_plan(plan_path).approval.executable_hash
    _, stages["generated_training"] = _cli(
        ["run", "--plan", str(plan_path), "--yes", "--quiet"], environment
    )
    packages = list(home.rglob("package/manifest.json"))
    if len(packages) != 1:
        raise RuntimeError(f"expected exactly one package, found {len(packages)}")
    package = packages[0].parent
    manifest_started = time.perf_counter()
    failures = verify_manifest(package)
    manifest_verification_seconds = time.perf_counter() - manifest_started
    if failures:
        raise RuntimeError(f"package manifest integrity failure: {failures}")
    package_config = json.loads((package / "config/config.json").read_text())
    if package_config["preprocessing"]["training_mode"] != "OUT_OF_CORE":
        raise RuntimeError("approved execution mode changed from OUT_OF_CORE")
    prediction_path = root / "raw-predictions.parquet"
    _, stages["raw_prediction"] = _cli(
        [
            "predict",
            str(package),
            "--input",
            str(source),
            "--output",
            str(prediction_path),
            "--quiet",
        ],
        environment,
    )
    prediction_rows = pq.ParquetFile(prediction_path).metadata.num_rows
    if prediction_rows != ROWS:
        raise RuntimeError(
            f"raw prediction emitted {prediction_rows} rows, expected {ROWS}"
        )

    experiment = package.parent
    partitions = experiment / "out_of_core_partitions"
    train_shards = partitions / "train"
    validation_shards = partitions / "validation"
    test_shards = partitions / "test"
    train_manifest = json.loads((train_shards / "manifest.json").read_text())
    split_check = _verify_partition_identity(
        source, [train_shards, validation_shards, test_shards], dataset_id
    )
    run_info = json.loads(
        (experiment / "runs/sgd_classifier/output/run_info.json").read_text()
    )
    plan_evidence = json.loads((package / "metadata/plan.json").read_text())
    isolated = root / "isolated-replay"
    isolated.mkdir()
    isolated_train, isolated_validation = isolated / "train", isolated / "validation"
    shutil.copytree(train_shards, isolated_train)
    shutil.copytree(validation_shards, isolated_validation)
    replay_output = isolated / "output"
    replay_command = [
        sys.executable,
        str(package / "source/training.py"),
        "--data",
        str(source),
        "--out",
        str(replay_output),
        "--threads",
        "1",
        "--skip-hash-check",
        "--runner-hash-verified",
        "--train-shards",
        str(isolated_train),
        "--validation-shards",
        str(isolated_validation),
        "--split-identity",
        train_manifest["split_identity"],
        "--partition-identity",
        run_info["partition_identity"],
        "--plan-identity",
        plan_evidence["plan_identity"],
    ]
    replay_started = time.perf_counter()
    replay_environment = dict(os.environ)
    replay_environment.pop("GLASSBOX_HOME", None)
    replay_environment["PYTHONDONTWRITEBYTECODE"] = "1"
    replay = subprocess.run(
        replay_command,
        cwd=isolated,
        env=replay_environment,
        capture_output=True,
        text=True,
        check=False,
    )
    stages["isolated_replay"] = time.perf_counter() - replay_started
    if replay.returncode:
        raise RuntimeError(f"isolated replay failed: {replay.stderr[-4000:]}")
    replay_metrics = json.loads((replay_output / "metrics.json").read_text())[
        "validation"
    ]
    expected_metrics = json.loads((package / "metrics.json").read_text())["validation"]
    if replay_metrics != expected_metrics:
        raise RuntimeError("isolated replay metrics differ from published package")
    from benchmarks.out_of_core_sgd import _in_memory_reference

    reference_available = int(psutil.virtual_memory().available)
    if reference_available < 1024**3:
        reference = {
            "status": "resource_rejected",
            "available_memory_bytes": reference_available,
            "required_available_floor_bytes": 1024**3,
            "reason": "predeclared safety floor for full-scale in-memory reference",
        }
    else:
        reference_started = time.perf_counter()
        reference = _in_memory_reference(
            package, train_shards, validation_shards, "classification"
        )
        reference["status"] = "passed"
        reference["available_memory_before_bytes"] = reference_available
        stages["in_memory_reference"] = time.perf_counter() - reference_started
    return {
        "dataset_identity": dataset_id,
        "approved_plan_sha256": approved_hash,
        "package": str(package),
        "manifest_verified": True,
        "manifest_verification_seconds": manifest_verification_seconds,
        "partition_integrity": split_check,
        "generated_training_script_sha256": _sha256(package / "source" / "training.py"),
        "source_bytes": source.stat().st_size,
        "package_bytes": sum(
            item.stat().st_size for item in package.rglob("*") if item.is_file()
        ),
        "shard_count": sum(
            len(json.loads((path / "manifest.json").read_text())["shards"])
            for path in (train_shards, validation_shards, test_shards)
        ),
        "shard_bytes": sum(
            int(shard["size_bytes"])
            for path in (train_shards, validation_shards, test_shards)
            for shard in json.loads((path / "manifest.json").read_text())["shards"]
        ),
        "run_info_seconds": run_info.get("seconds", {}),
        "validation_metrics": json.loads((package / "metrics.json").read_text())[
            "validation"
        ],
        "raw_prediction_rows": prediction_rows,
        "isolated_replay_metrics_equal": True,
        "reference": reference,
        "stages_seconds": stages,
    }


def _verify_partition_identity(
    source_path: Path, partition_paths: list[Path], dataset_identity: str
) -> dict[str, Any]:
    """Check exact row coverage and label alignment without using test labels."""
    from glassbox.engine.batches import ParquetShardBatchSource

    source = pq.ParquetFile(source_path)
    if source.metadata.num_rows != ROWS:
        raise RuntimeError("registered source row count differs from frozen 2M rows")
    expected_targets = np.empty(ROWS, dtype=np.int8)
    source_rows = 0
    for batch in source.iter_batches(batch_size=100_000, columns=["row_id", "target"]):
        ids = batch.column(0).to_numpy(zero_copy_only=False)
        target_values = batch.column(1).to_numpy(zero_copy_only=False)
        if not np.array_equal(ids, np.arange(source_rows, source_rows + len(ids))):
            raise RuntimeError("source row identity is not contiguous and ordered")
        expected_targets[ids] = target_values
        source_rows += len(ids)
    if source_rows != ROWS:
        raise RuntimeError("source scan row count differs from 2M")
    coverage = np.zeros(ROWS, dtype=np.uint8)
    identities: dict[str, str] = {}
    counts: dict[str, int] = {}
    from glassbox.engine.batches import verify_shard_collection

    for path in partition_paths:
        manifest = verify_shard_collection(
            path, expected_dataset_fingerprint=dataset_identity
        )
        identities[manifest.partition_role] = manifest.partition_identity
        if manifest.partition_role in counts:
            raise RuntimeError("duplicate registered partition role")
        counts[manifest.partition_role] = manifest.row_count
        batch_source = ParquetShardBatchSource(
            path,
            expected_dataset_fingerprint=dataset_identity,
            expected_split_identity=manifest.split_identity,
        )
        observed_rows = 0
        for batch in batch_source.iter_batches(4_096, columns=["row_id", "target"]):
            ids = batch.column("row_id").to_numpy(zero_copy_only=False)
            targets = batch.column("target").to_numpy(zero_copy_only=False)
            if np.any(ids < 0) or np.any(ids >= ROWS):
                raise RuntimeError("partition contains out-of-range row identity")
            if np.any(coverage[ids] != 0):
                raise RuntimeError("partitions overlap on row identity")
            if not np.array_equal(targets, expected_targets[ids]):
                raise RuntimeError("partition feature/target row alignment changed")
            coverage[ids] = 1
            observed_rows += len(ids)
        if observed_rows != manifest.row_count:
            raise RuntimeError("verified partition row count changed during scan")
    if set(counts) != {"train", "validation", "test"}:
        raise RuntimeError(f"unexpected partition roles: {sorted(counts)}")
    if int(coverage.sum()) != ROWS or np.any(coverage != 1):
        raise RuntimeError("partitions are not an exhaustive disjoint cover")
    split_ids = {
        verify_shard_collection(path).split_identity for path in partition_paths
    }
    if len(split_ids) != 1:
        raise RuntimeError("partition split identities differ")
    return {
        "verified": True,
        "source_rows": ROWS,
        "partition_rows": counts,
        "partition_identities": identities,
        "split_identity": next(iter(split_ids)),
        "test_labels_used_for_selection": False,
    }


def _worker(args: argparse.Namespace) -> int:
    if args.output_dir is None or args.scratch_dir is None:
        raise ValueError("output and scratch directories are required")
    output = args.output_dir.resolve()
    scratch = args.scratch_dir.resolve()
    if (
        ROOT in output.parents
        or output == ROOT
        or ROOT in scratch.parents
        or scratch == ROOT
    ):
        raise ValueError("output and scratch must be outside the repository")
    if output == scratch or output in scratch.parents or scratch in output.parents:
        raise ValueError("output and scratch directories must be separate")
    output.mkdir(parents=True, exist_ok=True)
    scratch.mkdir(parents=True, exist_ok=True)
    available = int(psutil.virtual_memory().available)
    disk_free = int(shutil.disk_usage(scratch).free)
    report: dict[str, Any] = {
        "spec": json.loads(SPEC_PATH.read_text(encoding="utf-8")),
        "environment": {
            "os": platform.platform(),
            "python": sys.version,
            "physical_memory_bytes": int(psutil.virtual_memory().total),
            "available_memory_before_bytes": available,
            "scratch_free_before_bytes": disk_free,
            "git_commit": _git("rev-parse", "HEAD"),
            "git_dirty": bool(_git("status", "--porcelain")),
        },
        "status": "not_started",
    }
    report_path = output / "m4-acceptance-result.json"
    previous_report = (
        json.loads(report_path.read_text(encoding="utf-8"))
        if report_path.is_file()
        else {}
    )
    if (
        args.rows != ROWS
        or args.seed != SEED
        or args.memory_gb != 2
        or args.threads != 1
    ):
        report["status"] = "rejected_configuration"
        report["reason"] = "execution values differ from frozen v1 acceptance spec"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 2
    if available < max(MEMORY_FLOOR, args.minimum_available_bytes):
        report["status"] = "resource_rejected"
        report["reason"] = "host available memory below predeclared benchmark floor"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 3
    if disk_free < DISK_FLOOR:
        report["status"] = "resource_rejected"
        report["reason"] = "scratch free space below predeclared 1 GiB floor"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 3
    source = output / "m4-acceptance-v1.parquet"
    metadata = output / "m4-acceptance-v1.meta.json"
    if source.exists() or metadata.exists():
        if not args.resume or not (source.is_file() and metadata.is_file()):
            report["status"] = "rejected_existing_output"
            report["reason"] = (
                "existing source requires --resume and its matching metadata"
            )
            report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
            return 2
        generated = json.loads(metadata.read_text(encoding="utf-8"))
        if (
            generated.get("rows") != ROWS
            or generated.get("seed") != SEED
            or generated.get("sha256") != _sha256(source)
            or pq.ParquetFile(source).metadata.num_rows != ROWS
        ):
            report["status"] = "integrity_failed"
            report["reason"] = "resume dataset does not match frozen v1 identity"
            report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
            return 1
        report["generation_measurement"] = previous_report.get(
            "generation_measurement", {"status": "not recorded for resumed data"}
        )
        report["dataset_reused_after_integrity_verification"] = True
    else:
        measured = measure_subprocess(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--generate-worker",
                str(source),
            ],
            cwd=ROOT,
        )
        report["generation_measurement"] = measured.as_dict()
        if measured.exit_code:
            report["status"] = "generation_failed"
            report["reason"] = measured.stderr_tail
            report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
            return 1
        generated = json.loads(measured.stdout_tail)
        metadata.write_text(json.dumps(generated, indent=2), encoding="utf-8")
    report["dataset"] = generated
    if generated["rows"] != ROWS or pq.ParquetFile(source).metadata.num_rows != ROWS:
        report["status"] = "integrity_failed"
        report["reason"] = "generated source row count is not exactly 2,000,000"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 1
    report["status"] = "source_generated"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    workflow_root = scratch / f"r-{uuid.uuid4().hex[:8]}"
    workflow_root.mkdir()
    try:
        report["workflow"] = _workflow(workflow_root, source, args.memory_gb)
        report["status"] = "training_package_verified"
    except Exception as exc:  # preserve the exact fail-closed outcome
        report["status"] = "workflow_failed_or_resource_rejected"
        report["reason"] = f"{type(exc).__name__}: {exc}"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "training_package_verified" else 1


def _generate_worker(path: Path) -> int:
    print(json.dumps(_generate(path)))
    return 0


def _git(*args: str) -> str:
    import subprocess

    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _tree_bytes(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def _measure_lifecycle(
    command: list[str], *, cwd: Path, scratch: Path
) -> tuple[SubprocessResult, int]:
    """Measure subprocess memory and sampled bytes under this run's scratch dir."""
    started = time.time()
    stop = threading.Event()
    peak_scratch = 0

    def sample_scratch() -> None:
        nonlocal peak_scratch
        while not stop.is_set():
            for candidate in scratch.glob("r-*"):
                try:
                    if candidate.is_dir() and candidate.stat().st_ctime >= started:
                        peak_scratch = max(peak_scratch, _tree_bytes(candidate))
                except OSError:
                    continue
            stop.wait(0.25)

    sampler = threading.Thread(target=sample_scratch, daemon=True)
    sampler.start()
    try:
        measured = measure_subprocess(command, cwd=cwd)
    finally:
        stop.set()
        sampler.join(timeout=2)
    return measured, peak_scratch


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=ROWS)
    parser.add_argument("--memory-gb", type=int, default=2)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--scratch-dir", type=Path)
    parser.add_argument("--minimum-available-bytes", type=int, default=MEMORY_FLOOR)
    parser.add_argument("--confirm-2m", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--generate-worker", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.generate_worker is not None:
        try:
            return _generate_worker(args.generate_worker)
        except Exception as exc:
            print(
                f"dataset generation failed: {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
            return 1
    if not args.confirm_2m:
        parser.error("the 2M workflow requires explicit --confirm-2m opt-in")
    if args.output_dir is None or args.scratch_dir is None:
        parser.error("the 2M workflow requires --output-dir and --scratch-dir")
    if not args.worker:
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--rows",
            str(args.rows),
            "--memory-gb",
            str(args.memory_gb),
            "--threads",
            str(args.threads),
            "--seed",
            str(args.seed),
            "--output-dir",
            str(args.output_dir.resolve()),
            "--scratch-dir",
            str(args.scratch_dir.resolve()),
            "--minimum-available-bytes",
            str(args.minimum_available_bytes),
            "--confirm-2m",
            "--worker",
        ]
        if args.resume:
            command.append("--resume")
        measured, scratch_peak_bytes = _measure_lifecycle(
            command, cwd=ROOT, scratch=args.scratch_dir.resolve()
        )
        report_path = args.output_dir.resolve() / "m4-acceptance-result.json"
        if report_path.is_file():
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report["lifecycle_measurement"] = measured.as_dict()
            report["sampled_scratch_peak_bytes"] = scratch_peak_bytes
            report["scratch_sampling_interval_seconds"] = 0.25
            report["scratch_peak_is_sampled"] = True
            report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(report, indent=2))
        else:
            print(measured.stderr_tail or measured.stdout_tail, file=sys.stderr)
        return measured.exit_code
    try:
        return int(_worker(args))
    except KeyboardInterrupt:
        print("interrupted; owned partial generation is cleaned by the generator")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

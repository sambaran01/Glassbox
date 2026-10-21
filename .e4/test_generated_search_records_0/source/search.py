"""Generated, portable search coordinator for this experiment."""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

import psutil


class SearchExecutionError(RuntimeError):
    """Structured terminal failure retaining all candidate and round evidence."""

    def __init__(self, message: str, result: dict[str, Any]) -> None:
        super().__init__(message)
        self.result = result


class CandidateOutputError(ValueError):
    """Candidate completed but returned an invalid structured result."""


def _rank(
    metrics: Mapping[str, Mapping[str, Any]],
    metric: str,
    direction: Literal["maximize", "minimize"],
) -> list[str]:
    def key(item: tuple[str, Mapping[str, Any]]) -> tuple[bool, float, str]:
        name, values = item
        value = values.get(metric)
        if isinstance(value, (int, float)):
            score = float(value)
            valid = math.isfinite(score)
        else:
            score = 0.0
            valid = False
        return (not valid, -score if direction == "maximize" else score, name)

    return [name for name, _ in sorted(metrics.items(), key=key)]


def _promote(
    metrics: Mapping[str, Mapping[str, Any]],
    metric: str,
    direction: Literal["maximize", "minimize"],
    reduction_factor: int,
) -> tuple[list[str], dict[str, str]]:
    ranked = _rank(metrics, metric, direction)
    valid: list[str] = []
    for name in ranked:
        value = metrics[name].get(metric)
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            valid.append(name)
    keep = max(1, math.ceil(len(valid) / reduction_factor)) if valid else 0
    promoted = valid[:keep]
    decisions = {name: "promoted=validation_rank" for name in promoted}
    for name in metrics:
        if name not in promoted:
            decisions[name] = (
                f"eliminated=undefined_{metric}"
                if name not in valid
                else f"eliminated=outside_top_{keep}"
            )
    return promoted, decisions


def _failure_category(error: BaseException) -> str:
    if isinstance(error, CandidateOutputError):
        return "CORRUPT_OUTPUT"
    reason = getattr(error, "reason", None)
    value = getattr(reason, "value", None)
    if value == "TIMEOUT":
        return "TIMED_OUT"
    if value == "MEMORY_LIMIT":
        return "SKIPPED_RESOURCE"
    return "FAILED"


def _failure_status(category: str) -> str:
    if category in {"TIMEOUT", "TIMED_OUT"}:
        return "TIMED_OUT"
    if category in {"MEMORY_LIMIT", "SKIPPED_RESOURCE"}:
        return "SKIPPED_RESOURCE"
    return "FAILED"


def run_search_rounds(
    candidates: Sequence[str],
    fractions: Sequence[float],
    *,
    reduction_factor: int,
    metric: str,
    direction: Literal["maximize", "minimize"],
    execute: Callable[[str, int, float, float | None], Mapping[str, Any]],
    time_budget_seconds: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    reference_candidate: str = "dummy",
    promote_after_last: bool = False,
) -> dict[str, Any]:
    """Run candidates round by round, isolating failures and recording decisions.

    `execute` returns a mapping with `status` and, when successful,
    `validation_metrics`. It receives seconds remaining or `None`. A fixed
    candidate ordering, metric tie-break and fraction list make the coordinator
    replay deterministic; the callback owns data access, fitting and resource
    monitoring.
    """
    if not candidates or not fractions:
        raise ValueError("search requires candidates and at least one fraction")
    if reduction_factor < 2:
        raise ValueError("reduction_factor must be at least 2")
    if any(not 0 < value <= 1 for value in fractions):
        raise ValueError("training fractions must be in (0, 1]")
    if list(fractions) != sorted(set(fractions)):
        raise ValueError("training fractions must be strictly increasing")
    started = clock()
    ordered_candidates = list(dict.fromkeys(candidates))
    active = ordered_candidates
    rounds: list[dict[str, Any]] = []
    last_successes: dict[str, dict[str, Any]] = {}
    for round_index, fraction in enumerate(fractions):
        round_results: dict[str, dict[str, Any]] = {}
        round_metrics: dict[str, Mapping[str, Any]] = {}
        cancellation_requested = False
        for name in active:
            if cancellation_requested:
                round_results[name] = {
                    "status": "CANCELLED",
                    "failure_category": "CANCELLED",
                    "error": "search was cancelled by an earlier candidate",
                    "recovery_action": "candidate not scheduled",
                }
                continue
            remaining = (
                None
                if time_budget_seconds is None
                else time_budget_seconds - (clock() - started)
            )
            if remaining is not None and remaining <= 0:
                round_results[name] = {
                    "status": "TIMED_OUT",
                    "failure_category": "TIMEOUT",
                    "error": (
                        "overall search time budget exhausted before candidate start"
                    ),
                    "recovery_action": "candidate not scheduled",
                }
                continue
            try:
                raw = dict(execute(name, round_index, fraction, remaining))
                status = str(raw.get("status", "succeeded")).lower()
                metrics = raw.get("validation_metrics")
                if status not in {"succeeded", "success"}:
                    status_code = status.upper()
                    category = str(raw.get("failure_category", status_code))
                    state = (
                        status_code
                        if status_code
                        in {"FAILED", "TIMED_OUT", "SKIPPED_RESOURCE", "CANCELLED"}
                        else _failure_status(category)
                    )
                    round_results[name] = {
                        **raw,
                        "status": state,
                        "failure_category": category,
                        "recovery_action": "candidate excluded from promotion",
                    }
                    cancellation_requested = state == "CANCELLED"
                    continue
                if not isinstance(metrics, Mapping):
                    raise CandidateOutputError(
                        "candidate output has no validation_metrics object"
                    )
                value = metrics.get(metric)
                if not isinstance(value, (int, float)) or not math.isfinite(
                    float(value)
                ):
                    raise CandidateOutputError(
                        f"candidate validation metric {metric!r} is non-finite "
                        "or missing"
                    )
                normalized = {**raw, "status": "succeeded"}
                round_results[name] = normalized
                round_metrics[name] = metrics
            except Exception as exc:
                category = _failure_category(exc)
                round_results[name] = {
                    "status": _failure_status(category),
                    "failure_category": category,
                    "error": f"{type(exc).__name__}: {exc}",
                    "recovery_action": (
                        "candidate excluded; continue eligible candidates"
                    ),
                }
        if cancellation_requested:
            rounds.append(
                {
                    "round": round_index,
                    "training_fraction": fraction,
                    "candidates": round_results,
                    "promoted": [],
                    "decisions": {
                        name: "cancelled=search_interrupted" for name in round_results
                    },
                }
            )
            return {
                "status": "CANCELLED",
                "rounds": rounds,
                "selected_candidate": None,
                "candidate_order": ordered_candidates,
            }
        if not round_metrics:
            rounds.append(
                {
                    "round": round_index,
                    "training_fraction": fraction,
                    "candidates": round_results,
                    "promoted": [],
                    "decisions": {
                        name: "eliminated=failed_candidate" for name in round_results
                    },
                }
            )
            result = {
                "status": "FAILED",
                "rounds": rounds,
                "selected_candidate": None,
                "candidate_order": ordered_candidates,
            }
            raise SearchExecutionError(
                "Every candidate failed or was ineligible", result
            )
        last_successes = round_results
        if round_index == len(fractions) - 1 and not promote_after_last:
            rounds.append(
                {
                    "round": round_index,
                    "training_fraction": fraction,
                    "candidates": round_results,
                    "promoted": [],
                    "decisions": {},
                }
            )
            break
        promoted, decisions = _promote(
            round_metrics, metric, direction, reduction_factor
        )
        if reference_candidate in round_metrics and reference_candidate not in promoted:
            promoted.append(reference_candidate)
            decisions[reference_candidate] = "promoted=baseline_reference"
        for name in round_results:
            if name not in round_metrics:
                decisions[name] = "eliminated=failed_candidate"
        rounds.append(
            {
                "round": round_index,
                "training_fraction": fraction,
                "candidates": round_results,
                "promoted": promoted,
                "decisions": decisions,
            }
        )
        active = [name for name in active if name in promoted]
    successful_final = [
        name
        for name, result in last_successes.items()
        if result.get("status") == "succeeded"
    ]
    selected = _rank(
        {name: last_successes[name]["validation_metrics"] for name in successful_final},
        metric,
        direction,
    )[0]
    return {
        "status": "succeeded",
        "rounds": rounds,
        "selected_candidate": selected,
        "candidate_order": ordered_candidates,
        "metric": metric,
        "direction": direction,
    }


SAMPLE_SECONDS = 0.1
TAIL_BYTES = 65536


def _tail(path: Path) -> str:
    if not path.is_file():
        return ""
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - TAIL_BYTES))
        return stream.read().decode("utf-8", errors="replace")


def _kill_tree(
    root: psutil.Process, known: dict[tuple[int, float], psutil.Process]
) -> None:
    try:
        children = root.children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        children = []
    for process in children:
        try:
            known[(process.pid, process.create_time())] = process
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    for process in reversed(list(known.values())):
        try:
            process.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    psutil.wait_procs(list(known.values()), timeout=3)


def _run_monitored(
    command: list[str], cwd: Path, out: Path, timeout: float, watchdog_bytes: int
) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    stdout_path = out / "search_stdout.log"
    stderr_path = out / "search_stderr.log"
    environment = os.environ.copy()
    threads = str(max(1, int(os.environ.get("GLASSBOX_SEARCH_THREADS", "1"))))
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        environment[name] = threads
    environment["LIGHTGBM_NUM_THREADS"] = threads
    package_path = str(Path(__file__).resolve().parent)
    current_python_path = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        package_path
        if not current_python_path
        else package_path + os.pathsep + current_python_path
    )
    started = time.monotonic()
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=environment,
            stdout=stdout,
            stderr=stderr,
            shell=False,
        )
        root = psutil.Process(process.pid)
        known: dict[tuple[int, float], psutil.Process] = {}
        peak_rss = 0
        failure: tuple[str, str] | None = None
        try:
            while True:
                active: list[psutil.Process] = []
                try:
                    tree = [root, *root.children(recursive=True)]
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    tree = []
                rss = 0
                for child in tree:
                    try:
                        key = (child.pid, child.create_time())
                        known[key] = child
                        if (
                            child.is_running()
                            and child.status() != psutil.STATUS_ZOMBIE
                        ):
                            active.append(child)
                            rss += child.memory_info().rss
                    except (
                        psutil.NoSuchProcess,
                        psutil.AccessDenied,
                        psutil.ZombieProcess,
                    ):
                        continue
                peak_rss = max(peak_rss, rss)
                elapsed = time.monotonic() - started
                if rss > watchdog_bytes:
                    failure = (
                        "SKIPPED_RESOURCE",
                        f"RSS {rss} exceeded {watchdog_bytes}",
                    )
                elif elapsed >= timeout:
                    failure = ("TIMED_OUT", f"candidate exceeded {timeout:.3f}s")
                if failure is not None:
                    _kill_tree(root, known)
                    break
                if process.poll() is not None and not active:
                    break
                time.sleep(SAMPLE_SECONDS)
        except KeyboardInterrupt:
            failure = (
                "CANCELLED",
                "search coordinator was interrupted; candidate process tree terminated",
            )
            _kill_tree(root, known)
        try:
            exit_code = process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            _kill_tree(root, known)
            exit_code = process.wait()
        elapsed = time.monotonic() - started
    if failure is not None:
        return {
            "status": failure[0],
            "failure_category": failure[0],
            "error": failure[1],
            "wall_seconds": elapsed,
            "peak_rss_bytes": peak_rss,
            "stdout_tail": _tail(stdout_path),
            "stderr_tail": _tail(stderr_path),
        }
    if exit_code != 0:
        stderr_tail = _tail(stderr_path)
        lower_error = stderr_tail.lower()
        resource_failure = any(
            marker in lower_error
            for marker in (
                "memoryerror",
                "resource admission",
                "scratch cap",
                "no space left",
                "disk quota",
            )
        )
        return {
            "status": "SKIPPED_RESOURCE" if resource_failure else "FAILED",
            "failure_category": "SKIPPED_RESOURCE"
            if resource_failure
            else "NONZERO_EXIT",
            "error": f"candidate process exited with code {exit_code}",
            "wall_seconds": elapsed,
            "peak_rss_bytes": peak_rss,
            "stdout_tail": _tail(stdout_path),
            "stderr_tail": stderr_tail,
        }
    return {
        "status": "succeeded",
        "wall_seconds": elapsed,
        "peak_rss_bytes": peak_rss,
        "stdout_tail": _tail(stdout_path),
        "stderr_tail": _tail(stderr_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--memory-gb", required=True, type=float)
    parser.add_argument("--time-minutes", required=True, type=float)
    parser.add_argument("--threads", required=True, type=int)
    parser.add_argument("--train-shards", type=Path)
    parser.add_argument("--validation-shards", type=Path)
    parser.add_argument("--split-identity")
    parser.add_argument("--partition-identity")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    plan = json.loads((base / "search-plan.json").read_text(encoding="utf-8"))
    approved_budget = plan.get("resource_budget")
    if plan.get("training_mode") == "OUT_OF_CORE":
        if not isinstance(approved_budget, dict):
            parser.error("approved OOC search plan is missing its resource budget")
        if not math.isclose(
            args.memory_gb,
            float(approved_budget.get("memory_gb", -1)),
            rel_tol=0.0,
            abs_tol=1e-12,
        ):
            parser.error("runtime memory budget differs from approved search plan")
        if args.threads != int(approved_budget.get("threads", -1)):
            parser.error("runtime thread count differs from approved search plan")
        if args.time_minutes > float(approved_budget.get("time_minutes", -1)):
            parser.error("runtime wall-time budget exceeds approved search plan")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    overall_seconds = args.time_minutes * 60
    watchdog_bytes = int(args.memory_gb * 1024**3 * 0.85)
    hash_verified = (base / ".runner-hash-verified").is_file()
    os.environ["GLASSBOX_SEARCH_THREADS"] = str(args.threads)

    def execute(
        name: str, rung: int, fraction: float, remaining: float | None
    ) -> dict[str, Any]:
        nonlocal hash_verified
        stage = plan["candidates"][name]["stages"][rung]
        estimate = int(stage["estimated_peak_bytes"])
        if estimate > int(args.memory_gb * 1024**3 * 0.7):
            return {
                "status": "SKIPPED_RESOURCE",
                "failure_category": "SKIPPED_RESOURCE",
                "error": "estimated peak exceeds 70% of configured memory budget",
                "estimated_peak_bytes": estimate,
            }
        scratch = stage.get("scratch_admission")
        if isinstance(scratch, dict):
            scratch_estimate = int(scratch["estimated_bytes"])
            scratch_limit = int(scratch["approved_limit_bytes"])
            if scratch_estimate > scratch_limit:
                return {
                    "status": "SKIPPED_RESOURCE",
                    "failure_category": "SCRATCH_LIMIT",
                    "error": "estimated scratch cache exceeds the approved limit",
                    "estimated_scratch_bytes": scratch_estimate,
                    "approved_scratch_bytes": scratch_limit,
                    "estimated_peak_bytes": estimate,
                }
            scratch_free = shutil.disk_usage(out).free
            if scratch_estimate > scratch_free:
                return {
                    "status": "SKIPPED_RESOURCE",
                    "failure_category": "SCRATCH_UNAVAILABLE",
                    "error": "available scratch disk is below the approved cache estimate",
                    "estimated_scratch_bytes": scratch_estimate,
                    "available_scratch_bytes": scratch_free,
                    "estimated_peak_bytes": estimate,
                }
        if remaining is None or remaining <= 0:
            return {
                "status": "TIMED_OUT",
                "failure_category": "TIMED_OUT",
                "error": "overall search time budget exhausted before candidate start",
            }
        candidate_dir = base / stage["directory"]
        output_dir = out / "candidates" / name / f"round_{rung + 1}"
        command = [
            sys.executable,
            "-B",
            str(candidate_dir / "training.py"),
            "--data",
            str(args.data.resolve()),
            "--out",
            str(output_dir),
            "--threads",
            str(args.threads),
        ]
        training_job_id = plan.get("training_job_id")
        experiment_id = plan.get("experiment_id")
        if not isinstance(training_job_id, str) or not training_job_id:
            training_job_id = None
        if training_job_id is not None:
            candidate_run_id = training_job_id
            command.extend(["--training-job-id", training_job_id])
        elif isinstance(experiment_id, str) and experiment_id:
            candidate_run_id = f"{experiment_id}:{name}:round_{rung + 1}"
        else:
            # Compatibility for historical standalone search bundles whose
            # plans predate explicit experiment/run binding.
            candidate_run_id = "standalone-generated-run"
        command.extend(["--training-run-id", candidate_run_id])
        plan_identity = plan.get("plan_identity")
        if isinstance(plan_identity, str) and plan_identity:
            command.extend(["--plan-identity", plan_identity])
        if plan.get("training_mode") == "OUT_OF_CORE":
            sources = plan.get("out_of_core_sources")
            if args.split_identity and args.split_identity != plan.get(
                "split_identity"
            ):
                parser.error(
                    "supplied split identity differs from the approved search plan"
                )
            if args.partition_identity and args.partition_identity != plan.get(
                "validation_partition_identity"
            ):
                parser.error(
                    "supplied partition identity differs from the approved search plan"
                )
            train_shards = args.train_shards or (
                Path(sources["train"])
                if isinstance(sources, dict) and sources.get("train")
                else None
            )
            validation_shards = args.validation_shards or (
                Path(sources["validation"])
                if isinstance(sources, dict) and sources.get("validation")
                else None
            )
            identities = plan.get("shard_identities")
            if not isinstance(identities, dict):
                return {
                    "status": "FAILED",
                    "failure_category": "INVALID_APPROVED_PLAN",
                    "error": "approved OOC search plan is missing shard identities",
                }
            split_identity = args.split_identity or plan.get("split_identity")
            if (
                train_shards is None
                or validation_shards is None
                or not isinstance(split_identity, str)
                or not identities.get("train")
                or not identities.get("validation")
            ):
                return {
                    "status": "FAILED",
                    "failure_category": "INVALID_APPROVED_PLAN",
                    "error": "approved OOC search plan is missing verified shard identities",
                }
            command.extend(
                [
                    "--train-shards",
                    str(train_shards.resolve()),
                    "--validation-shards",
                    str(validation_shards.resolve()),
                    "--split-identity",
                    split_identity,
                    "--expected-train-source-identity",
                    str(identities["train"]),
                    "--expected-validation-source-identity",
                    str(identities["validation"]),
                    "--partition-identity",
                    str(
                        args.partition_identity or plan["validation_partition_identity"]
                    ),
                ]
            )
        if hash_verified:
            command.extend(["--skip-hash-check", "--runner-hash-verified"])
        candidate_timeout = min(
            remaining, float(plan.get("candidate_timeout_seconds", remaining))
        )
        child = _run_monitored(
            command,
            candidate_dir,
            output_dir,
            timeout=candidate_timeout,
            watchdog_bytes=watchdog_bytes,
        )
        info_path = output_dir / "run_info.json"
        if info_path.is_file():
            try:
                info = json.loads(info_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                info = {}
            hash_verified = (
                hash_verified
                or info.get("hash_check") == "verified"
                or info.get("hash_verified_by_runner") is True
            )
        if child["status"] != "succeeded":
            return child
        try:
            metrics = json.loads(
                (output_dir / "metrics.json").read_text(encoding="utf-8")
            )
            run_info = json.loads(info_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {
                **child,
                "status": "FAILED",
                "failure_category": "CORRUPT_OUTPUT",
                "error": (
                    f"could not read candidate output: {type(exc).__name__}: {exc}"
                ),
            }
        validation = metrics.get("validation")
        if not isinstance(validation, dict):
            return {
                **child,
                "status": "FAILED",
                "failure_category": "CORRUPT_OUTPUT",
                "error": "metrics.json has no validation object",
            }
        return {
            **child,
            "status": "succeeded",
            "validation_metrics": validation,
            "run_info": run_info,
            "output_directory": output_dir.relative_to(out).as_posix(),
            "estimated_peak_bytes": estimate,
            "training_fraction": fraction,
            "training_budget": stage.get("training_budget"),
        }

    result: dict[str, Any]
    try:
        result = run_search_rounds(
            plan["candidate_order"],
            plan["fractions"],
            reduction_factor=int(plan["reduction_factor"]),
            metric=str(plan["metric"]),
            direction=plan["direction"],
            execute=execute,
            time_budget_seconds=overall_seconds - (time.monotonic() - started),
        )
        winner = str(result["selected_candidate"])
        final_candidate = result["rounds"][-1]["candidates"][winner]
        winner_stage = plan["candidates"][winner]["stages"][-1]
        winner_directory = base / winner_stage["directory"]
        winner_output = out / final_candidate["output_directory"]
        remaining = overall_seconds - (time.monotonic() - started)
        if plan.get("training_mode") == "OUT_OF_CORE":
            result.update(
                status="succeeded",
                winner_output=winner_output.relative_to(out).as_posix(),
                test_metrics=None,
                final_evaluation={
                    "status": "deferred",
                    "reason": "test lockbox remains unopened until search selection completes",
                },
            )
        else:
            evaluation = _run_monitored(
                [
                    sys.executable,
                    "-B",
                    str(winner_directory / "evaluation.py"),
                    "--final",
                    "--data",
                    str(args.data.resolve()),
                    "--model",
                    str(winner_output / "model"),
                    "--out",
                    str(winner_output),
                ],
                winner_directory,
                winner_output,
                timeout=remaining,
                watchdog_bytes=watchdog_bytes,
            )
            if evaluation["status"] != "succeeded":
                result.update(status="FAILED", final_evaluation=evaluation)
            else:
                final_metrics = json.loads(
                    (winner_output / "metrics.json").read_text(encoding="utf-8")
                )
                result.update(
                    status="succeeded",
                    winner_output=winner_output.relative_to(out).as_posix(),
                    test_metrics=final_metrics.get("test"),
                    final_evaluation=evaluation,
                )
    except SearchExecutionError as exc:
        result = exc.result
    result["wall_seconds"] = time.monotonic() - started
    result["dataset_fingerprint"] = plan["dataset_fingerprint"]
    result["split_spec"] = plan["split_spec"]
    result["search_spec"] = plan["search_spec"]
    result["candidate_eligibility"] = plan["candidate_eligibility"]
    result["final_refit_policy"] = plan["final_refit_policy"]
    (out / "search-results.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "status": result["status"],
                "selected_candidate": result.get("selected_candidate"),
            }
        )
    )
    return 0 if result.get("status") == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())

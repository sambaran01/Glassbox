"""Cross-process admission for resource-intensive per-home operations."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import math
import os
import stat
import tempfile
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psutil

from glassbox.core.budget import ResourceBudget

_LOG = logging.getLogger(__name__)
_ADMISSION_HEADROOM_BYTES = 512 * 1024**2
_ESTIMATE_HEADROOM_BYTES = 256 * 1024**2


class CoordinationError(RuntimeError):
    """Raised when operation ownership or host admission is unavailable."""


def require_estimated_headroom(
    estimated_peak_bytes: int,
    operation: str,
    *,
    home: Path | None = None,
    same_process: bool = False,
) -> dict[str, int]:
    """Compare a planner estimate with current host availability (not a reservation)."""
    available = int(psutil.virtual_memory().available)
    resident_baseline = int(psutil.Process().memory_info().rss) if same_process else 0
    incremental_estimate = max(0, estimated_peak_bytes - resident_baseline)
    required = incremental_estimate + _ESTIMATE_HEADROOM_BYTES
    if available < required:
        _event(
            "estimated_resource_admission_rejected",
            operation=operation,
            home=home,
            estimated_peak_bytes=estimated_peak_bytes,
            resident_baseline_bytes=resident_baseline,
            incremental_estimate_bytes=incremental_estimate,
            required_available_bytes=required,
            available_bytes=available,
        )
        raise CoordinationError(
            f"resource admission rejected {operation}: estimated peak "
            f"{estimated_peak_bytes / 1024**3:.2f} GiB less current process "
            f"baseline {resident_baseline / 1024**3:.2f} GiB leaves "
            f"{incremental_estimate / 1024**3:.2f} GiB incremental estimate plus "
            f"{_ESTIMATE_HEADROOM_BYTES / 1024**3:.2f} GiB headroom requires "
            f"{required / 1024**3:.2f} GiB; currently available "
            f"{available / 1024**3:.2f} GiB. Host availability is not reserved"
        )
    _event(
        "estimated_resource_admitted",
        operation=operation,
        home=home,
        estimated_peak_bytes=estimated_peak_bytes,
        resident_baseline_bytes=resident_baseline,
        incremental_estimate_bytes=incremental_estimate,
        required_available_bytes=required,
        available_bytes=available,
    )
    return {
        "estimated_peak_bytes": estimated_peak_bytes,
        "resident_baseline_bytes": resident_baseline,
        "incremental_estimate_bytes": incremental_estimate,
        "available_bytes": available,
    }


def _try_lock(stream: Any) -> bool:
    if os.name == "nt":
        import msvcrt

        try:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except (OSError, PermissionError):
            return False
        return True
    import fcntl

    try:
        fcntl.flock(  # type: ignore[attr-defined]
            stream.fileno(),
            fcntl.LOCK_EX | fcntl.LOCK_NB,  # type: ignore[attr-defined]
        )
    except OSError:
        return False
    return True


def _unlock(stream: Any) -> None:
    if os.name == "nt":
        import msvcrt

        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)  # type: ignore[attr-defined]


def _write_owner(path: Path, owner: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="owner-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(owner, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        # On Windows, a contender may briefly have the diagnostic JSON open
        # while reporting lock contention. The kernel lock remains the source
        # of truth; retry the atomic metadata replacement while that reader
        # closes its handle instead of failing an otherwise admitted run.
        for attempt in range(5):
            try:
                os.replace(temp_name, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.01 * (attempt + 1))
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp_name)


def _event(name: str, *, home: Path | None = None, **fields: object) -> None:
    payload = json.dumps(
        {"event": name, "timestamp_unix": time.time(), **fields},
        sort_keys=True,
        default=str,
    )
    _LOG.info(payload)
    if home is None:
        return
    control = home / ".coordination"
    try:
        control.mkdir(parents=True, exist_ok=True)
        path = control / "events.jsonl"
        if _is_reparse_point(path):
            return
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(payload + "\n")
    except OSError:
        _LOG.warning("Could not append coordination event %s", name)


def _is_reparse_point(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    flag = getattr(info, "st_file_attributes", 0)
    return path.is_symlink() or bool(
        flag & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _contains_reparse_point(root: Path) -> bool:
    pending = [root]
    while pending:
        current = pending.pop()
        try:
            children = list(current.iterdir())
        except OSError:
            return True
        for child in children:
            if _is_reparse_point(child):
                return True
            if child.is_dir():
                pending.append(child)
    return False


@contextlib.contextmanager
def coordinated_operation(
    home: Path,
    operation_type: str,
    budget: ResourceBudget,
    *,
    wait_seconds: float = 0.0,
) -> Iterator[dict[str, object]]:
    """Acquire the per-home OS lock, admit resources, and release on exit.

    The stable lock file is never deleted. The adjacent owner JSON is diagnostic
    only; the kernel lock is the sole authority for ownership.
    """
    if not math.isfinite(wait_seconds) or not 0 <= wait_seconds <= 600:
        raise ValueError("lock wait must be finite and between 0 and 600 seconds")
    home = home.expanduser().resolve()
    control = home / ".coordination"
    control.mkdir(parents=True, exist_ok=True)
    lock_path = control / "operation.lock"
    owner_path = control / "operation.json"
    lock_path.touch(exist_ok=True)
    with lock_path.open("a+b") as initializer:
        if lock_path.stat().st_size == 0:
            initializer.write(b"0")
            initializer.flush()
    stream = lock_path.open("r+b")
    deadline = time.monotonic() + wait_seconds
    try:
        while not _try_lock(stream):
            if time.monotonic() >= deadline:
                try:
                    diagnostic_owner = json.loads(
                        owner_path.read_text(encoding="utf-8")
                    )
                except (OSError, json.JSONDecodeError):
                    diagnostic_owner = {"status": "metadata unavailable or corrupt"}
                _event(
                    "operation_lock_contended",
                    home=home,
                    operation_type=operation_type,
                    home_path=str(home),
                    owner=diagnostic_owner,
                )
                raise CoordinationError(
                    "another Glassbox operation owns this home; "
                    f"diagnostic owner={diagnostic_owner}. Retry after it completes"
                )
            time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))
    except BaseException:
        stream.close()
        raise

    operation_id = str(uuid.uuid4())
    lock_acquired_at = time.monotonic()
    owner: dict[str, object] = {
        "schema_version": 1,
        "pid": os.getpid(),
        "operation_id": operation_id,
        "operation_type": operation_type,
        "acquired_at_unix": time.time(),
        "lock_wait_seconds": lock_acquired_at - (deadline - wait_seconds),
    }
    try:
        admission_started = time.monotonic()
        _write_owner(owner_path, owner)
        memory = psutil.virtual_memory()
        budget_bytes = int(budget.memory_gb * 1024**3)
        if budget_bytes > int(memory.total * 0.70):
            _event(
                "resource_admission_rejected",
                home=home,
                operation_type=operation_type,
                reason="budget_exceeds_70_percent_physical_ram",
                budget_bytes=budget_bytes,
                total_bytes=int(memory.total),
            )
            raise CoordinationError(
                f"resource admission rejected {budget.memory_gb:g} GiB budget: "
                "configured budget exceeds 70% of physical RAM"
            )
        logical_cpus = psutil.cpu_count(logical=True) or 1
        if budget.threads > logical_cpus:
            _event(
                "resource_admission_rejected",
                home=home,
                operation_type=operation_type,
                reason="thread_budget_exceeds_logical_cpu_count",
                threads=budget.threads,
                logical_cpus=logical_cpus,
            )
            raise CoordinationError(
                f"resource admission rejected {budget.threads} threads: "
                f"host reports {logical_cpus} logical CPUs"
            )
        required_bytes = _ADMISSION_HEADROOM_BYTES
        owner["resource_admission"] = {
            "total_bytes": int(memory.total),
            "available_bytes": int(memory.available),
            "required_available_bytes": required_bytes,
            "budget_bytes": budget_bytes,
            "threads": budget.threads,
            "decision": "accepted"
            if memory.available >= required_bytes
            else "rejected",
        }
        owner["resource_admission_seconds"] = time.monotonic() - admission_started
        _write_owner(owner_path, owner)
        if memory.available < required_bytes:
            _event(
                "resource_admission_rejected",
                home=home,
                operation_type=operation_type,
                reason="host_available_below_admission_floor",
                available_bytes=int(memory.available),
                required_available_bytes=required_bytes,
            )
            raise CoordinationError(
                "resource admission rejected before work: "
                f"available {memory.available / 1024**3:.2f} GiB, "
                "requires at least "
                f"{required_bytes / 1024**3:.2f} GiB admission headroom; "
                f"configured operation cap is {budget.memory_gb:g} GiB and is "
                "enforced separately by planner/watchdog; "
                "the host check is not a reservation"
            )
        _event("operation_admitted", home=home, **owner)
        try:
            yield owner
        except BaseException as exc:
            _event(
                "operation_failed",
                home=home,
                operation_id=operation_id,
                operation_type=operation_type,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        else:
            _event(
                "operation_completed",
                home=home,
                operation_id=operation_id,
                operation_type=operation_type,
            )
    finally:
        with contextlib.suppress(OSError):
            owner_path.unlink()
        _unlock(stream)
        stream.close()


def recover_staging(
    home: Path,
    operation_id: str,
    *,
    additional_roots: list[Path] | None = None,
) -> list[dict[str, str]]:
    """Remove owned abandoned stages from Glassbox and approved caller roots."""
    actions: list[dict[str, str]] = []
    roots = [home / "tmp", home / "datasets", home / "experiments"]
    roots.extend(additional_roots or [])
    roots = list(dict.fromkeys(root.expanduser().absolute() for root in roots))
    for root in roots:
        if not root.exists():
            continue
        if _is_reparse_point(root):
            _event(
                "staging_recovery_ambiguous",
                home=home,
                path=str(root),
                error="staging root is a reparse point; recovery skipped",
            )
            actions.append(
                {
                    "action": "ambiguous",
                    "path": str(root),
                    "detail": "staging root is a reparse point; recovery skipped",
                }
            )
            continue
        candidates: list[Path] = []
        try:
            for child in root.iterdir():
                if child.name.startswith(".glassbox-stage-") and child.name.endswith(
                    ".owner.json"
                ):
                    candidates.append(
                        child.with_name(child.name[: -len(".owner.json")])
                    )
                elif child.name.startswith(".glassbox-stage-"):
                    candidates.append(child)
                elif (
                    root.name == "experiments"
                    and child.is_dir()
                    and not _is_reparse_point(child)
                ):
                    candidates.extend(
                        item
                        for item in child.iterdir()
                        if item.name.startswith(".glassbox-stage-")
                        and not item.name.endswith(".owner.json")
                    )
                    candidates.extend(
                        item.with_name(item.name[: -len(".owner.json")])
                        for item in child.iterdir()
                        if item.name.startswith(".glassbox-stage-")
                        and item.name.endswith(".owner.json")
                    )
        except OSError as exc:
            actions.append({"action": "error", "path": str(root), "detail": str(exc)})
            continue
        candidates = sorted(set(candidates))
        for stage in candidates:
            marker = stage.with_name(stage.name + ".owner.json")
            try:
                if _is_reparse_point(stage.parent) or _is_reparse_point(stage):
                    raise ValueError("staging root or directory is a reparse point")
                if _is_reparse_point(marker):
                    raise ValueError("stage or ownership record is a reparse point")
                record = json.loads(marker.read_text(encoding="utf-8"))
                if (
                    not isinstance(record, dict)
                    or record.get("schema_version") != 1
                    or record.get("stage") != stage.name
                    or not isinstance(record.get("operation_id"), str)
                    or record.get("operation_id") == operation_id
                ):
                    raise ValueError("ownership metadata is invalid or active")
                destination = Path(str(record["destination"])).resolve()
                parent_resolved = stage.parent.resolve()
                kind = record.get("kind")
                allowed = destination.parent == parent_resolved
                if kind == "ingest":
                    allowed = destination == (home / "datasets").resolve()
                if not allowed:
                    raise ValueError(
                        "destination is outside its authorized staging root"
                    )
                if not stage.exists():
                    if kind == "ingest":
                        marker.unlink()
                        _event(
                            "staging_recovery_completed",
                            home=home,
                            path=str(marker),
                            kind=kind,
                        )
                        actions.append(
                            {
                                "action": "completed",
                                "path": str(marker),
                                "detail": "staging directory absent; "
                                "orphan owner record removed",
                            }
                        )
                        continue
                    if destination.exists() and _published_destination_valid(
                        kind, destination
                    ):
                        marker.unlink()
                        _event(
                            "staging_recovery_completed",
                            home=home,
                            path=str(destination),
                            kind=kind,
                        )
                        actions.append(
                            {
                                "action": "completed",
                                "path": str(destination),
                                "detail": "published destination verified; "
                                "orphan owner record removed",
                            }
                        )
                        continue
                    raise ValueError("stage is absent and destination is not verified")
                if not stage.is_dir():
                    raise ValueError("staging path is not a directory")
                if _contains_reparse_point(stage):
                    raise ValueError("staging tree contains a reparse point")
                if kind != "ingest" and destination.exists():
                    raise ValueError("destination exists; staging retained for review")
                if stage.resolve().parent != parent_resolved:
                    raise ValueError("stage escaped its intended parent")
                import shutil

                shutil.rmtree(stage)
                marker.unlink()
                actions.append(
                    {
                        "action": "removed",
                        "path": str(stage),
                        "detail": "abandoned owned staging",
                    }
                )
                _event(
                    "staging_recovered",
                    home=home,
                    path=str(stage),
                    operation_id=record["operation_id"],
                )
            except FileNotFoundError:
                _event(
                    "staging_recovery_ambiguous",
                    home=home,
                    path=str(stage),
                    error="ownership metadata is missing",
                )
                actions.append(
                    {
                        "action": "ambiguous",
                        "path": str(stage),
                        "detail": "ownership metadata is missing",
                    }
                )
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
                _event(
                    "staging_recovery_ambiguous",
                    home=home,
                    path=str(stage),
                    error=str(exc),
                )
                actions.append(
                    {"action": "ambiguous", "path": str(stage), "detail": str(exc)}
                )
    return actions


def _published_destination_valid(kind: object, destination: Path) -> bool:
    if kind == "dataset":
        return all(
            (destination / name).is_file()
            for name in ("data.parquet", "schema.json", "metadata.json")
        )
    if kind == "shards":
        try:
            from glassbox.engine.batches import verify_shard_collection

            verify_shard_collection(destination)
            return True
        except Exception:
            return False
    if kind != "package" or not (destination / "manifest.json").is_file():
        return False
    try:
        manifest = json.loads(
            (destination / "manifest.json").read_text(encoding="utf-8")
        )
        files = manifest["files"]
        if not isinstance(files, dict):
            return False
        for relative, expected in files.items():
            path = (destination / relative).resolve()
            if (
                not path.is_relative_to(destination.resolve())
                or _is_reparse_point(path)
                or not path.is_file()
            ):
                return False
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
            if (
                path.stat().st_size != expected["size_bytes"]
                or digest.hexdigest() != expected["sha256"]
            ):
                return False
        return True
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return False

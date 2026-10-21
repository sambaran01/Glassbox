from __future__ import annotations

import errno
import hashlib
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import glassbox.core.staging as staging_module
import glassbox.orchestration.coordinator as coordinator_module
from glassbox.core.budget import ResourceBudget
from glassbox.core.staging import (
    create_staging_directory,
    publish_file_no_replace,
    rename_staged_directory,
)
from glassbox.engine.shards import write_parquet_shards
from glassbox.engine.types import DatasetRef
from glassbox.ingest.hashing import dataset_hash
from glassbox.orchestration.coordinator import (
    CoordinationError,
    _published_destination_valid,
    coordinated_operation,
    recover_staging,
)

_BUDGET = ResourceBudget(memory_gb=2, threads=1, time_minutes=1)


def _child_env() -> dict[str, str]:
    env = os.environ.copy()
    source = str(Path(__file__).parents[2] / "src")
    env["PYTHONPATH"] = source + os.pathsep + env.get("PYTHONPATH", "")
    return env


def _python(code: str, home: Path) -> subprocess.Popen[str]:
    env = _child_env()
    env["GLASSBOX_HOME"] = str(home)
    return subprocess.Popen(
        [sys.executable, "-c", code],
        cwd=Path(__file__).parents[2],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def test_staged_directory_publication_retries_transient_permission_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "stage"
    source.mkdir()
    (source / "artifact.txt").write_text("verified", encoding="utf-8")
    destination = tmp_path / "artifact"
    actual_rename = staging_module.os.rename
    calls = 0

    def fail_once(source_path: str | Path, destination_path: str | Path) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise PermissionError("transient host file lock")
        actual_rename(source_path, destination_path)

    monkeypatch.setattr(staging_module.os, "rename", fail_once)
    rename_staged_directory(source, destination, attempts=3)

    assert calls == 2
    assert not source.exists()
    assert (destination / "artifact.txt").read_text(encoding="utf-8") == "verified"


def test_staged_directory_publication_never_replaces_destination(
    tmp_path: Path,
) -> None:
    source = tmp_path / "stage"
    source.mkdir()
    (source / "artifact.txt").write_text("new", encoding="utf-8")
    destination = tmp_path / "artifact"
    destination.mkdir()
    (destination / "artifact.txt").write_text("existing", encoding="utf-8")

    with pytest.raises(FileExistsError):
        rename_staged_directory(source, destination)

    assert (destination / "artifact.txt").read_text(encoding="utf-8") == "existing"
    assert (source / "artifact.txt").read_text(encoding="utf-8") == "new"


def test_staged_directory_publication_normalizes_nonempty_destination_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "stage"
    source.mkdir()
    (source / "artifact.txt").write_text("new", encoding="utf-8")
    destination = tmp_path / "artifact"
    destination.mkdir()
    (destination / "artifact.txt").write_text("existing", encoding="utf-8")

    def reject_existing_directory(*_args: object) -> None:
        raise OSError(
            errno.ENOTEMPTY,
            "Directory not empty",
            str(source),
            str(destination),
        )

    monkeypatch.setattr(staging_module.os, "rename", reject_existing_directory)
    with pytest.raises(FileExistsError):
        rename_staged_directory(source, destination)

    assert (source / "artifact.txt").read_text(encoding="utf-8") == "new"
    assert (destination / "artifact.txt").read_text(encoding="utf-8") == "existing"


def test_file_publication_survives_transient_permission_error_and_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "stage.bin"
    source.write_bytes(b"complete artifact")
    destination = tmp_path / "published.bin"
    actual_rename = staging_module.os.rename
    calls = 0

    def deny_once(source_path: str | Path, destination_path: str | Path) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise PermissionError("injected transient file lock")
        actual_rename(source_path, destination_path)

    if os.name == "nt":
        monkeypatch.setattr(staging_module.os, "rename", deny_once)
        with pytest.raises(PermissionError, match="injected"):
            publish_file_no_replace(source, destination)
        assert source.read_bytes() == b"complete artifact"
        assert not destination.exists()
        monkeypatch.setattr(staging_module.os, "rename", actual_rename)
    publish_file_no_replace(source, destination)
    assert destination.read_bytes() == b"complete artifact"


def test_concurrent_file_publishers_never_replace_the_winner(tmp_path: Path) -> None:
    destination = tmp_path / "published.bin"
    gate = tmp_path / "release-publishers"
    processes: list[subprocess.Popen[str]] = []
    for index in range(2):
        source = tmp_path / f"source-{index}.bin"
        source.write_bytes(f"artifact-{index}".encode())
        code = (
            "import time; from pathlib import Path; "
            "from glassbox.core.staging import publish_file_no_replace; "
            f"source=Path({str(source)!r}); "
            f"destination=Path({str(destination)!r}); "
            f"gate=Path({str(gate)!r}); "
            "exec('while not gate.exists():\\n time.sleep(0.001)'); "
            "\ntry:\n publish_file_no_replace(source,destination); "
            "print('PUBLISHED')\nexcept FileExistsError: print('EXISTS')"
        )
        processes.append(_python(code, tmp_path / f"home-{index}"))

    gate.write_text("go", encoding="utf-8")
    try:
        outputs = [process.communicate(timeout=15)[0].strip() for process in processes]
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)

    assert sorted(outputs) == ["EXISTS", "PUBLISHED"]
    assert destination.read_bytes() in {b"artifact-0", b"artifact-1"}


def test_os_lock_serializes_processes_and_releases_on_termination(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    holder_code = """
from pathlib import Path
import os, time
from glassbox.core.budget import ResourceBudget
from glassbox.orchestration.coordinator import coordinated_operation
budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=1)
with coordinated_operation(
    Path(os.environ['GLASSBOX_HOME']), 'holder', budget
) as owner:
    print(owner['operation_id'], flush=True)
    time.sleep(30)
"""
    holder = _python(holder_code, home)
    assert holder.stdout is not None
    assert holder.stdout.readline().strip()
    competitor = _python(
        """
from pathlib import Path
import os
from glassbox.core.budget import ResourceBudget
from glassbox.orchestration.coordinator import coordinated_operation, CoordinationError
budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=1)
try:
    with coordinated_operation(
        Path(os.environ['GLASSBOX_HOME']), 'competitor', budget
    ):
        pass
except CoordinationError:
    print('BUSY')
""",
        home,
    )
    out, _ = competitor.communicate(timeout=10)
    assert out.strip() == "BUSY"
    holder.terminate()
    holder.wait(timeout=10)
    retry = _python(
        """
from pathlib import Path
import os
from glassbox.core.budget import ResourceBudget
from glassbox.orchestration.coordinator import coordinated_operation
budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=1)
with coordinated_operation(
    Path(os.environ['GLASSBOX_HOME']), 'retry', budget
):
    print('ACQUIRED')
""",
        home,
    )
    out, err = retry.communicate(timeout=10)
    assert retry.returncode == 0, err
    assert out.strip() == "ACQUIRED"


def test_simultaneous_process_starts_admit_exactly_one(tmp_path: Path) -> None:
    home = tmp_path / "home"
    go = tmp_path / "go"
    code = f"""
from pathlib import Path
import os, time
from glassbox.core.budget import ResourceBudget
from glassbox.orchestration.coordinator import coordinated_operation, CoordinationError
while not Path({str(go)!r}).exists():
    time.sleep(0.01)
budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=1)
try:
    with coordinated_operation(Path(os.environ['GLASSBOX_HOME']), 'race', budget):
        print('ACQUIRED', flush=True)
        time.sleep(0.5)
except CoordinationError:
    print('BUSY', flush=True)
"""
    first = _python(code, home)
    second = _python(code, home)
    go.write_text("go", encoding="utf-8")
    results = [first.communicate(timeout=10), second.communicate(timeout=10)]
    outputs = [stdout.strip() for stdout, _stderr in results]
    diagnostics = [
        f"returncode={process.returncode}, stderr={stderr.strip()!r}"
        for process, (_stdout, stderr) in zip((first, second), results, strict=True)
    ]
    assert sorted(outputs) == ["ACQUIRED", "BUSY"], diagnostics


def test_forced_termination_leaves_recoverable_owned_staging(tmp_path: Path) -> None:
    home = tmp_path / "home"
    code = """
from pathlib import Path
import os, time
from glassbox.core.staging import create_staging_directory
stage = create_staging_directory(
    Path(os.environ['GLASSBOX_HOME']) / 'tmp',
    kind='ingest',
    destination=Path(os.environ['GLASSBOX_HOME']) / 'datasets',
    operation_id='terminated-operation',
)
(stage / 'partial.parquet').write_bytes(b'partial')
print(stage, flush=True)
time.sleep(30)
"""
    crashed = _python(code, home)
    assert crashed.stdout is not None
    stage = Path(crashed.stdout.readline().strip())
    crashed.terminate()
    crashed.wait(timeout=10)
    assert stage.exists()
    with coordinated_operation(home, "recovery", _BUDGET) as owner:
        actions = recover_staging(home, str(owner["operation_id"]))
    assert any(
        item["action"] == "removed" and item["path"] == str(stage) for item in actions
    )
    assert not stage.exists()


def test_lock_metadata_corruption_does_not_allow_second_owner(tmp_path: Path) -> None:
    home = tmp_path / "home"
    with coordinated_operation(home, "first", _BUDGET):
        (home / ".coordination" / "operation.json").write_text("{", encoding="utf-8")
        with pytest.raises(CoordinationError, match="metadata unavailable or corrupt"):
            with coordinated_operation(home, "second", _BUDGET):
                pytest.fail("second process context acquired the lock")


def test_stale_diagnostic_pid_does_not_block_and_homes_are_independent(
    tmp_path: Path,
) -> None:
    home_a = tmp_path / "a"
    home_b = tmp_path / "b"
    owner = home_a / ".coordination" / "operation.json"
    owner.parent.mkdir(parents=True)
    owner.write_text(json.dumps({"pid": 99999999}), encoding="utf-8")
    with coordinated_operation(home_a, "one", _BUDGET):
        with coordinated_operation(home_b, "two", _BUDGET):
            assert (
                json.loads(owner.read_text(encoding="utf-8"))["operation_type"] == "one"
            )


def test_normal_and_exception_release_lock(tmp_path: Path) -> None:
    home = tmp_path / "home"
    with pytest.raises(RuntimeError):
        with coordinated_operation(home, "raises", _BUDGET):
            raise RuntimeError("injected")
    with coordinated_operation(home, "after-error", _BUDGET):
        pass
    events = [
        json.loads(line)
        for line in (home / ".coordination" / "events.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert [item["event"] for item in events] == [
        "operation_admitted",
        "operation_failed",
        "operation_admitted",
        "operation_completed",
    ]


def test_owner_metadata_retries_transient_windows_replace_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner_path = tmp_path / "operation.json"
    real_replace = os.replace
    attempts = 0

    def replace_with_transient_sharing_error(source: str, destination: Path) -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise PermissionError("simulated transient Windows sharing violation")
        real_replace(source, destination)

    monkeypatch.setattr(
        coordinator_module.os, "replace", replace_with_transient_sharing_error
    )
    coordinator_module._write_owner(owner_path, {"operation_id": "test"})

    assert attempts == 2
    assert json.loads(owner_path.read_text(encoding="utf-8")) == {
        "operation_id": "test"
    }


def test_resource_admission_rejects_low_headroom_and_releases_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        coordinator_module.psutil,
        "virtual_memory",
        lambda: types.SimpleNamespace(total=8 * 1024**3, available=128 * 1024**2),
    )
    home = tmp_path / "home"
    with pytest.raises(CoordinationError, match="requires at least 0.50 GiB"):
        with coordinated_operation(home, "blocked", _BUDGET):
            pytest.fail("work began after a failed host admission")
    monkeypatch.undo()
    with coordinated_operation(home, "retry", _BUDGET):
        pass


def test_staging_recovery_removes_owned_abandoned_stages_idempotently(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    parent = home / "datasets"
    destination = parent / ("a" * 64)
    stage = create_staging_directory(
        parent, kind="dataset", destination=destination, operation_id="old-op"
    )
    (stage / "partial").write_text("partial", encoding="utf-8")
    first = recover_staging(home, "new-op")
    second = recover_staging(home, "newer-op")
    assert first == [
        {"action": "removed", "path": str(stage), "detail": "abandoned owned staging"}
    ]
    assert second == []
    assert not stage.exists()


def test_staging_recovery_preserves_missing_corrupt_active_and_published(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    parent = home / "experiments" / "exp"
    parent.mkdir(parents=True)
    missing = parent / ".glassbox-stage-missing-package-random"
    missing.mkdir()
    malformed = create_staging_directory(
        parent, kind="package", destination=parent / "bad", operation_id="bad-op"
    )
    malformed.with_name(malformed.name + ".owner.json").write_text(
        "{", encoding="utf-8"
    )
    active = create_staging_directory(
        parent, kind="package", destination=parent / "active", operation_id="current"
    )
    published = create_staging_directory(
        parent, kind="package", destination=parent / "done", operation_id="old"
    )
    (parent / "done").mkdir()
    result = recover_staging(home, "current")
    assert {item["action"] for item in result} == {"ambiguous"}
    assert (
        missing.exists()
        and malformed.exists()
        and active.exists()
        and published.exists()
    )


def test_recovery_rejects_reparse_stage_without_following_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    parent = home / "datasets"
    parent.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    stage = create_staging_directory(
        parent, kind="dataset", destination=parent / ("b" * 64), operation_id="linked"
    )
    original = coordinator_module._is_reparse_point
    monkeypatch.setattr(
        coordinator_module,
        "_is_reparse_point",
        lambda path: path == stage or original(path),
    )
    result = recover_staging(home, "new")
    assert result[0]["action"] == "ambiguous"
    assert outside.exists()
    assert stage.exists()


def test_published_package_is_verified_and_never_scavenged(tmp_path: Path) -> None:
    home = tmp_path / "home"
    parent = home / "experiments" / "exp"
    destination = parent / "package"
    stage = create_staging_directory(
        parent, kind="package", destination=destination, operation_id="old"
    )
    payload = stage / "README.md"
    payload.write_text("complete", encoding="utf-8")
    digest = hashlib.sha256(payload.read_bytes()).hexdigest()
    (stage / "manifest.json").write_text(
        json.dumps(
            {
                "manifest_schema_version": 1,
                "files": {"README.md": {"size_bytes": 8, "sha256": digest}},
            }
        ),
        encoding="utf-8",
    )
    stage.rename(destination)
    marker = stage.with_name(stage.name + ".owner.json")
    assert _published_destination_valid("package", destination)
    recovered = recover_staging(home, "next")
    assert recovered[0]["action"] == "completed"
    assert destination.is_dir()
    assert not marker.exists()


def test_shard_stage_recovery_removes_owned_orphan_and_keeps_published_shards(
    tmp_path: Path,
) -> None:
    from glassbox.engine.batches import verify_shard_collection

    home = tmp_path / "home"
    parent = tmp_path / "external-output"
    parent.mkdir()
    destination = parent / "shards"
    abandoned = create_staging_directory(
        parent, kind="shards", destination=destination, operation_id="abandoned"
    )
    (abandoned / "partial.parquet").write_bytes(b"partial")
    removed = recover_staging(home, "new", additional_roots=[parent])
    assert removed[0]["action"] == "removed"
    assert not abandoned.exists()

    source = tmp_path / "registered.parquet"
    pq.write_table(pa.table({"row_id": [0, 1, 2], "target": [0, 1, 0]}), source)
    fingerprint = dataset_hash(source)
    owner_stage = create_staging_directory(
        parent, kind="shards", destination=destination, operation_id="published"
    )
    write_parquet_shards(
        DatasetRef(path=source),
        destination,
        dataset_fingerprint=fingerprint,
        split_identity=f"all:{fingerprint}",
        partition_role="all",
        partition_identity=hashlib.sha256(b"all-partition").hexdigest(),
        budget=_BUDGET,
        rows_per_shard=2,
        batch_rows=1,
        max_batch_bytes=4096,
    )
    owner_stage.rmdir()
    marker = owner_stage.with_name(owner_stage.name + ".owner.json")
    assert marker.is_file()
    assert _published_destination_valid("shards", destination)
    completed = recover_staging(home, "newer", additional_roots=[parent])
    assert completed[0]["action"] == "completed"
    assert not marker.exists()
    assert verify_shard_collection(destination).row_count == 3

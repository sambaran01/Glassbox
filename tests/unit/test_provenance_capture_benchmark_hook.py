"""Keep the provenance-disabled benchmark switch isolated to its child."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path


def test_capture_disabled_hook_only_suppresses_benchmark_child_writes(
    tmp_path: Path,
) -> None:
    repo_root = Path(__file__).parents[2]
    source_dir = tmp_path / "generated"
    source_dir.mkdir()
    runtime_source = repo_root / "src" / "glassbox" / "provenance" / "runtime.py"
    shutil.copyfile(runtime_source, source_dir / "provenance_runtime.py")
    hook_dir = repo_root / "benchmarks" / "provenance_capture_disabled"
    script = source_dir / "training_probe.py"
    script.write_text(
        textwrap.dedent(
            """\
            from pathlib import Path

            from provenance_runtime import (
                ExecutionEventWriter,
                assignment_codes,
                write_split_assignments,
                write_runtime_manifest,
            )

            root = Path(__file__).parent
            writer = ExecutionEventWriter(
                root / "events.jsonl",
                training_run_id="probe",
                training_job_id=None,
                dataset_fingerprint="a" * 64,
                plan_identity=None,
                canonical_ir_identity=None,
                generated_script_sha256="b" * 64,
                executed_script_sha256="b" * 64,
            )
            writer.record("split_established", "probe", rows=2)
            assignments = assignment_codes(2, [0, 1], [0], [1], [], [0])
            counts = write_split_assignments(
                root / "split.bin", memoryview(assignments)
            )
            write_runtime_manifest(root / "split-provenance.json", {"rows": 2})
            print(writer.count, counts)
            """
        ),
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["GLASSBOX_PROVENANCE_BENCHMARK_CAPTURE"] = "disabled"
    environment["PYTHONPATH"] = os.pathsep.join((str(hook_dir), str(source_dir)))

    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=source_dir,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("0 ")
    assert not (source_dir / "events.jsonl").exists()
    assert (source_dir / "split.bin").read_bytes() == b""
    assert not (source_dir / "split-provenance.json").exists()

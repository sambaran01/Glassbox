"""Benchmark-only no-capture control for generated training subprocesses.

This module is imported only when the paired benchmark explicitly adds this
directory to the child process PYTHONPATH and sets the benchmark mode marker.
It is not a Glassbox runtime setting and is never injected by production jobs.
"""

from __future__ import annotations

import os
from pathlib import Path

if os.environ.get("GLASSBOX_PROVENANCE_BENCHMARK_CAPTURE") == "disabled":
    import provenance_runtime

    marker_value = os.environ.get("GLASSBOX_PROVENANCE_BENCHMARK_HOOK_MARKER")
    if marker_value:
        Path(marker_value).write_bytes(b"loaded")

    class _DisabledExecutionEventWriter:
        def __init__(self, path: Path, **_: object) -> None:
            self.path = path
            self._count = 0

        def record(self, *_: object, **__: object) -> None:
            return None

        @property
        def count(self) -> int:
            return self._count

    def _no_assignment_codes(*_: object, **__: object) -> bytes:
        return b""

    def _no_split_artifact(path: Path, _: object) -> dict[str, int]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        return {
            "excluded": 0,
            "train": 0,
            "validation": 0,
            "test": 0,
            "omitted": 0,
            "train_not_fitted": 0,
        }

    def _no_runtime_manifest(_: Path, __: object) -> None:
        return None

    provenance_runtime.ExecutionEventWriter = _DisabledExecutionEventWriter  # type: ignore[misc,assignment]
    provenance_runtime.assignment_codes = _no_assignment_codes  # type: ignore[assignment]
    provenance_runtime.write_split_assignments = _no_split_artifact  # type: ignore[assignment]
    provenance_runtime.write_runtime_manifest = _no_runtime_manifest  # type: ignore[assignment]

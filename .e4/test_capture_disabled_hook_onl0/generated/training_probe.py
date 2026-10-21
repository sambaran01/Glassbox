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

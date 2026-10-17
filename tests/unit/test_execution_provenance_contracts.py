from __future__ import annotations

import hashlib

import numpy as np
import pytest
from pydantic import ValidationError

from glassbox.provenance.artifacts import MappedPartitionLabels
from glassbox.provenance.models import ExecutionEvent, SplitArtifactReference
from glassbox.provenance.runtime import (
    assignment_codes,
    verify_split_assignment_file,
    write_split_assignments,
)

_HASH = "a" * 64


def test_compact_assignments_bind_physical_rows_and_filtering(tmp_path) -> None:
    path = tmp_path / "split-assignments.bin"
    codes = bytes([0, 1, 2, 3, 4, 5])
    counts = write_split_assignments(path, codes)

    assert counts == {
        "excluded": 1,
        "train": 1,
        "validation": 1,
        "test": 1,
        "omitted": 1,
        "train_not_fitted": 1,
    }
    assert verify_split_assignment_file(path, expected_rows=6) == counts
    with MappedPartitionLabels(path, expected_rows=6) as labels:
        assert list(labels) == [
            "omitted",
            "train",
            "validation",
            "test",
            "omitted",
            "train",
        ]
        assert labels[-1] == "train"


def test_compact_assignment_verifier_rejects_truncation_and_unknown_codes(
    tmp_path,
) -> None:
    path = tmp_path / "split-assignments.bin"
    write_split_assignments(path, bytes([1, 2]))
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(ValueError, match="truncated"):
        verify_split_assignment_file(path)


def test_duplicate_valued_physical_rows_keep_distinct_partition_identity(
    tmp_path,
) -> None:
    path = tmp_path / "split-assignments.bin"
    codes = assignment_codes(
        4,
        eligible_rows=np.array([0, 1, 2]),
        train_indices=np.array([0]),
        validation_indices=np.array([1]),
        test_indices=np.array([2]),
        fit_train_indices=np.array([0]),
    )
    write_split_assignments(path, memoryview(codes))
    with MappedPartitionLabels(path, expected_rows=4) as labels:
        # Rows 0 and 1 may have identical values but remain distinct ordinals.
        assert labels[0] == "train"
        assert labels[1] == "validation"
        assert labels[2] == "test"
        assert labels[3] == "omitted"

    write_split_assignments(path, bytes([1, 2]))
    path.write_bytes(path.read_bytes()[:16] + bytes([9, 2]))
    with pytest.raises(ValueError, match="invalid code"):
        verify_split_assignment_file(path)


def test_split_contract_rejects_inconsistent_counts() -> None:
    with pytest.raises(ValidationError, match="cover every physical row"):
        SplitArtifactReference(
            format="glassbox-row-partitions-v1",
            path="metadata/split-assignments.bin",
            sha256=_HASH,
            size_bytes=18,
            dataset_fingerprint=_HASH,
            schema_fingerprint=_HASH,
            training_run_id="run-1",
            plan_identity=_HASH,
            split_identity=_HASH,
            split_strategy="random",
            split_implementation="glassbox.split/1",
            filtering_identity=_HASH,
            row_identity="registered_parquet_physical_ordinal",
            row_count=2,
            partition_counts={
                "excluded": 0,
                "train": 1,
                "validation": 0,
                "test": 0,
                "omitted": 0,
                "train_not_fitted": 0,
            },
            fit_row_count=1,
        )


def test_execution_event_is_strict_and_keeps_fit_boundary_explicit() -> None:
    script_hash = hashlib.sha256(b"training.py").hexdigest()
    event = ExecutionEvent(
        sequence=0,
        event_type="preprocessing_fit_completed",
        operation_id="numeric_imputer",
        operation_version="1",
        training_run_id="job-1",
        training_job_id="job-1",
        dataset_fingerprint=_HASH,
        plan_identity=_HASH,
        canonical_ir_identity=_HASH,
        generated_script_sha256=script_hash,
        executed_script_sha256=script_hash,
        input_partition="train",
        fit_partition="train",
        rows=12,
    )
    assert event.fit_partition == "train"
    with pytest.raises(ValidationError):
        ExecutionEvent.model_validate({**event.model_dump(), "unexpected": True})

"""Small deterministic checks for the separately opted-in M4 scale harness."""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow.parquet as pq
from benchmarks.m4_acceptance import ROWS, SPEC_PATH, _generate


def test_acceptance_spec_freezes_exact_dataset_and_resources() -> None:
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    assert spec["schema_version"] == "glassbox.m4_acceptance.v1"
    assert spec["dataset"]["rows"] == ROWS == 2_000_000
    assert spec["dataset"]["seed"] == 512
    assert spec["resources"]["configured_memory_gib"] == 2
    assert spec["resources"]["threads"] == 1
    assert spec["resources"]["os_enforced_memory_limit"] is False


def test_streaming_acceptance_generator_is_repeatable_and_row_stable(
    tmp_path: Path,
) -> None:
    first, second = tmp_path / "first.parquet", tmp_path / "second.parquet"
    first_result = _generate(first, rows=4_000, seed=512, chunk_rows=1_000)
    second_result = _generate(second, rows=4_000, seed=512, chunk_rows=1_000)
    first_table = pq.read_table(first)
    second_table = pq.read_table(second)
    assert first_result["sha256"] == second_result["sha256"]
    assert first_table.equals(second_table)
    assert first_table.num_rows == 4_000
    assert first_table.schema.names == [
        "row_id",
        "signal_a",
        "signal_b",
        "signal_c",
        "member_flag",
        "target",
    ]
    row_ids = first_table.column("row_id").to_numpy()
    assert (row_ids == range(4_000)).all()
    assert first_table.column("signal_a").null_count > 0
    assert first_table.column("signal_b").null_count > 0
    assert first_table.column("signal_c").null_count > 0
    assert 0.2 < first_result["positive_rows"] / 4_000 < 0.8

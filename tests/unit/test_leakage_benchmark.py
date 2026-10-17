from __future__ import annotations

import numpy as np
import pyarrow.parquet as pq
from benchmarks.leakage_realistic import (
    _temporary_usage,
    benchmark_split,
    write_wide_fixture,
)


def test_wide_benchmark_fixture_is_deterministic_and_mixed(tmp_path) -> None:
    path = tmp_path / "wide.parquet"
    write_wide_fixture(path, rows=128, chunk_rows=32)
    table = pq.read_table(path)
    assert table.num_rows == 128
    assert table.num_columns == 20
    assert (
        table.schema.field("observed_at").type
        == pq.read_schema(path).field("observed_at").type
    )
    assert table["entity_id"].to_pylist()[0] == table["entity_id"].to_pylist()[25]
    target = np.asarray(table["target_value"].to_numpy(), dtype=np.float32)
    left = np.asarray(table["measure_00"].to_numpy(), dtype=np.float32)
    right = np.asarray(table["measure_01"].to_numpy(), dtype=np.float32)
    eligible = np.isfinite(target)
    assert np.array_equal(target[eligible], (left + right)[eligible])

    fingerprint = "a" * 64
    first = benchmark_split(128, fingerprint)
    second = benchmark_split(128, fingerprint)
    assert first == second
    assert first.labels[:76] == ("train",) * 76
    assert first.labels[76:102] == ("validation",) * 26
    assert first.labels[102:] == ("test",) * 26


def test_temporary_disk_sampler_tolerates_removed_spill_file(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "source.parquet"
    spill = tmp_path / "spill.tmp"
    source.write_bytes(b"source")
    spill.write_bytes(b"temporary")
    original_is_file = type(source).is_file

    def remove_before_stat(path) -> bool:
        if path == spill:
            spill.unlink()
            return True
        return original_is_file(path)

    monkeypatch.setattr(type(source), "is_file", remove_before_stat)
    assert _temporary_usage(tmp_path, source) == 0

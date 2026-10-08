from __future__ import annotations

import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from benchmarks.generate import generate
from benchmarks.harness import measure_subprocess

from glassbox.ingest.hashing import dataset_hash


def test_dataset_hash_is_pinned_for_fixed_generated_data(tmp_path: Path) -> None:
    path = tmp_path / "fixed.parquet"
    generate(rows=1_000, cols=50, out=path, seed=42, chunk_rows=250)
    assert (
        dataset_hash(path)
        == "e6d9628c70c8281b32742c130be1a5c121db7454842613235a73757225ad7c42"
    )


def test_dataset_hash_is_independent_of_reader_batch_size(tmp_path: Path) -> None:
    path = tmp_path / "data.parquet"
    pq.write_table(
        pa.table({"number": list(range(150_000)), "label": ["x"] * 150_000}),
        path,
        row_group_size=18_000,
    )
    expected = dataset_hash(path, batch_rows=65_536)
    assert dataset_hash(path, batch_rows=8_192) == expected
    assert dataset_hash(path, batch_rows=100_000) == expected


@pytest.mark.slow
def test_hashing_500k_rows_stays_under_measured_rss_ceiling(tmp_path: Path) -> None:
    path = tmp_path / "500k.parquet"
    generate(rows=500_000, cols=50, out=path, seed=42, chunk_rows=100_000)
    result = measure_subprocess(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; from glassbox.ingest.hashing import "
            "dataset_hash; print(dataset_hash(Path(r'" + str(path) + "')))",
        ],
        cwd=Path(__file__).resolve().parents[2],
    )
    assert result.exit_code == 0, result.stderr_tail
    # Post-fix 1M-4M hash runs peaked near 220 MB process RSS; 350 MB allows
    # room for platform/import variance while still rejecting row-proportional growth.
    assert result.peak_rss_mb < 350

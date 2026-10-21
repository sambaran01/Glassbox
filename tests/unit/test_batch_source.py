"""Tests for deterministic shard publication and BatchSource reads."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.core.budget import ResourceBudget
from glassbox.engine.batches import ParquetShardBatchSource, verify_shard_collection
from glassbox.engine.shards import write_parquet_shards
from glassbox.engine.types import DatasetRef
from glassbox.ingest.hashing import dataset_hash, parquet_schema, schema_hash
from glassbox.modeling.split import SplitSpec, make_split
from tests.resource_requirements import require_glassbox_cli_test_memory


def _dataset(path: Path, rows: int = 17) -> tuple[str, str]:
    table = pa.table(
        {
            "row_id": pa.array(range(rows), type=pa.int64()),
            "number": pa.array(
                [None if index % 5 == 0 else float(index) for index in range(rows)],
                type=pa.float64(),
            ),
            "category": pa.array(
                [
                    None if index % 7 == 0 else f"group-{index % 3}"
                    for index in range(rows)
                ],
                type=pa.string(),
            ),
            "when": pa.array(
                pd.date_range("2024-01-01", periods=rows, tz="UTC").to_pydatetime()
            ),
            "target": pa.array([index % 2 for index in range(rows)], type=pa.int64()),
        }
    )
    pq.write_table(table, path, row_group_size=4)
    fingerprint = dataset_hash(path)
    return fingerprint, schema_hash(parquet_schema(path))


def _write(
    source: Path,
    destination: Path,
    fingerprint: str,
    *,
    row_indices: np.ndarray[tuple[int, ...], np.dtype[np.int64]] | None = None,
) -> object:
    return write_parquet_shards(
        DatasetRef(path=source),
        destination,
        dataset_fingerprint=fingerprint,
        split_identity="split-test-identity",
        partition_role="train" if row_indices is not None else "all",
        partition_identity=hashlib.sha256(b"partition-test").hexdigest(),
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=5),
        rows_per_shard=5,
        batch_rows=2,
        max_batch_bytes=8192,
        row_indices=row_indices,
    )


def _read_all(source: ParquetShardBatchSource) -> pa.Table:
    batches = list(source.iter_batches(2))
    return pa.Table.from_batches(batches, schema=source.schema)


def test_full_dataset_shards_repeat_with_stable_order_and_projection(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.parquet"
    fingerprint, _ = _dataset(source_path)
    output = tmp_path / "shards"
    manifest = _write(source_path, output, fingerprint)
    reader = ParquetShardBatchSource(output)

    assert reader.row_count == 17
    assert len(manifest.shards) == 4
    rebuilt = _write(source_path, tmp_path / "shards-rebuilt", fingerprint)
    assert rebuilt.integrity_sha256 == manifest.integrity_sha256
    first = _read_all(reader)
    second = _read_all(reader)
    assert first.equals(second)
    assert first.column("row_id").to_pylist() == list(range(17))
    assert first.column("target").to_pylist() == [index % 2 for index in range(17)]
    projected = list(reader.iter_batches(2, columns=["category", "row_id"]))
    assert projected[0].schema.names == ["category", "row_id"]
    assert pa.Table.from_batches(projected).column("row_id").to_pylist() == list(
        range(17)
    )

    partial = reader.iter_batches(2)
    next(partial)
    partial.close()
    assert _read_all(reader).equals(first)
    assert verify_shard_collection(output).integrity_sha256 == manifest.integrity_sha256


def test_explicit_partition_indices_are_not_recomputed_and_are_source_ordered(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.parquet"
    fingerprint, _ = _dataset(source_path)
    selected = np.asarray([12, 1, 8, 3, 15], dtype=np.int64)
    output = tmp_path / "train"
    _write(source_path, output, fingerprint, row_indices=selected)
    reader = ParquetShardBatchSource(
        output,
        expected_dataset_fingerprint=fingerprint,
        expected_split_identity="split-test-identity",
    )
    table = _read_all(reader)
    assert table.column("row_id").to_pylist() == [1, 3, 8, 12, 15]
    assert table.column("target").to_pylist() == [1, 1, 0, 0, 1]
    expected_indices_hash = hashlib.sha256(selected.tobytes()).hexdigest()
    assert reader.manifest.selected_row_indices_sha256 == expected_indices_hash
    with pytest.raises(ValueError, match="split identity mismatch"):
        ParquetShardBatchSource(output, expected_split_identity="another-split")


def test_existing_split_membership_is_preserved_across_shard_roles(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.parquet"
    fingerprint, _ = _dataset(source_path, rows=60)
    source_table = pq.read_table(source_path)
    labels = np.asarray(source_table.column("target").to_pylist(), dtype=np.int64)
    split_spec = SplitSpec(seed=37)
    split = make_split(labels, split_spec, run_id="shard-test")
    digest = hashlib.sha256()
    digest.update(fingerprint.encode("utf-8"))
    digest.update(
        json.dumps(
            split_spec.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    )
    digest.update(split.train_indices.tobytes())
    digest.update(split.valid_indices.tobytes())
    split_identity = digest.hexdigest()
    roles = {
        "train": split.train_indices,
        "validation": split.valid_indices,
        "test": split.test_set.access("shard-test"),
    }
    reconstructed: dict[str, list[int]] = {}
    for role, indices in roles.items():
        partition_identity = hashlib.sha256(
            split_identity.encode("ascii") + role.encode("ascii") + indices.tobytes()
        ).hexdigest()
        output = tmp_path / role
        write_parquet_shards(
            DatasetRef(path=source_path),
            output,
            dataset_fingerprint=fingerprint,
            split_identity=split_identity,
            partition_role=role,
            partition_identity=partition_identity,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=5),
            rows_per_shard=8,
            batch_rows=3,
            max_batch_bytes=8192,
            row_indices=indices,
        )
        reader = ParquetShardBatchSource(output)
        rows = _read_all(reader)
        row_ids = [int(value) for value in rows.column("row_id").to_pylist()]
        expected = sorted(int(value) for value in indices)
        assert row_ids == expected
        expected_targets = [labels[index] for index in expected]
        assert rows.column("target").to_pylist() == expected_targets
        assert reader.manifest.partition_role == role
        reconstructed[role] = row_ids

    train_rows = set(reconstructed["train"])
    valid_rows = set(reconstructed["validation"])
    test_rows = set(reconstructed["test"])
    assert not train_rows & valid_rows
    assert not train_rows & test_rows
    assert not valid_rows & test_rows
    assert train_rows | valid_rows | test_rows == set(range(60))


def test_reader_rejects_corruption_projection_and_invalid_batch_size(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.parquet"
    fingerprint, _ = _dataset(source_path)
    output = tmp_path / "shards"
    _write(source_path, output, fingerprint)
    reader = ParquetShardBatchSource(output)

    with pytest.raises(ValueError, match="batch_size"):
        list(reader.iter_batches(0))
    with pytest.raises(ValueError, match="unknown columns"):
        list(reader.iter_batches(2, columns=["not_a_column"]))
    with pytest.raises(ValueError, match="duplicate columns"):
        list(reader.iter_batches(2, columns=["row_id", "row_id"]))

    shard = output / reader.manifest.shards[0].name
    shard.write_bytes(shard.read_bytes() + b"tamper")
    with pytest.raises(ValueError, match="integrity check failed"):
        ParquetShardBatchSource(output)


def test_resource_admission_rejects_an_impossible_row_and_empty_partitions_work(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.parquet"
    fingerprint, _ = _dataset(source_path)
    with pytest.raises(ValueError, match="one estimated row"):
        write_parquet_shards(
            DatasetRef(path=source_path),
            tmp_path / "rejected",
            dataset_fingerprint=fingerprint,
            split_identity="split-empty-test",
            partition_role="train",
            partition_identity=hashlib.sha256(b"none").hexdigest(),
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=5),
            max_batch_bytes=1024,
            row_indices=np.asarray([], dtype=np.int64),
        )

    empty_output = tmp_path / "empty"
    _write(
        source_path,
        empty_output,
        fingerprint,
        row_indices=np.asarray([], dtype=np.int64),
    )
    empty_reader = ParquetShardBatchSource(empty_output)
    assert empty_reader.row_count == 0
    assert list(empty_reader.iter_batches(1)) == []


def test_failed_write_and_repeated_publication_preserve_existing_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import glassbox.engine.shards as shards_module

    source_path = tmp_path / "source.parquet"
    fingerprint, _ = _dataset(source_path)
    valid_output = tmp_path / "valid"
    _write(source_path, valid_output, fingerprint)
    original_manifest = (valid_output / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError):
        _write(source_path, valid_output, fingerprint)
    assert (valid_output / "manifest.json").read_bytes() == original_manifest

    failed_output = tmp_path / "failed"

    def fail_hash(_: Path) -> str:
        raise OSError("injected shard hash failure")

    monkeypatch.setattr(shards_module, "_sha256_file", fail_hash)
    with pytest.raises(OSError, match="injected"):
        _write(source_path, failed_output, fingerprint)
    assert not failed_output.exists()
    assert not list(tmp_path.glob(".glassbox-stage-*-shards-*"))


def test_cli_shard_and_verify_registered_dataset(tmp_path: Path) -> None:
    require_glassbox_cli_test_memory(
        purpose="registered dataset shard-and-verify CLI workflow"
    )
    source = tmp_path / "source.csv"
    pd.DataFrame({"x": range(20), "label": [index % 2 for index in range(20)]}).to_csv(
        source, index=False
    )
    home = tmp_path / "glassbox-home"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
    }
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(source), "--quiet"], env=env)
    assert ingested.exit_code == 0, ingested.output
    listed = runner.invoke(app, ["datasets", "list", "--format", "json"], env=env)
    assert listed.exit_code == 0, listed.output
    import json

    dataset_id = str(json.loads(listed.stdout)[0]["dataset_hash"])
    output = tmp_path / "cli-shards"
    created = runner.invoke(
        app,
        [
            "data",
            "shard",
            dataset_id[:8],
            "--output",
            str(output),
            "--max-batch-mb",
            "1",
        ],
        env=env,
    )
    assert created.exit_code == 0, created.output
    verified = runner.invoke(app, ["data", "verify-shards", str(output)], env=env)
    assert verified.exit_code == 0, verified.output
    assert '"row_count": 20' in verified.stdout

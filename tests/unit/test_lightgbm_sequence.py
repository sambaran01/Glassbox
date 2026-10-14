"""LightGBM's installed public Sequence contract over verified shards."""

from __future__ import annotations

import hashlib
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.engine.batches import ParquetShardBatchSource
from glassbox.engine.lightgbm_sequence import ShardSequence
from glassbox.engine.shards import write_parquet_shards
from glassbox.engine.types import DatasetRef
from glassbox.ingest.hashing import dataset_hash
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.incremental_config import LightGBMSequenceConfig
from glassbox.modeling.lightgbm_sequence import (
    _lightgbm_params,
    lightgbm_sequence_memory_estimate,
)


def _shards(tmp_path: Path) -> tuple[ParquetShardBatchSource, np.ndarray]:
    values = np.arange(60, dtype=np.float64).reshape(20, 3)
    frame = pd.DataFrame(
        {"a": values[:, 0], "b": values[:, 1], "target": values[:, 2] % 2}
    )
    parquet = tmp_path / "data.parquet"
    pq.write_table(
        pa.Table.from_pandas(frame, preserve_index=False), parquet, row_group_size=4
    )
    fingerprint = dataset_hash(parquet)
    identity = hashlib.sha256(b"train-partition").hexdigest()
    write_parquet_shards(
        DatasetRef(path=parquet),
        tmp_path / "shards",
        dataset_fingerprint=fingerprint,
        split_identity="sequence-test-split",
        partition_role="train",
        partition_identity=identity,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=5),
        rows_per_shard=8,
        batch_rows=4,
        max_batch_bytes=8192,
    )
    return ParquetShardBatchSource(tmp_path / "shards"), values[:, :2].astype(
        np.float32
    )


def test_sequence_random_access_and_ranges_preserve_row_order(tmp_path: Path) -> None:
    source, expected = _shards(tmp_path)
    sequence = ShardSequence(
        source,
        columns=["a", "b"],
        batch_size=3,
        cache_bytes=4096,
        max_row_group_bytes=8192,
    )
    assert len(sequence) == 20
    np.testing.assert_array_equal(sequence[7], expected[7])
    np.testing.assert_array_equal(sequence[2:5], expected[2:5])
    np.testing.assert_array_equal(sequence[[18, 1, 9]], expected[[18, 1, 9]])
    assert sequence.cache_peak_bytes <= sequence.cache_bytes
    assert sequence.partition_identity == source.partition_identity
    with pytest.raises(IndexError, match="out of range"):
        _ = sequence[20]
    with pytest.raises(ValueError, match="contiguous slices"):
        _ = sequence[::2]
    with pytest.raises(ValueError, match="configured batch size"):
        _ = sequence[2:11]


def test_lightgbm_dataset_constructs_from_public_sequence_contract(
    tmp_path: Path,
) -> None:
    source, expected = _shards(tmp_path)
    sequence = ShardSequence(
        source,
        columns=["a", "b"],
        batch_size=5,
        cache_bytes=4096,
        max_row_group_bytes=8192,
    )
    labels = np.arange(len(sequence), dtype=np.int32) % 2
    dataset = lgb.Dataset(
        sequence,
        label=labels,
        feature_name=["a", "b"],
        params={"max_bin": 15, "num_threads": 1, "verbosity": -1},
    )
    dataset.construct()
    assert dataset.num_data() == len(expected)
    assert dataset.num_feature() == 2


def test_sequence_rejects_unbounded_row_group_and_bad_projection(
    tmp_path: Path,
) -> None:
    source, _ = _shards(tmp_path)
    with pytest.raises(ValueError, match="unknown columns"):
        ShardSequence(
            source,
            columns=["missing"],
            batch_size=4,
            cache_bytes=4096,
            max_row_group_bytes=8192,
        )
    with pytest.raises(ValueError, match="exceeds the configured decoded byte cap"):
        ShardSequence(
            source,
            columns=["a", "b"],
            batch_size=4,
            cache_bytes=4096,
            max_row_group_bytes=1,
        )


def test_lightgbm_parameter_and_resource_estimates_are_explicit() -> None:
    config = LightGBMSequenceConfig(
        sequence_cache_mb=2,
        max_row_group_mb=4,
        dataset_memory_multiplier=5.0,
    )
    with pytest.raises(ValueError, match="unsupported out-of-core LightGBM parameters"):
        _lightgbm_params(
            ModelSpec(name="lightgbm", params={"unknown_option": 3}),
            "regression",
            1,
            19,
        )
    with pytest.raises(ValueError, match="num_leaves"):
        _lightgbm_params(
            ModelSpec(name="lightgbm", params={"num_leaves": 1}),
            "regression",
            1,
            19,
        )
    parts = lightgbm_sequence_memory_estimate(
        train_rows=1000,
        validation_rows=250,
        feature_count=12,
        target_row_bytes=16,
        settings=config,
    )
    assert parts["sequence_cache_bytes"] == 4 * 1024**2
    assert parts["max_decoded_row_group_temporary_bytes"] == 12 * 1024**2
    assert parts["training_native_dataset_bytes"] > 1000 * 12

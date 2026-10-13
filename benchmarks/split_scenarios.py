"""Measured target-aware train/validation/test split construction."""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from glassbox.modeling.split import split_indices


def run_split_scenario(scenario: str, dataset: Path) -> dict[str, object]:
    """Measure one deterministic split over generated labels and row metadata."""
    if scenario not in {"split_temporal", "split_group"}:
        raise ValueError(f"Unknown split scenario: {scenario}")
    table = pq.read_table(dataset, columns=["churn", "event_date"])
    labels = table["churn"].to_numpy(zero_copy_only=False)
    timestamps = table["event_date"].to_numpy(zero_copy_only=False)
    missing_timestamps = np.isnat(timestamps)
    groups = np.arange(len(labels), dtype=np.int64) // 10
    started = time.perf_counter()
    if scenario == "split_temporal":
        labels = labels[~missing_timestamps]
        timestamps = timestamps[~missing_timestamps]
        train, valid, test, reason = split_indices(
            labels,
            len(labels),
            42,
            "temporal",
            (0.6, 0.2, 0.2),
            timestamps=timestamps,
        )
    else:
        train, valid, test, reason = split_indices(
            labels,
            len(labels),
            42,
            "group",
            (0.6, 0.2, 0.2),
            groups=groups,
        )
    seconds = time.perf_counter() - started
    no_overlap = (
        set(groups[train]).isdisjoint(groups[valid])
        and set(groups[train]).isdisjoint(groups[test])
        and set(groups[valid]).isdisjoint(groups[test])
    )
    return {
        "scenario": scenario,
        "status": "succeeded",
        "split_seconds": seconds,
        "rows": len(labels),
        "source_rows": table.num_rows,
        "rows_excluded_missing_timestamps": (
            int(np.sum(missing_timestamps)) if scenario == "split_temporal" else 0
        ),
        "partition_rows": {
            "train": len(train),
            "validation": len(valid),
            "test": len(test),
        },
        "sampling_fraction": 1.0,
        "group_overlap": not no_overlap if scenario == "split_group" else None,
        "reason": reason,
        "cache_hit": False,
    }

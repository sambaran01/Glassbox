"""Streaming generator for deterministic mixed-type Parquet datasets."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

Task = Literal["binary", "regression"]

FLOAT_COLUMNS = tuple(f"normal_{index:02d}" for index in range(1, 15)) + (
    "lognormal_value",
    "heavy_outlier_value",
    "constant_value",
    "near_constant_value",
    "normal_15",
    "normal_16",
)
INTEGER_COLUMNS = (
    "visit_count",
    "purchase_count",
    "support_tickets",
    "zero_inflated_count",
    "days_since_signup",
)
LOW_CARDINALITY_COLUMNS = (
    "region",
    "plan_type",
    "device_type",
    "acquisition_channel",
    "payment_method",
    "country_group",
    "browser",
    "support_tier",
    "account_segment",
    "language",
)
HIGH_CARDINALITY_COLUMNS = ("email_domain_id", "merchant_id")
DATE_COLUMNS = ("signup_date", "event_date", "post_event_date")
BASE_COLUMNS = (
    "customer_id",
    *FLOAT_COLUMNS,
    *INTEGER_COLUMNS,
    *LOW_CARDINALITY_COLUMNS,
    *HIGH_CARDINALITY_COLUMNS,
    "is_enterprise",
    *DATE_COLUMNS,
    "target",
    "refund_status",
)

# Null rates live in one place so metadata and generated masks cannot drift.
NULL_RATE_CONFIG: dict[str, float | tuple[float, ...]] = {
    "customer_id": 0.0,
    **{name: (index % 4) * 0.05 for index, name in enumerate(FLOAT_COLUMNS)},
    "constant_value": 0.0,
    "near_constant_value": 0.0,
    "visit_count": 0.05,
    "purchase_count": 0.10,
    "support_tickets": 0.15,
    "zero_inflated_count": 0.20,
    "days_since_signup": 0.25,
    "region": 0.05,
    "plan_type": 0.10,
    "device_type": 0.15,
    "acquisition_channel": 0.20,
    "payment_method": 0.25,
    "country_group": 0.30,
    "browser": 0.05,
    "support_tier": 0.10,
    "account_segment": 0.15,
    "language": 0.20,
    "email_domain_id": 0.05,
    "merchant_id": 0.10,
    "is_enterprise": 0.05,
    "signup_date": 0.10,
    "event_date": 0.15,
    "post_event_date": 0.10,
    "churn": 0.0,
    "price": 0.0,
    "refund_status": 0.01,
    "__filler_numeric__": (0.05, 0.15, 0.25),
}

LOW_CARDINALITY_LEVELS: dict[str, tuple[str, ...]] = {
    "region": ("north", "south", "east", "west", "central"),
    "plan_type": ("free", "basic", "plus", "premium"),
    "device_type": ("web", "ios", "android", "tablet"),
    "acquisition_channel": ("search", "social", "referral", "direct"),
    "payment_method": ("card", "wallet", "bank", "invoice"),
    "country_group": ("group_a", "group_b", "group_c", "group_d"),
    "browser": ("chrome", "safari", "firefox", "other"),
    "support_tier": ("none", "standard", "priority"),
    "account_segment": ("consumer", "small_business", "enterprise"),
    "language": ("en", "es", "fr", "de", "other"),
}


@dataclass(frozen=True)
class ColumnInfo:
    """Ground-truth role and missing-value rate for a generated column."""

    role: str
    null_rate: float


def _role_for(name: str) -> str:
    if name == "customer_id":
        return "identifier"
    if name == "constant_value":
        return "constant"
    if name == "near_constant_value":
        return "near_constant"
    if name in HIGH_CARDINALITY_COLUMNS:
        return "high_cardinality"
    if name in LOW_CARDINALITY_COLUMNS:
        return "categorical"
    if name == "is_enterprise":
        return "boolean"
    if name in {"signup_date", "event_date"}:
        return "datetime"
    if name == "post_event_date":
        return "temporal_leaky"
    if name == "refund_status":
        return "leaky"
    if name in {"churn", "price"}:
        return "target"
    return "numerical"


def _layout(cols: int, task: Task) -> tuple[list[str], dict[str, ColumnInfo]]:
    if cols < 1:
        raise ValueError("cols must be at least 1")
    target_name = "churn" if task == "binary" else "price"
    names = [target_name if name == "target" else name for name in BASE_COLUMNS]
    requested_fillers = max(0, cols - len(names))
    for index in range(requested_fillers):
        names.append(f"filler_numeric_{index + 1:02d}")

    filler_rates = NULL_RATE_CONFIG["__filler_numeric__"]
    assert isinstance(filler_rates, tuple)
    metadata: dict[str, ColumnInfo] = {}
    for index, name in enumerate(names):
        configured_rate = NULL_RATE_CONFIG.get(name)
        if configured_rate is None:
            null_rate = filler_rates[index % len(filler_rates)]
        else:
            assert isinstance(configured_rate, float)
            null_rate = configured_rate
        metadata[name] = ColumnInfo(_role_for(name), null_rate)
    return names, metadata


def _logistic(values: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(values, -30, 30)))


def _target_probabilities(score: np.ndarray, rate: float = 0.15) -> np.ndarray:
    """Shift a logistic curve so its mean is close to the requested rate."""
    lower, upper = -20.0, 20.0
    for _ in range(48):
        midpoint = (lower + upper) / 2
        if float(_logistic(score + midpoint).mean()) < rate:
            lower = midpoint
        else:
            upper = midpoint
    return _logistic(score + (lower + upper) / 2)


def _generate_raw_chunk(
    start: int,
    size: int,
    chunk_index: int,
    seed: int,
    task: Task,
    columns: list[str],
) -> tuple[dict[str, np.ndarray], np.random.Generator]:
    rng = np.random.default_rng(np.random.SeedSequence([seed, chunk_index]))
    data: dict[str, np.ndarray] = {
        "customer_id": np.arange(start, start + size, dtype=np.int64)
    }
    for name in FLOAT_COLUMNS:
        data[name] = rng.normal(0.0, 1.0, size).astype(np.float32)

    data["lognormal_value"] = rng.lognormal(0.0, 1.0, size).astype(np.float32)
    outliers = rng.normal(0.0, 1.0, size).astype(np.float32)
    outlier_mask = rng.random(size) < 0.01
    outliers[outlier_mask] = rng.normal(0.0, 25.0, int(outlier_mask.sum()))
    data["heavy_outlier_value"] = outliers
    data["constant_value"] = np.ones(size, dtype=np.float32)
    near_constant = np.ones(size, dtype=np.float32)
    rare_mask = rng.random(size) < 0.001
    near_constant[rare_mask] = 2.0
    data["near_constant_value"] = near_constant

    data["visit_count"] = rng.poisson(3.0, size).astype(np.int32)
    data["purchase_count"] = rng.poisson(1.4, size).astype(np.int32)
    data["support_tickets"] = rng.poisson(0.7, size).astype(np.int32)
    zero_inflated = rng.poisson(2.0, size).astype(np.int32)
    zero_inflated[rng.random(size) < 0.7] = 0
    data["zero_inflated_count"] = zero_inflated
    signup_days = rng.integers(0, 3650, size, dtype=np.int32)
    data["days_since_signup"] = signup_days

    for name, levels in LOW_CARDINALITY_LEVELS.items():
        data[name] = rng.integers(0, len(levels), size, dtype=np.int8)
    for name in HIGH_CARDINALITY_COLUMNS:
        data[name] = rng.integers(0, 50_000, size, dtype=np.int32)

    data["is_enterprise"] = rng.random(size) < 0.12
    signup_date = np.datetime64("2015-01-01", "D") + signup_days.astype(
        "timedelta64[D]"
    )
    event_days = rng.integers(1, 730, size, dtype=np.int32)
    event_date = signup_date + event_days.astype("timedelta64[D]")
    post_event_days = rng.integers(30, 121, size, dtype=np.int32)
    data["signup_date"] = signup_date.astype("datetime64[us]")
    data["event_date"] = event_date.astype("datetime64[us]")
    data["post_event_date"] = (
        event_date + post_event_days.astype("timedelta64[D]")
    ).astype("datetime64[us]")

    churn_score = (
        0.75 * data["normal_01"]
        + 0.45 * data["normal_02"]
        + 0.25 * data["normal_03"]
        + 0.12 * np.log1p(data["purchase_count"])
    )
    if task == "binary":
        probabilities = _target_probabilities(churn_score)
        target = (rng.random(size) < probabilities).astype(np.int8)
        data["churn"] = target
        refund = target.copy()
        flip = rng.random(size) < 0.02
        refund[flip] = 1 - refund[flip]
        data["refund_status"] = refund
    else:
        price_log = (
            5.0
            + 0.25 * data["normal_01"]
            + 0.12 * np.log1p(data["lognormal_value"])
            + rng.normal(0.0, 0.35, size)
        )
        price = np.exp(price_log).astype(np.float32)
        data["price"] = price
        refund = (price >= np.quantile(price, 0.85)).astype(np.int8)
        flip = rng.random(size) < 0.02
        refund[flip] = 1 - refund[flip]
        data["refund_status"] = refund

    for name in columns:
        if name.startswith("filler_numeric_"):
            data[name] = rng.normal(0.0, 1.0, size).astype(np.float32)
    return data, rng


def _make_arrow_table(
    data: dict[str, np.ndarray],
    columns: list[str],
    masks: dict[str, np.ndarray],
    categories: dict[str, pa.Array],
) -> pa.Table:
    arrays: list[pa.Array] = []
    for name in columns:
        values = data[name]
        null_mask = masks.get(name)
        if name in categories:
            arrow_array = pa.DictionaryArray.from_arrays(
                pa.array(values, mask=null_mask), categories[name]
            )
        else:
            arrow_array = pa.array(values, mask=null_mask)
        arrays.append(arrow_array)
    return pa.Table.from_arrays(arrays, names=columns)


def generate(
    rows: int,
    out: str | Path,
    cols: int = 50,
    seed: int = 42,
    task: Task = "binary",
    chunk_rows: int = 100_000,
) -> Path:
    """Generate a chunked Parquet dataset and a ground-truth metadata sidecar."""
    if rows < 1:
        raise ValueError("rows must be at least 1")
    if seed < 0:
        raise ValueError("seed must be non-negative")
    if chunk_rows < 1:
        raise ValueError("chunk_rows must be at least 1")
    if task not in {"binary", "regression"}:
        raise ValueError("task must be 'binary' or 'regression'")

    columns, column_metadata = _layout(cols, task)
    output_path = Path(out)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    row_count = 0
    target_name = "churn" if task == "binary" else "price"
    category_dictionaries = {
        name: pa.array(levels) for name, levels in LOW_CARDINALITY_LEVELS.items()
    }
    high_cardinality_levels = tuple(f"level_{index:05d}" for index in range(50_000))
    high_cardinality_dictionary = pa.array(high_cardinality_levels)
    category_dictionaries.update(
        {name: high_cardinality_dictionary for name in HIGH_CARDINALITY_COLUMNS}
    )
    writer: pq.ParquetWriter | None = None
    try:
        for chunk_index, start in enumerate(range(0, rows, chunk_rows)):
            size = min(chunk_rows, rows - start)
            data, rng = _generate_raw_chunk(
                start, size, chunk_index, seed, task, columns
            )
            masks = {
                name: rng.random(size) < info.null_rate
                for name, info in column_metadata.items()
                if info.null_rate > 0
            }
            # Preserve the unique ID while making each selected feature row an
            # exact duplicate of a different row within the same chunk.
            duplicate_count = int(round(size * 0.005))
            if duplicate_count and size > 1:
                destinations = rng.choice(size, duplicate_count, replace=False)
                offsets = rng.integers(1, size, duplicate_count)
                sources = (destinations + offsets) % size
                for name in columns:
                    if name != "customer_id":
                        data[name][destinations] = data[name][sources]
                for mask in masks.values():
                    mask[destinations] = mask[sources]

            table = _make_arrow_table(data, columns, masks, category_dictionaries)
            if writer is None:
                writer = pq.ParquetWriter(output_path, table.schema, compression="zstd")
            writer.write_table(table, row_group_size=max(table.num_rows, 1))
            row_count += table.num_rows
    finally:
        if writer is not None:
            writer.close()

    sidecar_path = Path(f"{output_path}.meta.json")
    payload = {
        "seed": seed,
        "rows": row_count,
        "chunk_rows": chunk_rows,
        "task": task,
        "target": target_name,
        "requested_cols": cols,
        "cols": len(columns),
        "columns": {
            name: {"role": info.role, "null_rate": info.null_rate}
            for name, info in column_metadata.items()
        },
    }
    sidecar_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return output_path


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, required=True)
    parser.add_argument("--cols", type=int, default=50, help="total column count")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--task", choices=("binary", "regression"), default="binary")
    parser.add_argument("--chunk-rows", type=int, default=100_000)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    path = generate(
        rows=args.rows,
        cols=args.cols,
        out=args.out,
        seed=args.seed,
        task=args.task,
        chunk_rows=args.chunk_rows,
    )
    print(f"Wrote {args.rows} rows to {path}")


if __name__ == "__main__":
    main()

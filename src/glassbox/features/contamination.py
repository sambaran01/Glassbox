"""Bounded, non-mutating duplicate-feature overlap audits for fixed partitions.

This audit compares predictor values only. A matching predictor fingerprint is
evidence of repeated feature rows, not proof that the underlying records are
the same or that a leakage mechanism exists. Test labels are never accepted.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
from collections import defaultdict
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import psutil
from pydantic import BaseModel, ConfigDict, Field, model_validator

_HASH_ALGORITHM = "sha256"
_MAX_PARTITIONS = 3
_MAX_COLUMNS = 500
_MAX_ROWS = 2_000_000


class ContaminationAuditConfig(BaseModel):
    """Strict caps for a predictor-only exact-value fingerprint audit."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    max_rows: int = Field(default=100_000, ge=1, le=_MAX_ROWS)
    max_columns: int = Field(default=200, ge=1, le=_MAX_COLUMNS)
    max_fingerprint_bytes: int = Field(default=256 * 1024**2, ge=1024, le=2 * 1024**3)
    example_groups: int = Field(default=10, ge=0, le=50)

    @model_validator(mode="after")
    def supported_version(self) -> ContaminationAuditConfig:
        if self.schema_version != 1:
            raise ValueError("unsupported contamination audit schema version")
        return self


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _cell(value: Any) -> list[str]:
    """Serialize common Arrow/pandas scalar types without locale/timezone guesses."""
    if value is None or value is pd.NA or value is pd.NaT:
        return ["null", ""]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return ["datetime", value.isoformat()]
    if isinstance(value, (bool, np.bool_)):
        return ["bool", "true" if value else "false"]
    if isinstance(value, int):
        return ["int", str(value)]
    if isinstance(value, float):
        if math.isnan(value):
            return ["null", ""]
        if math.isinf(value):
            return ["float", "+inf" if value > 0 else "-inf"]
        return ["float", (0.0 if value == 0 else value).hex()]
    if isinstance(value, str):
        return ["str", value]
    if isinstance(value, bytes):
        return ["bytes", value.hex()]
    raise TypeError(f"unsupported predictor scalar type: {type(value).__name__}")


def _row_bytes(row: tuple[Any, ...]) -> bytes:
    return _canonical([_cell(value) for value in row])


def _schema_identity(frame: pd.DataFrame, columns: list[str]) -> str:
    schema = [[column, str(frame[column].dtype)] for column in columns]
    return hashlib.sha256(_canonical(schema)).hexdigest()


def audit_partition_contamination(
    partitions: Mapping[str, pd.DataFrame],
    *,
    feature_columns: list[str],
    dataset_fingerprint: str,
    split_identity: str,
    partition_identities: Mapping[str, str],
    config: ContaminationAuditConfig | None = None,
) -> dict[str, Any]:
    """Find exact duplicate predictor rows without changing partition membership.

    The method rejects over-cap inputs before retaining fingerprints. Callers
    provide already-materialized frames, so this function cannot bound memory
    used before invocation; `max_fingerprint_bytes` bounds its own retained
    exact-row representatives.
    """
    chosen = config or ContaminationAuditConfig()
    started = time.perf_counter()
    required_partitions = {"train", "validation", "test"}
    if set(partitions) != required_partitions:
        raise ValueError("partitions must contain train, validation, and test")
    if set(partition_identities) != required_partitions or any(
        not isinstance(value, str) or not value
        for value in partition_identities.values()
    ):
        raise ValueError("all fixed partition identities are required")
    if not feature_columns or len(feature_columns) > chosen.max_columns:
        raise ValueError("predictor columns are empty or exceed the configured cap")
    if len(feature_columns) != len(set(feature_columns)):
        raise ValueError("predictor columns must be unique")
    if not dataset_fingerprint or not split_identity:
        raise ValueError("dataset fingerprint and split identity are required")

    frames = dict(partitions)
    row_counts = {name: len(frame) for name, frame in frames.items()}
    total_rows = sum(row_counts.values())
    missing = {
        name: sorted(set(feature_columns) - set(frame.columns))
        for name, frame in frames.items()
    }
    if any(missing.values()):
        raise ValueError(f"predictor columns missing from partitions: {missing}")
    schemas = {_schema_identity(frame, feature_columns) for frame in frames.values()}
    if len(schemas) != 1:
        raise ValueError("predictor schema differs across fixed partitions")

    estimated_input_bytes = sum(
        int(frame[feature_columns].memory_usage(index=False, deep=True).sum())
        for frame in frames.values()
    )
    skipped: list[dict[str, str]] = []
    if total_rows > chosen.max_rows:
        skipped.append(
            {
                "check": "predictor_exact_duplicate_fingerprints",
                "reason": f"{total_rows} rows exceed max_rows={chosen.max_rows}",
            }
        )
    # Retained canonical values can be several times larger than Arrow/pandas
    # storage. A 4x preflight is conservative and makes the in-memory cap clear.
    estimated_fingerprint_bytes = estimated_input_bytes * 4
    if estimated_fingerprint_bytes > chosen.max_fingerprint_bytes:
        skipped.append(
            {
                "check": "predictor_exact_duplicate_fingerprints",
                "reason": (
                    f"estimated fingerprint bytes {estimated_fingerprint_bytes} "
                    f"exceed max_fingerprint_bytes={chosen.max_fingerprint_bytes}"
                ),
            }
        )

    payload: dict[str, Any] = {
        "schema_version": 1,
        "dataset_fingerprint": dataset_fingerprint,
        "split_identity": split_identity,
        "partition_identities": dict(sorted(partition_identities.items())),
        "audit_config": chosen.model_dump(mode="json"),
        "comparison": "predictor_only_exact_values",
        "feature_columns": list(feature_columns),
        "feature_schema_identity": next(iter(schemas)),
        "hash_algorithm": _HASH_ALGORITHM,
        "collision_policy": (
            "digest buckets are verified by canonical row-byte equality"
        ),
        "rows_per_partition": dict(sorted(row_counts.items())),
        "total_rows": total_rows,
        "resource": {
            "estimated_input_bytes": estimated_input_bytes,
            "estimated_fingerprint_bytes": estimated_fingerprint_bytes,
            "max_fingerprint_bytes": chosen.max_fingerprint_bytes,
            "sampled_peak_rss_bytes": 0,
        },
        "within_partition": {},
        "cross_partition": {
            "duplicate_groups": 0,
            "affected_rows": {name: 0 for name in sorted(frames)},
            "example_group_ids": [],
        },
        "skipped_checks": skipped
        + [
            {
                "check": "full_record_overlap",
                "reason": (
                    "not evaluated: the audit excludes targets and does not use "
                    "test labels; predictor equality alone cannot confirm "
                    "record overlap"
                ),
            }
        ],
        "interpretation": (
            "Exact predictor-value repetition is not proof of record identity, "
            "leakage mechanism, or evaluation contamination. No rows were changed."
        ),
    }
    if skipped:
        for name in sorted(frames):
            payload["within_partition"][name] = {
                "duplicate_groups": None,
                "duplicate_rows": None,
                "affected_rows": None,
            }
    else:
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        total_canonical_bytes = 0
        peak_rss = 0
        for name in sorted(frames):
            subset = frames[name][feature_columns]
            for row in subset.itertuples(index=False, name=None):
                encoded = _row_bytes(row)
                total_canonical_bytes += len(encoded)
                if total_canonical_bytes > chosen.max_fingerprint_bytes:
                    raise MemoryError(
                        "canonical row fingerprints exceeded max_fingerprint_bytes"
                    )
                digest = hashlib.sha256(encoded).hexdigest()
                matching = next(
                    (group for group in buckets[digest] if group["row"] == encoded),
                    None,
                )
                if matching is None:
                    matching = {"row": encoded, "counts": defaultdict(int)}
                    buckets[digest].append(matching)
                matching["counts"][name] += 1
            peak_rss = max(peak_rss, int(psutil.Process().memory_info().rss))

        within: dict[str, dict[str, int]] = {
            name: {"duplicate_groups": 0, "duplicate_rows": 0, "affected_rows": 0}
            for name in sorted(frames)
        }
        cross_groups: list[str] = []
        cross_affected = {name: 0 for name in sorted(frames)}
        for digest in sorted(buckets):
            for group in buckets[digest]:
                counts = group["counts"]
                short_id = digest[:16]
                for name, count in counts.items():
                    if count > 1:
                        within[name]["duplicate_groups"] += 1
                        within[name]["duplicate_rows"] += count - 1
                        within[name]["affected_rows"] += count
                if sum(count > 0 for count in counts.values()) > 1:
                    cross_groups.append(short_id)
                    for name, count in counts.items():
                        cross_affected[name] += count
        payload["within_partition"] = within
        payload["cross_partition"] = {
            "duplicate_groups": len(cross_groups),
            "affected_rows": cross_affected,
            "example_group_ids": cross_groups[: chosen.example_groups],
        }
        payload["resource"]["sampled_peak_rss_bytes"] = peak_rss
        payload["resource"]["actual_canonical_bytes"] = total_canonical_bytes
    payload["resource"]["wall_seconds"] = time.perf_counter() - started
    payload["integrity_sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
    return payload


def write_contamination_audit(
    payload: Mapping[str, Any], output_path: str | Path
) -> str:
    """Publish a complete integrity-checked JSON artifact without overwrite."""
    document = dict(payload)
    integrity = document.pop("integrity_sha256", None)
    if (
        not isinstance(integrity, str)
        or hashlib.sha256(_canonical(document)).hexdigest() != integrity
    ):
        raise ValueError("contamination audit integrity check failed")
    destination = Path(output_path).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    content = (
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        ).encode("utf-8")
        + b"\n"
    )
    fd, temporary_name = tempfile.mkstemp(
        prefix=".glassbox-contamination-", suffix=".tmp", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        # Hard-link publication is atomic and refuses to replace an existing
        # destination on supported local filesystems.
        os.link(temporary, destination)
    except FileExistsError as exc:
        raise FileExistsError(
            f"contamination audit already exists: {destination}"
        ) from exc
    finally:
        temporary.unlink(missing_ok=True)
    return hashlib.sha256(content).hexdigest()


def verify_contamination_audit(path: str | Path) -> list[str]:
    """Validate schema envelope and content identity for an audit artifact."""
    source = Path(path).expanduser().resolve()
    try:
        if source.stat().st_size > 16 * 1024**2:
            return ["contamination audit exceeds 16 MiB"]
        payload = json.loads(source.read_text(encoding="utf-8"))
        identity = payload.pop("integrity_sha256", None)
        if (
            payload.get("schema_version") != 1
            or not isinstance(identity, str)
            or hashlib.sha256(_canonical(payload)).hexdigest() != identity
        ):
            return ["contamination audit integrity or schema check failed"]
        return []
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return ["contamination audit is missing or invalid"]

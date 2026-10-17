"""Disk-backed exact cross-partition evidence for an existing split."""

from __future__ import annotations

import hashlib
import sqlite3
import tempfile
import time
from pathlib import Path

import pyarrow.parquet as pq

from glassbox.features.contamination import _row_bytes
from glassbox.leakage.models import LeakageFinding, ScanLimits
from glassbox.leakage.scan_models import (
    CheckStatus,
    DetectorCoverage,
    PartitionAssignment,
)


def audit_cross_partition(
    path: Path,
    *,
    target: str,
    task: str,
    columns: list[str],
    full_row_complete: bool,
    dataset_fingerprint: str,
    schema_fingerprint: str,
    split: PartitionAssignment,
    limits: ScanLimits,
    deadline: float,
) -> tuple[list[LeakageFinding], DetectorCoverage]:
    """Compare canonical bytes after digest grouping; never infer a new split."""
    row_count = pq.ParquetFile(path, pre_buffer=False).metadata.num_rows
    if row_count > limits.max_duplicate_rows or limits.temporary_disk_bytes == 0:
        return [], DetectorCoverage(
            detector="cross_partition_contamination",
            detector_version="1",
            status=CheckStatus.INCOMPLETE,
            rows_examined=0,
            columns_examined=0,
            reason="row or temporary disk cap prevents complete audit",
        )
    if not columns:
        return [], DetectorCoverage(
            detector="cross_partition_contamination",
            detector_version="1",
            status=CheckStatus.UNSUPPORTED,
            rows_examined=0,
            columns_examined=0,
            reason="no active predictors to compare",
        )
    scanned = 0
    with tempfile.TemporaryDirectory(prefix="glassbox-leakage-") as directory:
        db_path = Path(directory) / "fingerprints.sqlite"
        connection = sqlite3.connect(db_path)
        try:
            connection.execute("PRAGMA journal_mode=OFF")
            connection.execute("PRAGMA synchronous=OFF")
            connection.execute(
                "CREATE TABLE rows (kind TEXT, digest BLOB, payload BLOB, "
                "partition TEXT, label BLOB)"
            )
            projection = [*columns, target]
            entity_index = None
            if split.entity_column is not None:
                if split.entity_column not in pq.read_schema(path).names:
                    raise ValueError("designated entity column is missing")
                if split.entity_column == target:
                    raise ValueError("target cannot be the entity identifier")
                if split.entity_column in projection:
                    entity_index = projection.index(split.entity_column)
                else:
                    entity_index = len(projection)
                    projection.append(split.entity_column)
            for batch in pq.ParquetFile(path, pre_buffer=False).iter_batches(
                batch_size=1024, columns=projection, use_threads=False
            ):
                if time.monotonic() >= deadline:
                    return [], DetectorCoverage(
                        detector="cross_partition_contamination",
                        detector_version="1",
                        status=CheckStatus.INCOMPLETE,
                        rows_examined=scanned,
                        columns_examined=len(columns),
                        reason="time limit interrupted audit",
                    )
                arrays = [
                    batch.column(index).to_pylist() for index in range(len(projection))
                ]
                staged: list[tuple[str, bytes, bytes, str, bytes]] = []
                for index in range(batch.num_rows):
                    partition = split.labels[scanned + index]
                    if partition == "omitted":
                        continue
                    features = _row_bytes(
                        tuple(array[index] for array in arrays[: len(columns)])
                    )
                    label = _row_bytes((arrays[len(columns)][index],))
                    full = _row_bytes(
                        tuple(array[index] for array in arrays[: len(columns) + 1])
                    )
                    staged.append(
                        (
                            "feature",
                            hashlib.sha256(features).digest(),
                            features,
                            partition,
                            label,
                        )
                    )
                    staged.append(
                        ("full", hashlib.sha256(full).digest(), full, partition, label)
                    )
                    if (
                        entity_index is not None
                        and arrays[entity_index][index] is not None
                    ):
                        entity = _row_bytes((arrays[entity_index][index],))
                        staged.append(
                            (
                                "entity",
                                hashlib.sha256(entity).digest(),
                                entity,
                                partition,
                                label,
                            )
                        )
                connection.executemany(
                    "INSERT INTO rows VALUES (?, ?, ?, ?, ?)", staged
                )
                scanned += batch.num_rows
                if db_path.stat().st_size > limits.temporary_disk_bytes:
                    return [], DetectorCoverage(
                        detector="cross_partition_contamination",
                        detector_version="1",
                        status=CheckStatus.INCOMPLETE,
                        rows_examined=scanned,
                        columns_examined=len(columns),
                        reason="temporary disk cap reached",
                    )
            connection.execute("CREATE INDEX rows_digest ON rows(kind, digest)")
            if db_path.stat().st_size > limits.temporary_disk_bytes:
                return [], DetectorCoverage(
                    detector="cross_partition_contamination",
                    detector_version="1",
                    status=CheckStatus.INCOMPLETE,
                    rows_examined=scanned,
                    columns_examined=len(columns),
                    reason="temporary disk cap reached during indexing",
                )
            results: dict[str, dict[str, int]] = {}
            for kind in ("feature", "full", "entity"):
                rows = connection.execute(
                    "SELECT digest, payload, COUNT(DISTINCT partition), "
                    "COUNT(DISTINCT label), COUNT(*) FROM rows WHERE kind=? "
                    "GROUP BY digest, payload HAVING COUNT(DISTINCT partition)>1",
                    (kind,),
                )
                groups = 0
                affected = 0
                conflicts = 0
                for _, _, _, distinct_labels, count in rows:
                    groups += 1
                    affected += int(count)
                    conflicts += int(distinct_labels > 1)
                results[kind] = {
                    "groups": groups,
                    "affected_rows": affected,
                    "conflicting_label_groups": conflicts,
                }
        finally:
            connection.close()
    findings: list[LeakageFinding] = []
    for kind in ("feature", "full", "entity"):
        result = results[kind]
        if result["groups"] == 0:
            continue
        findings.append(
            LeakageFinding.create(
                dataset_fingerprint=dataset_fingerprint,
                schema_fingerprint=schema_fingerprint,
                target=target,
                task=task,
                detector="cross_partition_contamination",
                detector_version="1",
                status="confirmed",
                severity="high" if kind == "full" and full_row_complete else "medium",
                columns=(split.entity_column,)
                if kind == "entity" and split.entity_column
                else tuple(columns),
                evidence={
                    "comparison": (
                        "full_row"
                        if kind == "full" and full_row_complete
                        else "selected_row_with_target"
                        if kind == "full"
                        else "entity_identifier"
                        if kind == "entity"
                        else "feature_vector"
                    ),
                    "split_identity": split.split_identity,
                    "groups": result["groups"],
                    "affected_rows": result["affected_rows"],
                    "conflicting_label_groups": result["conflicting_label_groups"],
                    "hash_collision_policy": (
                        "SHA-256 buckets grouped by canonical row bytes"
                    ),
                    "interpretation": (
                        "Exact repeated values across partitions; record identity "
                        "and leakage mechanism require review."
                    ),
                },
                sampling_strategy="none_full_partition_scan",
                sample_size=0,
                verification_scope="full_dataset",
                rows_checked=scanned,
                resource_usage={"rows_scanned": scanned},
                limitations=(
                    "Repeated values do not by themselves prove the same "
                    "real-world record.",
                ),
                explanation=(
                    "Exact values recur across the supplied fixed partitions; "
                    "review the split and source records."
                ),
                suggested_actions=("review_partition_contamination",),
            )
        )
    return findings, DetectorCoverage(
        detector="cross_partition_contamination",
        detector_version="1",
        status=CheckStatus.FINDINGS if findings else CheckStatus.PASSED,
        rows_examined=scanned,
        columns_examined=len(columns),
        measurements={
            "feature_groups": results["feature"]["groups"],
            "full_row_groups": results["full"]["groups"],
        },
    )

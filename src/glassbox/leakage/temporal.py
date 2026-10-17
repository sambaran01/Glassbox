"""Verify chronology of caller-supplied temporal partitions."""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

import pyarrow.parquet as pq

from glassbox.leakage.models import LeakageFinding, ScanLimits
from glassbox.leakage.scan_models import (
    CheckStatus,
    DetectorCoverage,
    PartitionAssignment,
)


def audit_temporal_split(
    path: Path,
    *,
    split: PartitionAssignment,
    target: str,
    task: str,
    dataset_fingerprint: str,
    schema_fingerprint: str,
    limits: ScanLimits,
    deadline: float,
) -> tuple[list[LeakageFinding], DetectorCoverage]:
    if split.strategy != "temporal":
        return [], DetectorCoverage(
            detector="temporal_split",
            detector_version="1",
            status=CheckStatus.UNSUPPORTED,
            rows_examined=0,
            columns_examined=0,
            reason="supplied split is not temporal",
        )
    column = split.timestamp_column
    assert column is not None
    parquet = pq.ParquetFile(path, pre_buffer=False)
    if column not in parquet.schema_arrow.names:
        return [], DetectorCoverage(
            detector="temporal_split",
            detector_version="1",
            status=CheckStatus.FAILED,
            rows_examined=0,
            columns_examined=0,
            reason="timestamp column missing from dataset",
        )
    ranges: dict[str, list[dt.datetime | None]] = {
        role: [None, None] for role in ("train", "validation", "test")
    }
    scanned = 0
    for batch in parquet.iter_batches(
        batch_size=4096, columns=[column], use_threads=False
    ):
        if time.monotonic() >= deadline:
            return [], DetectorCoverage(
                detector="temporal_split",
                detector_version="1",
                status=CheckStatus.INCOMPLETE,
                rows_examined=scanned,
                columns_examined=1,
                reason="time limit interrupted chronology scan",
            )
        for index, value in enumerate(batch.column(0).to_pylist()):
            role = split.labels[scanned + index]
            if role == "omitted":
                continue
            if not isinstance(value, (dt.datetime, dt.date)):
                return [], DetectorCoverage(
                    detector="temporal_split",
                    detector_version="1",
                    status=CheckStatus.UNSUPPORTED,
                    rows_examined=scanned + index,
                    columns_examined=1,
                    reason="timestamp values are not parsed dates or datetimes",
                )
            moment = (
                value
                if isinstance(value, dt.datetime)
                else dt.datetime.combine(value, dt.time())
            )
            if moment.tzinfo is not None:
                moment = moment.astimezone(dt.UTC).replace(tzinfo=None)
            current = ranges[role]
            current[0] = moment if current[0] is None else min(current[0], moment)
            current[1] = moment if current[1] is None else max(current[1], moment)
        scanned += batch.num_rows
    issues = []
    for earlier, later in (("train", "validation"), ("validation", "test")):
        left = ranges[earlier][1]
        right = ranges[later][0]
        if left is not None and right is not None and left >= right:
            issues.append(
                {
                    "earlier": earlier,
                    "later": later,
                    "earlier_max": left.isoformat(),
                    "later_min": right.isoformat(),
                }
            )
    findings = [
        LeakageFinding.create(
            dataset_fingerprint=dataset_fingerprint,
            schema_fingerprint=schema_fingerprint,
            target=target,
            task=task,
            detector="temporal_split",
            detector_version="1",
            status="confirmed",
            severity="high",
            columns=(column,),
            evidence={"split_identity": split.split_identity, "overlap": issue},
            sampling_strategy="none_full_partition_scan",
            sample_size=0,
            verification_scope="full_dataset",
            rows_checked=scanned,
            resource_usage={
                "rows_scanned": scanned,
                "max_verification_passes": limits.max_verification_passes,
            },
            limitations=(
                "Chronology overlap does not alone establish prediction-time leakage.",
            ),
            explanation=(
                "The supplied temporal split contains equal or later "
                "timestamps in an earlier partition."
            ),
            suggested_actions=("review_temporal_split",),
        )
        for issue in issues
    ]
    return findings, DetectorCoverage(
        detector="temporal_split",
        detector_version="1",
        status=CheckStatus.FINDINGS if findings else CheckStatus.PASSED,
        rows_examined=scanned,
        columns_examined=1,
    )

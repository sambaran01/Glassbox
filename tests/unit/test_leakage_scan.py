"""Real Parquet leakage scans and false-positive boundaries."""

from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.leakage.models import ScanLimits
from glassbox.leakage.scan import scan_leakage
from glassbox.leakage.scan_models import (
    CheckStatus,
    PartitionAssignment,
    PipelineEvidence,
)


def _run(path: Path, target: str = "y", **kwargs: object):
    return scan_leakage(
        path,
        target=target,
        task="regression",
        dataset_fingerprint=dataset_hash(path),
        schema_fingerprint=schema_hash(parquet_schema(path)),
        **kwargs,
    )


def test_arithmetic_discovery_and_exclusion(tmp_path: Path) -> None:
    x = np.arange(100, dtype=np.int64)
    path = tmp_path / "arithmetic.parquet"
    pq.write_table(pa.table({"α": x, "β": x * 3 + 7, "y": x * 4 + 7}), path)
    report = _run(path)
    matches = [
        item
        for item in report.findings
        if item.detector == "target_arithmetic_identity"
        and item.evidence["operation"] == "add"
        and set(item.columns) == {"α", "β"}
    ]
    assert len(matches) == 1
    assert matches[0].status == "confirmed"
    assert matches[0].evidence["rows_matching"] == 100
    assert matches[0].evidence["rows_eligible"] == 100
    assert not [
        item
        for item in _run(path, excluded_predictors=("α", "β")).findings
        if item.detector == "target_arithmetic_identity"
    ]
    assert (
        next(
            item
            for item in _run(path, excluded_predictors=("α", "β")).coverage
            if item.detector == "target_arithmetic_identity"
        ).status
        == CheckStatus.PASSED
    )


def test_split_overlap_and_conflicting_labels(tmp_path: Path) -> None:
    path = tmp_path / "duplicates.parquet"
    pq.write_table(
        pa.table(
            {"x": [1, 1, 2, 2, *range(100, 130)], "y": [0, 0, 0, 1, *range(100, 130)]}
        ),
        path,
    )
    labels = (
        "train",
        "validation",
        "train",
        "validation",
        *("train" for _ in range(30)),
    )
    report = _run(
        path, split=PartitionAssignment(split_identity="fixed-1", labels=labels)
    )
    overlap = [
        item
        for item in report.findings
        if item.detector == "cross_partition_contamination"
    ]
    assert len(overlap) == 2
    feature = next(
        item for item in overlap if item.evidence["comparison"] == "feature_vector"
    )
    assert feature.evidence["groups"] == 2
    assert feature.evidence["conflicting_label_groups"] == 1
    full = next(item for item in overlap if item.evidence["comparison"] == "full_row")
    assert full.evidence["groups"] == 1


def test_no_split_is_not_clean(tmp_path: Path) -> None:
    path = tmp_path / "legit.parquet"
    pq.write_table(
        pa.table(
            {"x": list(range(40)), "y": [int(i * 0.8 + (i % 3)) for i in range(40)]}
        ),
        path,
    )
    report = _run(path)
    assert not report.clean
    assert (
        next(
            item
            for item in report.coverage
            if item.detector == "cross_partition_contamination"
        ).status
        == CheckStatus.UNSUPPORTED
    )


def test_verification_budget_never_confirms_sample(tmp_path: Path) -> None:
    path = tmp_path / "copy.parquet"
    pq.write_table(pa.table({"x": list(range(40)), "y": list(range(40))}), path)
    report = _run(path, limits=ScanLimits(max_verification_passes=0))
    assert not [item for item in report.findings if item.status == "confirmed"]
    assert (
        next(
            item
            for item in report.coverage
            if item.detector == "target_arithmetic_identity"
        ).status
        == CheckStatus.INCOMPLETE
    )


def test_subtraction_multiplication_division_and_missing(tmp_path: Path) -> None:
    path = tmp_path / "operations.parquet"
    a = [float(i + 2) for i in range(50)]
    b = [float(i % 9 + 1) for i in range(50)]
    for operation, actual in (
        ("subtract", [x - y for x, y in zip(a, b, strict=True)]),
        ("multiply", [x * y for x, y in zip(a, b, strict=True)]),
        ("divide", [x / y for x, y in zip(a, b, strict=True)]),
    ):
        pq.write_table(pa.table({"a": a, "b": b, "y": actual}), path)
        report = _run(path)
        assert any(
            item.evidence["operation"] == operation and item.status == "confirmed"
            for item in report.findings
            if item.detector == "target_arithmetic_identity"
        )
    pq.write_table(
        pa.table({"a": a, "b": [None, *b[1:]], "y": [None, *actual[1:]]}), path
    )
    report = _run(path)
    assert any(
        item.evidence["rows_eligible"] == 49
        for item in report.findings
        if item.detector == "target_arithmetic_identity"
    )


def test_temporal_overlap_and_pipeline_record(tmp_path: Path) -> None:
    import datetime as dt

    path = tmp_path / "temporal.parquet"
    pq.write_table(
        pa.table(
            {
                "when": [dt.datetime(2026, 1, day) for day in (1, 3, 2, 4)],
                "x": [1, 2, 3, 4],
                "y": [2, 4, 5, 7],
            }
        ),
        path,
    )
    split = PartitionAssignment(
        split_identity="fixed-time",
        labels=("train", "train", "validation", "test"),
        strategy="temporal",
        timestamp_column="when",
    )
    pipeline = PipelineEvidence(
        backend="legacy-v1",
        execution_identity="record-1",
        predictor_columns=("x", "y"),
        fitted_partition="validation",
    )
    report = _run(path, split=split, pipeline_evidence=pipeline)
    assert any(
        item.detector == "temporal_split" and item.status == "confirmed"
        for item in report.findings
    )
    assert any(
        item.detector == "pipeline_audit" and item.status == "strongly_suspected"
        for item in report.findings
    )


def test_wide_dataset_reports_incomplete_budget(tmp_path: Path) -> None:
    path = tmp_path / "wide.parquet"
    pq.write_table(
        pa.table({**{f"c{i}": [i, i + 1] for i in range(80)}, "y": [1, 2]}),
        path,
    )
    report = _run(path)
    assert not report.clean
    assert report.measurements["fingerprint_verified"] is False
    assert all(item.status == CheckStatus.INCOMPLETE for item in report.coverage)


def test_strong_predictor_is_not_confirmed_leakage(tmp_path: Path) -> None:
    path = tmp_path / "strong.parquet"
    x = np.arange(100, dtype=float)
    y = x * 5 + np.sin(x)
    pq.write_table(pa.table({"x": x, "y": y}), path)
    report = _run(path)
    assert not [item for item in report.findings if item.status == "confirmed"]


def test_unverified_pipeline_record_cannot_report_passed_coverage(
    tmp_path: Path,
) -> None:
    path = tmp_path / "pipeline-record.parquet"
    values = np.arange(40, dtype=np.int64)
    pq.write_table(pa.table({"x": values, "y": values * 2}), path)
    report = _run(
        path,
        pipeline_evidence=PipelineEvidence(
            backend="plan-aware-v2",
            execution_identity="caller-asserted-run",
            predictor_columns=("x",),
            fitted_partition="train",
            feature_selection_partition="train",
        ),
    )
    coverage = next(
        item for item in report.coverage if item.detector == "pipeline_audit"
    )
    assert coverage.status == CheckStatus.INCOMPLETE
    assert coverage.measurements["authenticated"] == 0
    assert not report.clean


def test_large_integers_do_not_create_false_identity(tmp_path: Path) -> None:
    path = tmp_path / "large.parquet"
    base = 2**53 + 100
    pq.write_table(
        pa.table(
            {"x": [base + i for i in range(30)], "y": [base + i + 1 for i in range(30)]}
        ),
        path,
    )
    report = _run(path)
    assert not [item for item in report.findings if item.status == "confirmed"]
    assert (
        next(
            item
            for item in report.coverage
            if item.detector == "target_arithmetic_identity"
        ).status
        == CheckStatus.INCOMPLETE
    )


def test_designated_entity_overlap(tmp_path: Path) -> None:
    path = tmp_path / "entity.parquet"
    pq.write_table(
        pa.table(
            {
                "entity": ["e1", "e1", "e2", "e3", *[f"n{i}" for i in range(30)]],
                "x": list(range(34)),
                "y": [i % 3 for i in range(34)],
            }
        ),
        path,
    )
    split = PartitionAssignment(
        split_identity="fixed-entity",
        labels=("train", "validation", *("train" for _ in range(32))),
        entity_column="entity",
    )
    report = _run(path, split=split)
    entity = next(
        item
        for item in report.findings
        if item.detector == "cross_partition_contamination"
        and item.evidence["comparison"] == "entity_identifier"
    )
    assert entity.evidence["groups"] == 1


def test_detector_failure_is_not_reported_clean(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "failure.parquet"
    pq.write_table(
        pa.table({"x": list(range(30)), "y": [i % 7 for i in range(30)]}), path
    )

    def fail(*args, **kwargs):
        raise RuntimeError("injected")

    monkeypatch.setattr("glassbox.leakage.scan.discover_candidates", fail)
    result = _run(path)
    assert not result.clean
    assert (
        next(
            item
            for item in result.coverage
            if item.detector == "target_arithmetic_identity"
        ).status
        == CheckStatus.FAILED
    )

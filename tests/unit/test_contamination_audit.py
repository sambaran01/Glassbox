"""Bounded predictor-only partition overlap audit tests."""

from __future__ import annotations

import json

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.features.contamination import (
    ContaminationAuditConfig,
    audit_partition_contamination,
    verify_contamination_audit,
    write_contamination_audit,
)


def _partitions() -> dict[str, pd.DataFrame]:
    return {
        "train": pd.DataFrame({"value": [1.0, 1.0, 2.0], "label": ["a", "a", "b"]}),
        "validation": pd.DataFrame({"value": [1.0, 3.0], "label": ["x", "y"]}),
        "test": pd.DataFrame({"value": [4.0, 3.0], "label": ["z", "z"]}),
    }


def _audit(**kwargs: object) -> dict[str, object]:
    return audit_partition_contamination(
        _partitions(),
        feature_columns=["value"],
        dataset_fingerprint="dataset-sha",
        split_identity="split-sha",
        partition_identities={
            "train": "train-id",
            "validation": "valid-id",
            "test": "test-id",
        },
        **kwargs,  # type: ignore[arg-type]
    )


def test_audit_reports_within_and_cross_partition_predictor_duplicates() -> None:
    result = _audit()
    assert result["comparison"] == "predictor_only_exact_values"
    assert result["within_partition"]["train"] == {
        "duplicate_groups": 1,
        "duplicate_rows": 1,
        "affected_rows": 2,
    }
    assert result["cross_partition"] == {
        "duplicate_groups": 2,
        "affected_rows": {"test": 1, "train": 2, "validation": 2},
        "example_group_ids": result["cross_partition"]["example_group_ids"],
    }
    assert len(result["cross_partition"]["example_group_ids"]) == 2
    assert result["skipped_checks"][0]["check"] == "full_record_overlap"
    assert "cannot confirm record overlap" in result["skipped_checks"][0]["reason"]
    assert "label" not in result["feature_columns"]
    assert result["integrity_sha256"]


def test_audit_caps_rows_and_fingerprint_memory_without_partial_counts() -> None:
    result = _audit(config=ContaminationAuditConfig(max_rows=3))
    assert result["cross_partition"]["duplicate_groups"] == 0
    assert result["within_partition"]["train"]["duplicate_groups"] is None
    skipped = result["skipped_checks"]
    assert any("exceed max_rows" in item["reason"] for item in skipped)

    partitions = _partitions()
    partitions["train"]["value"] = ["x" * 1000] * 3
    partitions["validation"]["value"] = ["small-a", "small-b"]
    partitions["test"]["value"] = ["small-c", "small-d"]
    result = audit_partition_contamination(
        partitions,
        feature_columns=["value"],
        dataset_fingerprint="dataset-sha",
        split_identity="split-sha",
        partition_identities={"train": "a", "validation": "b", "test": "c"},
        config=ContaminationAuditConfig(max_fingerprint_bytes=1024),
    )
    assert result["within_partition"]["validation"]["affected_rows"] is None
    assert any(
        "estimated fingerprint bytes" in item["reason"]
        for item in result["skipped_checks"]
    )


def test_audit_rejects_partition_schema_and_identity_mismatch() -> None:
    partitions = _partitions()
    partitions["test"] = partitions["test"].assign(other=1)
    with pytest.raises(ValueError, match="predictor columns missing"):
        audit_partition_contamination(
            partitions,
            feature_columns=["value", "other"],
            dataset_fingerprint="dataset-sha",
            split_identity="split-sha",
            partition_identities={"train": "a", "validation": "b", "test": "c"},
        )
    with pytest.raises(ValueError, match="partition identities"):
        audit_partition_contamination(
            _partitions(),
            feature_columns=["value"],
            dataset_fingerprint="dataset-sha",
            split_identity="split-sha",
            partition_identities={"train": "a"},
        )


def test_artifact_is_integrity_checked_and_never_overwritten(tmp_path) -> None:
    result = _audit()
    destination = tmp_path / "partition_contamination.json"
    digest = write_contamination_audit(result, destination)
    assert digest
    assert verify_contamination_audit(destination) == []
    original = destination.read_bytes()
    with pytest.raises(FileExistsError, match="already exists"):
        write_contamination_audit(result, destination)
    assert destination.read_bytes() == original

    payload = json.loads(destination.read_text(encoding="utf-8"))
    payload["cross_partition"]["duplicate_groups"] = 0
    destination.write_text(json.dumps(payload), encoding="utf-8")
    assert verify_contamination_audit(destination) == [
        "contamination audit integrity or schema check failed"
    ]


def test_duplicate_values_do_not_expose_raw_predictor_values() -> None:
    partitions = _partitions()
    partitions["train"]["value"] = ["sensitive/<script>alert(1)</script>"] * 3
    partitions["validation"]["value"] = ["ordinary-a", "ordinary-b"]
    partitions["test"]["value"] = ["ordinary-c", "ordinary-d"]
    result = audit_partition_contamination(
        partitions,
        feature_columns=["value"],
        dataset_fingerprint="dataset-sha",
        split_identity="split-sha",
        partition_identities={
            "train": "train-id",
            "validation": "valid-id",
            "test": "test-id",
        },
    )
    serialized = json.dumps(result, ensure_ascii=False)
    assert "sensitive" not in serialized
    assert "<script>" not in serialized


def test_fingerprint_collisions_are_confirmed_by_exact_row_bytes(monkeypatch) -> None:
    import glassbox.features.contamination as contamination

    class ConstantDigest:
        def hexdigest(self) -> str:
            return "f" * 64

    monkeypatch.setattr(
        contamination.hashlib, "sha256", lambda _value: ConstantDigest()
    )
    result = _audit()
    assert result["within_partition"]["train"]["duplicate_groups"] == 1
    assert result["cross_partition"]["duplicate_groups"] == 2


def test_cli_audits_existing_parquet_partitions_and_records_ledger(tmp_path) -> None:
    env = {
        "GLASSBOX_HOME": str(tmp_path / "home"),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "5",
    }
    paths = {}
    for name, values in (
        ("train", [1.0, 1.0, 2.0]),
        ("validation", [1.0, 3.0]),
        ("test", [3.0, 4.0]),
    ):
        path = tmp_path / f"{name}.parquet"
        pq.write_table(
            pa.table(
                {
                    "x": values,
                    "y": [index % 2 for index in range(len(values))],
                }
            ),
            path,
        )
        paths[name] = path
    columns_path = tmp_path / "columns.json"
    columns_path.write_text('["x"]', encoding="utf-8")
    identities_path = tmp_path / "partition-identities.json"
    identities_path.write_text(
        json.dumps({"train": "train-id", "validation": "valid-id", "test": "test-id"}),
        encoding="utf-8",
    )
    output = tmp_path / "partition_contamination.json"
    result = CliRunner().invoke(
        app,
        [
            "features",
            "audit-partitions",
            "--train",
            str(paths["train"]),
            "--validation",
            str(paths["validation"]),
            "--test",
            str(paths["test"]),
            "--columns-json",
            str(columns_path),
            "--partition-identities-json",
            str(identities_path),
            "--target",
            "y",
            "--dataset-fingerprint",
            "a" * 64,
            "--split-identity",
            "b" * 64,
            "--output",
            str(output),
        ],
        env=env,
    )
    assert result.exit_code == 0, result.output + str(result.exception)
    assert verify_contamination_audit(output) == []
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["cross_partition"]["duplicate_groups"] == 2
    assert payload["total_rows"] == 7
    assert "y" not in payload["feature_columns"]
    assert "Partition audit" in result.stdout

"""Integrity checks for feature utility comparison artifacts."""

from __future__ import annotations

import json

from glassbox.experiments.feature_utility import verify_utility_comparison


def test_utility_comparison_integrity_detects_edits(tmp_path) -> None:
    path = tmp_path / "comparison.json"
    payload = {"schema_version": 1, "metric": "average_precision"}
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert verify_utility_comparison(path) == [
        "utility artifact integrity check failed"
    ]


def test_utility_comparison_rejects_invalid_json(tmp_path) -> None:
    path = tmp_path / "comparison.json"
    path.write_text("{", encoding="utf-8")
    assert verify_utility_comparison(path) == ["utility artifact is missing or invalid"]

"""Tests for immutable ledger decisions."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from glassbox.ledger import InMemoryLedgerStore, Ledger, LedgerEntry
from glassbox.ledger.render import render_html_fragment, render_markdown


def fixed_clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=UTC)


def test_records_deterministic_sequences_and_exports() -> None:
    store = InMemoryLedgerStore()
    ledger = Ledger(store, "r1", fixed_clock)
    first = ledger.record(
        stage="ingestion",
        subject="format",
        decision="parquet",
        reasons=["magic bytes"],
        evidence={"format": "parquet"},
    )
    assert first.seq == 1
    assert first.display_id == "D-0001"
    assert first.timestamp == fixed_clock()
    ledger.record(
        stage="ingestion", subject="rows", decision="3", reasons=["scan"], evidence={}
    )
    other = Ledger(store, "r2", fixed_clock).record(
        stage="ingestion",
        subject="rows",
        decision="4",
        reasons=["scan"],
        evidence={},
    )
    assert other.seq == 1
    imported = Ledger.from_json(ledger.export_json(), InMemoryLedgerStore(), "r1")
    assert imported.store.list_for_run("r1") == ledger.store.list_for_run("r1")


def test_validation_requires_reasons_confidence_and_json_evidence() -> None:
    base = dict(
        run_id="r",
        seq=1,
        stage="s",
        subject="x",
        decision="d",
        reasons=["ok"],
        evidence={},
        confidence=0.5,
    )
    for overrides in (
        {"reasons": []},
        {"reasons": [""]},
        {"confidence": 1.1},
        {"confidence": -0.1},
        {"evidence": {"bad": object()}},
    ):
        with pytest.raises(ValidationError):
            LedgerEntry(**(base | overrides))


def test_override_is_append_only_and_effective() -> None:
    ledger = Ledger(InMemoryLedgerStore(), "r", fixed_clock)
    original = ledger.record(
        stage="s", subject="x", decision="a", reasons=["first"], evidence={}
    )
    replacement = ledger.override(original.seq, "b", "user chose b")
    assert ledger.store.get("r", 1) == original
    assert replacement.overrides == 1
    assert [entry.decision for entry in ledger.effective()] == ["b"]
    assert len(ledger.query(include_superseded=True)) == 2
    assert len(ledger.query()) == 1


def test_non_overridable_entry_rejects_override() -> None:
    ledger = Ledger(InMemoryLedgerStore(), "r", fixed_clock)
    entry = ledger.record(
        stage="s",
        subject="x",
        decision="a",
        reasons=["fixed"],
        evidence={},
        overridable=False,
    )
    with pytest.raises(ValueError, match="not overridable"):
        ledger.override(entry.seq, "b", "change")


def test_renderers_include_content_and_html_escape_untrusted_strings() -> None:
    hostile = '<script>alert(1)</script> "quoted"'
    entry = Ledger(InMemoryLedgerStore(), "r", fixed_clock).record(
        stage="s",
        subject=hostile,
        decision=hostile,
        reasons=[hostile],
        evidence={"payload": hostile},
    )
    assert hostile in render_markdown([entry])
    rendered = render_html_fragment([entry])
    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "&quot;quoted&quot;" in rendered
    assert "onclick" not in rendered

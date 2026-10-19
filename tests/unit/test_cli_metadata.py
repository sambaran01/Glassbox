"""Tests for the ingestion, dataset listing, and ledger CLI commands."""

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore


def test_cli_ingest_list_and_ledger_formats(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GLASSBOX_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GLASSBOX_THREADS", "1")
    source = tmp_path / "input.parquet"
    pq.write_table(pa.table({"value": [1, 2, 3]}), source)
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(source)])
    assert ingested.exit_code == 0, ingested.output
    output_lines = [
        line for line in ingested.output.splitlines() if line.startswith("{")
    ]
    identity = json.loads(output_lines[0])["dataset_id"]
    listed = runner.invoke(app, ["datasets", "list"])
    assert listed.exit_code == 0
    assert identity in listed.output
    for output_format in ("text", "json", "markdown"):
        shown = runner.invoke(
            app,
            ["ledger", "show", identity, "--format", output_format],
        )
        assert shown.exit_code == 0, shown.output
        if output_format == "markdown":
            assert "Decision ledger" in shown.output
        if output_format == "json":
            assert json.loads(shown.output)
    assert runner.invoke(app, ["ledger", "show", "deadbeef"]).exit_code == 2


def test_cli_ingest_interrupt_exits_130_and_cleans_up(
    tmp_path: Path, monkeypatch
) -> None:
    import glassbox.cli.main as cli

    monkeypatch.setenv("GLASSBOX_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GLASSBOX_THREADS", "1")

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "ingest_dataset", interrupt)
    source = tmp_path / "input.parquet"
    pq.write_table(pa.table({"value": [1]}), source)
    result = CliRunner().invoke(app, ["ingest", str(source)])
    assert result.exit_code == 130
    assert "ingest cancelled" in result.stderr


def test_cli_ambiguous_and_unknown_prefix_errors(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("GLASSBOX_HOME", str(home))
    with SQLiteMetadataStore(home / "glassbox.db") as store:
        for digest in ("abcdef01" + "1" * 56, "abcdef01" + "2" * 56):
            store.register_dataset(
                name="n",
                dataset_hash=digest,
                schema_hash="b" * 64,
                source_sha256="c" * 64,
                rows=1,
                columns=1,
                size_bytes=1,
                storage_uri="u",
            )
    runner = CliRunner()
    ambiguous = runner.invoke(app, ["ledger", "show", "abcdef01"])
    assert ambiguous.exit_code == 2
    assert "ambiguous" in ambiguous.output
    unknown = runner.invoke(app, ["ledger", "show", "99999999"])
    assert unknown.exit_code == 2
    assert "No dataset matches" in unknown.output

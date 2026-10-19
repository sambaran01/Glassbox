"""Dataset derivation CLI integration tests."""

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore


def test_derive_filters_streams_and_records_lineage(
    tmp_path: Path, monkeypatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("GLASSBOX_HOME", str(home))
    monkeypatch.setenv("GLASSBOX_THREADS", "1")
    source = tmp_path / "source.parquet"
    pq.write_table(
        pa.table(
            {"loan_status": ["Fully Paid", "Charged Off", "Current"], "x": [1, 2, 3]}
        ),
        source,
    )
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(source)])
    assert ingested.exit_code == 0, ingested.output
    parent_hash = json.loads(ingested.stdout)["dataset_hash"]
    dry = runner.invoke(
        app,
        [
            "derive",
            parent_hash[:8],
            "--where",
            "loan_status in 'Fully Paid','Charged Off'",
            "--dry-run",
            "--format",
            "json",
        ],
    )
    assert dry.exit_code == 0, dry.output
    assert json.loads(dry.stdout)["rows_after"] == 2
    made = runner.invoke(
        app,
        [
            "derive",
            parent_hash[:8],
            "--where",
            "loan_status in 'Fully Paid','Charged Off'",
            "--name",
            "binary",
            "--format",
            "json",
        ],
    )
    assert made.exit_code == 0, made.output
    derived = json.loads(made.stdout)
    assert derived["rows_after"] == 2
    stored = pq.read_table(
        home / "datasets" / derived["dataset_hash"] / "data.parquet"
    ).to_pydict()
    assert stored == {"loan_status": ["Fully Paid", "Charged Off"], "x": [1, 2]}
    with SQLiteMetadataStore(home / "glassbox.db") as store:
        record = store.get_dataset_version(derived["dataset_hash"])
        assert record is not None
        assert record["parent_version_id"] is not None
        assert "Fully Paid" in str(record["derivation_json"])
        second = runner.invoke(
            app,
            [
                "derive",
                parent_hash[:8],
                "--where",
                "loan_status in 'Fully Paid','Charged Off'",
            ],
        )
        assert second.exit_code == 0, second.output
        assert json.loads(second.stdout)["already_registered"] is True

"""CLI lifecycle coverage for saved-evidence feature discovery."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from typer.testing import CliRunner

from glassbox.cli.main import app


def test_eda_export_then_feature_discovery_cli(tmp_path: Path) -> None:
    rows = 5000
    rng = np.random.default_rng(274)
    skewed = rng.lognormal(mean=1.0, sigma=1.1, size=rows).astype(np.float32)
    skewed[::17] = np.nan
    category = np.where(np.arange(rows) % 7, "common", "rare")
    date_values = [datetime(2020, 1, 1) + timedelta(days=i % 365) for i in range(rows)]
    leakage = (skewed > np.nanmedian(skewed)).astype(np.int8)
    label = np.where(leakage, "yes", "no")
    source = tmp_path / "features.parquet"
    pq.write_table(
        pa.table(
            {
                "amount": pa.array(skewed, type=pa.float32()),
                "category": pa.array(category),
                "opened": pa.array(date_values, type=pa.timestamp("us")),
                "post_outcome": pa.array(leakage),
                "label": pa.array(label),
            }
        ),
        source,
    )
    home = tmp_path / "home"
    env = {"GLASSBOX_HOME": str(home), "GLASSBOX_MEMORY_GB": "2"}
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(source)], env=env)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    dataset_hash = json.loads(ingested.stdout)["dataset_hash"]
    evidence_path = tmp_path / "eda-evidence.json"
    analyzed = runner.invoke(
        app,
        [
            "eda",
            dataset_hash[:10],
            "--target",
            "label",
            "--analyzers",
            "numerical,categorical,datetime,quality,correlation,leakage",
            "--leakage-pattern",
            "post_outcome",
            "--save-evidence",
            str(evidence_path),
            "--quiet",
        ],
        env=env,
    )
    assert analyzed.exit_code == 0, analyzed.output + str(analyzed.exception)
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert evidence["schema_fingerprint"]
    assert evidence["target"] == "label"

    output = tmp_path / "feature_recommendations.json"
    discovered = runner.invoke(
        app,
        [
            "features",
            "discover",
            dataset_hash[:10],
            "--evidence",
            str(evidence_path),
            "--output",
            str(output),
            "--quiet",
        ],
        env=env,
    )
    assert discovered.exit_code == 0, discovered.output + str(discovered.exception)
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["dataset_fingerprint"] == dataset_hash
    assert artifact["provenance"]["models_trained"] is False
    assert artifact["provenance"]["validation_or_test_accessed"] is False
    assert "label" not in {
        name for rec in artifact["recommendations"] for name in rec["source_columns"]
    }
    suspected = [
        rec
        for rec in artifact["recommendations"]
        if "post_outcome" in rec["source_columns"]
    ]
    assert suspected
    assert all(rec["leakage_risk"] == "inherited" for rec in suspected)
    repeat_path = tmp_path / "repeat.json"
    repeated = runner.invoke(
        app,
        [
            "features",
            "discover",
            dataset_hash[:10],
            "--evidence",
            str(evidence_path),
            "--output",
            str(repeat_path),
            "--quiet",
        ],
        env=env,
    )
    assert repeated.exit_code == 0, repeated.output + str(repeated.exception)
    assert json.loads(repeat_path.read_text(encoding="utf-8")) == artifact

    ledger = runner.invoke(
        app,
        [
            "ledger",
            "show",
            dataset_hash[:10],
            "--stage",
            "feature_discovery",
            "--format",
            "json",
        ],
        env=env,
    )
    assert ledger.exit_code == 0, ledger.output + str(ledger.exception)
    decisions = json.loads(ledger.stdout)
    assert decisions
    assert all(item["stage"] == "feature_discovery" for item in decisions)

"""Golden end-to-end contract for the first-wave EDA bundle."""

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

import yaml
from benchmarks.generate import generate

from glassbox.core.budget import ResourceBudget
from glassbox.eda.analyzer import AnalysisContext
from glassbox.eda.analyzers import CategoricalAnalyzer, NumericalAnalyzer
from glassbox.eda.planner import plan_analyses
from glassbox.eda.scheduler import run_analyses
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger
from glassbox.storage.local import LocalDatasetStorage


def _stable_bundle(bundle: Any) -> dict[str, Any]:
    value = bundle.model_dump(mode="json")
    for result in value["results"]:
        result.pop("started_at", None)
        result.pop("timings", None)
    return value


def test_eda_bundle_matches_20k_seed42_golden(tmp_path: Path) -> None:
    data = generate(20_000, tmp_path / "synth_20k.parquet", seed=42, chunk_rows=10_000)
    dataset = DatasetRef(path=data)
    digest = hashlib.sha256(data.read_bytes()).hexdigest()
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=5)
    storage = LocalDatasetStorage(tmp_path / "glassbox-home")
    ledger = Ledger(InMemoryLedgerStore(), "golden-eda")
    with DuckDBEngine(budget, tmp_path / "duckdb-tmp") as engine:
        profile = profile_dataset(
            engine,
            dataset,
            ledger,
            ProfilerConfig(),
            budget,
            storage=storage,
            dataset_hash=digest,
            schema_hash="b" * 64,
        )
        classes = classify_columns(
            profile,
            ClassifierConfig(),
            target="churn",
            engine=engine,
            dataset_ref=dataset,
            storage=storage,
        )
        profile = write_classification_ledger(
            ledger, profile, classes, engine, dataset, storage=storage
        )
        analyzers = [NumericalAnalyzer(), CategoricalAnalyzer()]
        config_hash = hashlib.sha256(b"eda-golden-v1").hexdigest()
        context = AnalysisContext(
            engine=engine,
            dataset_ref=dataset,
            dataset_hash=digest,
            profile=profile,
            classification=classes,
            budget=budget,
            config={
                "analyzers_by_name": {item.name: item for item in analyzers},
                "config_hash": config_hash,
            },
            deadline=time.monotonic() + 300,
            ledger=ledger,
            storage=storage,
            target="churn",
        )
        plan = plan_analyses(analyzers, context)
        bundle = run_analyses(plan, context)
        result = _stable_bundle(bundle)
        numerical = next(
            item for item in bundle.results if item.analyzer == "numerical"
        )
        categorical = next(
            item for item in bundle.results if item.analyzer == "categorical"
        )
        assert "heavy_outlier_value" in numerical.columns
        assert "lognormal_value" in numerical.columns
        assert any(
            item.code == "potential_outliers" and "heavy_outlier_value" in item.columns
            for item in numerical.findings
        )
        assert any(
            item.code == "heavy_skew" and "lognormal_value" in item.columns
            for item in numerical.findings
        )
        assert 0.45 <= numerical.columns["zero_inflated_count"]["zero_share"] <= 0.75
        assert "constant_value" not in numerical.columns
        assert "near_constant_value" not in numerical.columns
        assert any(item.code == "high_cardinality" for item in categorical.findings)
        assert len(ledger.query(stage="eda_findings")) == sum(
            len(item.findings) for item in bundle.results
        )
    golden = Path(__file__).parents[1] / "fixtures" / "eda_bundle_20k_seed42.json"
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if os.environ.get("GLASSBOX_UPDATE_EDA_GOLDEN") == "1":
        golden.write_text(rendered, encoding="utf-8")
    assert golden.is_file(), "EDA golden fixture is missing"
    assert json.loads(golden.read_text(encoding="utf-8")) == result


def test_ci_golden_jobs_use_the_fixture_dependency_constraints() -> None:
    root = Path(__file__).parents[2]
    constraints = (root / "requirements-ci-constraints.txt").read_text(encoding="utf-8")
    assert "duckdb==1.5.6" in constraints
    assert "numpy==2.5.3" in constraints
    assert "pyarrow==25.0.1" in constraints

    workflow = yaml.safe_load((root / ".github/workflows/ci.yml").read_text())
    for job_name in ("linux-ooc", "full-python-postgres", "checks"):
        install_commands = [
            step["run"]
            for step in workflow["jobs"][job_name]["steps"]
            if step.get("run", "").startswith("python -m pip install")
        ]
        assert install_commands
        assert all(
            "-c requirements-ci-constraints.txt" in command
            for command in install_commands
        )

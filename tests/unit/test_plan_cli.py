"""Review, approval and generated execution integration for YAML plans."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.core.budget import ResourceBudget
from glassbox.features.cleaning import CleaningConfig, ColumnCleaningPolicy
from glassbox.features.execution import (
    ExplicitFeatureSelection,
    FeatureEngineeringConfig,
)
from glassbox.features.specs import TransformOperation, TransformSpec
from glassbox.modeling.split import split_indices
from glassbox.orchestration.runner import run_subprocess
from glassbox.plans import load_plan, plan_identity


@pytest.mark.slow
def test_plan_lifecycle_executes_exact_approved_configuration(tmp_path: Path) -> None:
    workflow_started = time.perf_counter()
    source = tmp_path / "plan-fixture.parquet"
    seed = 512
    row_count = 5_000
    rng = np.random.default_rng(seed)
    feature = rng.normal(size=row_count).astype(np.float64)
    target = (feature + rng.normal(scale=0.8, size=row_count) > 0).astype(np.int8)
    feature[np.arange(11, row_count, 97)] = np.nan
    skewed = rng.lognormal(mean=0.4, sigma=1.1, size=row_count).astype(np.float64)
    skewed[np.arange(9, row_count, 113)] = np.nan
    negative = rng.normal(loc=-0.25, scale=3.0, size=row_count).astype(np.float64)
    constant = np.full(row_count, 3.25, dtype=np.float64)
    near_constant = np.zeros(row_count, dtype=np.float64)
    near_constant[np.arange(4, row_count, 83)] = 1.0
    missing_numeric = rng.normal(size=row_count).astype(np.float64)
    missing_numeric[np.arange(3, row_count, 61)] = np.nan
    infinite_numeric = rng.normal(size=row_count).astype(np.float64)
    infinite_numeric[[22, 23]] = [np.inf, -np.inf]
    test_only_missing = rng.normal(size=row_count).astype(np.float64)
    low_category = np.asarray(
        ["alpha", "beta", "gamma", "café/β", "rare !"] * (row_count // 5),
        dtype=object,
    )
    low_category[np.arange(5, row_count, 41)] = None
    high_category = np.asarray(
        [f"acct-{index:05d}-ü;!" for index in range(row_count)], dtype=object
    )
    high_category[17] = "<img src=x onerror=alert(1)>"
    dates = pd.date_range("2022-01-01", periods=row_count, freq="h", tz="UTC")
    issue_date = dates.strftime("%Y-%m-%dT%H:%M:%S%z").astype(object).to_numpy().copy()
    issue_date[:6] = [
        "2024-03-10T01:30:00-0500",
        "2024-03-10T03:30:00-0400",
        "2024-11-03T01:30:00-0400",
        "2024-11-03T01:30:00-0500",
        "1970-01-01T00:00:00+0000",
        "2024-02-29T23:59:59+0000",
    ]
    invalid_dates = issue_date.copy()
    invalid_dates[np.arange(13, row_count, 173)] = "invalid-date"
    invalid_dates[np.arange(15, row_count, 191)] = None
    frame = pd.DataFrame(
        {
            "row_id": np.arange(row_count, dtype=np.int64),
            "feature": feature,
            "skewed": skewed,
            "negative": negative,
            "constant": constant,
            "near_constant": near_constant,
            "missing_numeric": missing_numeric,
            "infinite_numeric": infinite_numeric,
            "test_only_missing": test_only_missing,
            "category": np.where(np.nan_to_num(feature, nan=0.0) > 0, "high", "low"),
            "low_category": low_category,
            "high_category": high_category,
            "issue_date": issue_date,
            "invalid_date": invalid_dates,
            "target_shadow": target.copy(),
            "excluded_feature": rng.normal(size=row_count),
            "post_outcome_timestamp": np.asarray(
                ["2099-12-31T23:59:59+0000"] * row_count, dtype=object
            ),
            "churn": target,
        }
    )
    # Use the exact plan split contract to place validation/test-only values and
    # predictor duplicates; the generated training script still makes this split.
    train_indices, validation_indices, test_indices, fallback = split_indices(
        target, row_count, seed, "random", (0.6, 0.2, 0.2)
    )
    assert fallback is None
    assert all(
        np.unique(target[part]).size == 2
        for part in (train_indices, validation_indices, test_indices)
    )
    frame.loc[validation_indices[-1], "high_category"] = "validation-only-猫"
    frame.loc[test_indices[-1], "high_category"] = "test-only-\u2603"
    frame.loc[validation_indices[-1], "low_category"] = "validation-only-猫"
    frame.loc[test_indices[-1], "low_category"] = "test-only-\u2603"
    frame.loc[validation_indices[-2], "feature"] = 1.0e9
    frame.loc[validation_indices[-1], "issue_date"] = "2099-12-31T23:59:59+0000"
    frame.loc[test_indices[-1], "issue_date"] = "1900-01-01T00:00:00+0000"
    frame.loc[test_indices[-2], "test_only_missing"] = np.nan

    # Six deterministic duplicate groups: three within-partition and three
    # across train/validation, train/test and validation/test.
    copied_columns = [column for column in frame.columns if column != "row_id"]
    duplicate_pairs = [
        (train_indices[0], train_indices[1]),
        (validation_indices[0], validation_indices[1]),
        (test_indices[0], test_indices[1]),
        (train_indices[2], validation_indices[2]),
        (train_indices[3], test_indices[2]),
        (validation_indices[3], test_indices[3]),
    ]
    for source_index, destination_index in duplicate_pairs:
        frame.loc[destination_index, copied_columns] = frame.loc[
            source_index, copied_columns
        ].to_numpy()
    frame["target_shadow"] = frame["churn"].to_numpy()
    assert frame.loc[train_indices[0], copied_columns].equals(
        frame.loc[train_indices[1], copied_columns]
    )
    assert "validation-only-猫" in set(frame.loc[validation_indices, "high_category"])
    assert "validation-only-猫" not in set(frame.loc[train_indices, "high_category"])
    assert "test-only-\u2603" in set(frame.loc[test_indices, "high_category"])
    assert "validation-only-猫" not in set(frame.loc[train_indices, "low_category"])
    assert "test-only-\u2603" not in set(frame.loc[train_indices, "low_category"])
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False), source)
    home = tmp_path / "home"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "15",
    }
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(source)], env=env)
    assert ingested.exit_code == 0, ingested.output
    dataset_hash = json.loads(ingested.stdout)["dataset_hash"]
    eda_evidence = tmp_path / "eda-evidence.json"
    eda = runner.invoke(
        app,
        [
            "eda",
            dataset_hash[:12],
            "--target",
            "churn",
            "--preset",
            "thorough",
            "--analyzers",
            "target,quality,leakage",
            "--save-evidence",
            str(eda_evidence),
            "--format",
            "json",
        ],
        env=env,
    )
    assert eda.exit_code == 0, eda.output + str(eda.exception)
    eda_bundle = json.loads(eda.stdout)
    assert eda_bundle["dataset_hash"] == dataset_hash
    assert eda_bundle["metadata"]["preset"] == "thorough"
    assert [item["analyzer"] for item in eda_bundle["results"]] == [
        "target",
        "quality",
        "leakage",
    ]
    saved_eda = json.loads(eda_evidence.read_text(encoding="utf-8"))
    assert any(
        item["stage"] == "analysis_configuration" for item in saved_eda["ledger"]
    )
    eda_report_path = tmp_path / "eda-report.html"
    eda_report = runner.invoke(
        app,
        [
            "report",
            "--evidence",
            str(eda_evidence),
            "--output",
            str(eda_report_path),
        ],
        env=env,
    )
    assert eda_report.exit_code == 0, eda_report.output + str(eda_report.exception)
    assert "suspicious_leakage_signal" in eda_report_path.read_text(encoding="utf-8")
    recommendations_path = tmp_path / "feature-recommendations.json"
    discovered = runner.invoke(
        app,
        [
            "features",
            "discover",
            dataset_hash[:12],
            "--evidence",
            str(eda_evidence),
            "--output",
            str(recommendations_path),
            "--memory-gb",
            "2",
            "--threads",
            "1",
        ],
        env=env,
    )
    assert discovered.exit_code == 0, discovered.output + str(discovered.exception)
    recommendations = json.loads(recommendations_path.read_text(encoding="utf-8"))
    assert recommendations["dataset_fingerprint"] == dataset_hash
    plan_path = tmp_path / "plan.yaml"
    planned = runner.invoke(
        app,
        [
            "plan",
            dataset_hash[:12],
            "--target",
            "churn",
            "--family",
            "linear",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "15",
            "--seed",
            str(seed),
            "--exclude",
            "target_shadow",
            "--exclude",
            "excluded_feature",
            "--exclude",
            "post_outcome_timestamp",
            "--exclude",
            "row_id",
            "--exclude",
            "infinite_numeric",
            "--include",
            "high_category",
            "--include",
            "issue_date",
            "--include",
            "invalid_date",
            "--include",
            "test_only_missing",
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        env=env,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    plan = load_plan(plan_path)
    assert plan.approval.status == "pending"
    assert set(plan.configurations) == {"dummy", "logistic"}

    pending_run = runner.invoke(
        app, ["run", "--plan", str(plan_path), "--yes", "--quiet"], env=env
    )
    assert pending_run.exit_code != 0
    assert "pending" in pending_run.output

    changed = runner.invoke(
        app,
        [
            "plan-override",
            str(plan_path),
            "--field",
            "split.strategy",
            "--value",
            '"random"',
            "--reason",
            "Reviewed random split for this synthetic fixture.",
        ],
        env=env,
    )
    assert changed.exit_code == 0, changed.output + str(changed.exception)
    plan = load_plan(plan_path)
    assert plan.approval.status == "pending"
    assert plan.overrides[0].previous_value == "stratified"
    assert plan.configurations["dummy"].split.strategy == "random"
    assert plan.configurations["logistic"].split.strategy == "random"
    assert {override.field for override in plan.overrides} == {
        "configurations.dummy.split.strategy",
        "configurations.logistic.split.strategy",
    }

    feature_config = FeatureEngineeringConfig(
        transformations=TransformSpec(
            operations=[
                TransformOperation(
                    operation_id="scale_feature",
                    type="standard_scale",
                    sources=["feature"],
                ),
                TransformOperation(
                    operation_id="clip_skewed",
                    type="quantile_clip",
                    sources=["skewed"],
                    output="skewed__clipped",
                    params={"lower_quantile": 0.1, "upper_quantile": 0.9},
                ),
                TransformOperation(
                    operation_id="signed_negative",
                    type="signed_log1p",
                    sources=["negative"],
                ),
                TransformOperation(
                    operation_id="frequency_category",
                    type="frequency",
                    sources=["low_category"],
                    output="low_category__frequency",
                ),
                TransformOperation(
                    operation_id="rare_category",
                    type="rare_group",
                    sources=["low_category"],
                    params={"min_frequency": 4},
                ),
                TransformOperation(
                    operation_id="hash_high_cardinality",
                    type="hashing",
                    sources=["high_category"],
                    output="high_category__hash",
                    params={"n_features": 4, "seed": seed},
                ),
                TransformOperation(
                    operation_id="calendar_parts",
                    type="datetime_parts",
                    sources=["issue_date"],
                    output="issue_calendar",
                    params={
                        "parts": ["year", "month", "hour_sin"],
                        "format": "%Y-%m-%dT%H:%M:%S%z",
                        "timezone": "utc",
                        "invalid_policy": "raise",
                    },
                ),
                TransformOperation(
                    operation_id="invalid_calendar",
                    type="datetime_parts",
                    sources=["invalid_date"],
                    output="invalid_calendar",
                    params={
                        "parts": ["month"],
                        "format": "%Y-%m-%dT%H:%M:%S%z",
                        "timezone": "utc",
                        "invalid_policy": "coerce",
                    },
                ),
                TransformOperation(
                    operation_id="missing_numeric_flag",
                    type="missing_indicator",
                    sources=["missing_numeric"],
                    params={"output_name": "missing_numeric__was_missing"},
                ),
                TransformOperation(
                    operation_id="test_missing_flag",
                    type="missing_indicator",
                    sources=["test_only_missing"],
                    params={"output_name": "test_only_missing__was_missing"},
                ),
            ],
            target="churn",
            excluded_columns=[
                "target_shadow",
                "excluded_feature",
                "post_outcome_timestamp",
                "row_id",
                "infinite_numeric",
            ],
            known_leakage={"target_shadow": ["target_derived"]},
            max_output_features=64,
        ),
        selection=ExplicitFeatureSelection(
            mode="explicit",
            retained_features=[
                "feature__standard_scale",
                "skewed__clipped",
                "negative__signed_log1p",
                "low_category__frequency",
                "low_category__rare_group",
                *[f"high_category__hash__hash_{index:04d}" for index in range(4)],
                "issue_calendar__year",
                "issue_calendar__month",
                "issue_calendar__hour_sin",
                "missing_numeric__was_missing",
            ],
        ),
    )
    from glassbox.features.execution import validate_feature_engineering_config

    planned_logistic = plan.configurations["logistic"]
    planned_included = planned_logistic.preprocessing.included_columns
    planned_excluded = [
        item.name for item in planned_logistic.preprocessing.excluded_columns
    ]
    target_source = feature_config.model_copy(
        update={
            "transformations": feature_config.transformations.model_copy(
                update={
                    "operations": [
                        *feature_config.transformations.operations,
                        TransformOperation(
                            operation_id="target_as_feature",
                            type="standard_scale",
                            sources=["churn"],
                        ),
                    ]
                }
            )
        }
    )
    with pytest.raises(ValueError, match="target-derived predictors"):
        validate_feature_engineering_config(
            target_source,
            target="churn",
            included_columns=planned_included,
            excluded_columns=planned_excluded,
            dataset_fingerprint=dataset_hash,
            schema_fingerprint=plan.dataset.schema_fingerprint,
        )
    excluded_source = feature_config.model_copy(
        update={
            "transformations": feature_config.transformations.model_copy(
                update={
                    "operations": [
                        *feature_config.transformations.operations,
                        TransformOperation(
                            operation_id="excluded_as_feature",
                            type="standard_scale",
                            sources=["excluded_feature"],
                        ),
                    ]
                }
            )
        }
    )
    with pytest.raises(ValueError, match="excluded sources"):
        validate_feature_engineering_config(
            excluded_source,
            target="churn",
            included_columns=planned_included,
            excluded_columns=planned_excluded,
            dataset_fingerprint=dataset_hash,
            schema_fingerprint=plan.dataset.schema_fingerprint,
        )
    feature_override = runner.invoke(
        app,
        [
            "plan-override",
            str(plan_path),
            "--field",
            "configurations.logistic.feature_engineering",
            "--value",
            json.dumps(feature_config.model_dump(mode="json")),
            "--reason",
            "Approve the explicit training-only feature transform for this fixture.",
        ],
        env=env,
    )
    assert feature_override.exit_code == 0, feature_override.output
    cleaning_config = CleaningConfig(
        columns=[
            ColumnCleaningPolicy(
                column="feature",
                kind="numeric",
                imputation="numeric_median",
                infinity="as_missing",
            ),
            ColumnCleaningPolicy(
                column="skewed", kind="numeric", imputation="numeric_mean"
            ),
            ColumnCleaningPolicy(
                column="low_category",
                kind="categorical",
                imputation="categorical_most_frequent",
            ),
            ColumnCleaningPolicy(
                column="issue_date",
                kind="datetime",
                invalid="reject",
                datetime_format="%Y-%m-%dT%H:%M:%S%z",
            ),
            ColumnCleaningPolicy(
                column="invalid_date",
                kind="datetime",
                invalid="as_missing",
                datetime_format="%Y-%m-%dT%H:%M:%S%z",
            ),
        ]
    )
    cleaning_override = runner.invoke(
        app,
        [
            "plan-override",
            str(plan_path),
            "--field",
            "configurations.logistic.cleaning",
            "--value",
            json.dumps(cleaning_config.model_dump(mode="json")),
            "--reason",
            "Fit explicit numeric imputation on each permitted training subset.",
        ],
        env=env,
    )
    assert cleaning_override.exit_code == 0, cleaning_override.output
    for field, value in (
        ("search.strategy", '"successive_halving"'),
        ("search.initial_fraction", "0.5"),
        ("search.reduction_factor", "2"),
        ("search.max_rounds", "2"),
    ):
        search_override = runner.invoke(
            app,
            [
                "plan-override",
                str(plan_path),
                "--field",
                field,
                "--value",
                value,
                "--reason",
                "Use a bounded two-round feature-engineering search in this fixture.",
            ],
            env=env,
        )
        assert search_override.exit_code == 0, search_override.output

    approved_result = runner.invoke(app, ["plan-approve", str(plan_path)], env=env)
    assert approved_result.exit_code == 0, approved_result.output
    plan = load_plan(plan_path)
    approved_identity = plan_identity(plan)
    assert plan.approval.status == "approved"
    assert plan.approval.ledger_run_id is not None
    assert plan.overrides[0].ledger_sequence is not None

    validated = runner.invoke(app, ["plan-validate", str(plan_path)], env=env)
    assert validated.exit_code == 0, validated.output
    assert json.loads(validated.stdout)["plan_identity"] == approved_identity

    # Run the public train-only transform and selection commands on partitions
    # derived from the same registered rows and the approved split identity.
    registered_data = home / "datasets" / dataset_hash / "data.parquet"
    registered_frame = pq.read_table(registered_data).to_pandas()
    assert registered_frame["row_id"].tolist() == list(range(row_count))
    partition_paths = {
        "train": tmp_path / "partition-train.parquet",
        "validation": tmp_path / "partition-validation.parquet",
        "test": tmp_path / "partition-test.parquet",
    }
    for name, indices in (
        ("train", train_indices),
        ("validation", validation_indices),
        ("test", test_indices),
    ):
        pq.write_table(
            pa.Table.from_pandas(
                registered_frame.iloc[indices].reset_index(drop=True),
                preserve_index=False,
            ),
            partition_paths[name],
        )
    split_spec = plan.configurations["logistic"].split.model_dump(mode="json")
    split_digest = hashlib.sha256()
    split_digest.update(dataset_hash.encode("utf-8"))
    split_digest.update(
        json.dumps(split_spec, sort_keys=True, separators=(",", ":")).encode()
    )
    for name, indices in (
        ("train", train_indices),
        ("validation", validation_indices),
        ("test", test_indices),
    ):
        split_digest.update(name.encode())
        split_digest.update(np.asarray(indices, dtype=np.int64).tobytes())
    partition_identity = split_digest.hexdigest()

    audit_columns = [
        "feature",
        "skewed",
        "negative",
        "constant",
        "near_constant",
        "missing_numeric",
        "category",
        "low_category",
        "high_category",
        "issue_date",
        "invalid_date",
        "excluded_feature",
    ]
    audit_columns_path = tmp_path / "audit-columns.json"
    audit_columns_path.write_text(json.dumps(audit_columns), encoding="utf-8")
    partition_identities = {
        name: hashlib.sha256(
            name.encode() + np.asarray(indices, dtype=np.int64).tobytes()
        ).hexdigest()
        for name, indices in (
            ("train", train_indices),
            ("validation", validation_indices),
            ("test", test_indices),
        )
    }
    partition_identities_path = tmp_path / "partition-identities.json"
    partition_identities_path.write_text(
        json.dumps(partition_identities), encoding="utf-8"
    )
    contamination_path = tmp_path / "partition-contamination.json"
    contamination = runner.invoke(
        app,
        [
            "features",
            "audit-partitions",
            "--train",
            str(partition_paths["train"]),
            "--validation",
            str(partition_paths["validation"]),
            "--test",
            str(partition_paths["test"]),
            "--columns-json",
            str(audit_columns_path),
            "--partition-identities-json",
            str(partition_identities_path),
            "--target",
            "churn",
            "--dataset-fingerprint",
            dataset_hash,
            "--split-identity",
            partition_identity,
            "--output",
            str(contamination_path),
        ],
        env=env,
    )
    assert contamination.exit_code == 0, contamination.output + str(
        contamination.exception
    )
    contamination_result = json.loads(contamination_path.read_text(encoding="utf-8"))
    assert contamination_result["within_partition"]["train"]["duplicate_groups"] == 1
    assert (
        contamination_result["within_partition"]["validation"]["duplicate_groups"] == 1
    )
    assert contamination_result["within_partition"]["test"]["duplicate_groups"] == 1
    assert contamination_result["cross_partition"]["duplicate_groups"] == 3
    assert contamination_result["cross_partition"]["affected_rows"] == {
        "train": 2,
        "validation": 2,
        "test": 2,
    }
    assert "churn" not in contamination_result["feature_columns"]
    assert "acct-00000-ü;!" not in contamination_path.read_text(encoding="utf-8")
    from glassbox.features.contamination import verify_contamination_audit

    assert verify_contamination_audit(contamination_path) == []

    transform_spec = feature_config.transformations.model_copy(
        update={
            "dataset_fingerprint": dataset_hash,
            "schema_fingerprint": plan.dataset.schema_fingerprint,
            "split_identity": partition_identity,
        }
    )
    transform_spec_path = tmp_path / "adversarial-transform-spec.json"
    transform_spec_path.write_text(
        json.dumps(transform_spec.model_dump(mode="json"), sort_keys=True),
        encoding="utf-8",
    )
    transformed_dir = tmp_path / "adversarial-transformed"
    transformed = runner.invoke(
        app,
        [
            "features",
            "transform",
            "--spec",
            str(transform_spec_path),
            "--train",
            str(partition_paths["train"]),
            "--validation",
            str(partition_paths["validation"]),
            "--test",
            str(partition_paths["test"]),
            "--output",
            str(transformed_dir),
            "--memory-gb",
            "2",
            "--threads",
            "1",
        ],
        env=env,
    )
    assert transformed.exit_code == 0, transformed.output + str(transformed.exception)
    standalone_state = json.loads(
        (transformed_dir / "fitted_state.json").read_text(encoding="utf-8")
    )
    assert standalone_state["spec"]["split_identity"] == partition_identity
    assert standalone_state["output_names"] == [
        "feature__standard_scale",
        "skewed__clipped",
        "negative__signed_log1p",
        "low_category__frequency",
        "low_category__rare_group",
        *[f"high_category__hash__hash_{index:04d}" for index in range(4)],
        "issue_calendar__year",
        "issue_calendar__month",
        "issue_calendar__hour_sin",
        "invalid_calendar__month",
        "missing_numeric__was_missing",
        "test_only_missing__was_missing",
    ]
    from glassbox.features.selection_models import SelectionConfig

    selection_config_path = tmp_path / "selection-config.json"
    selection_config_path.write_text(
        json.dumps(
            SelectionConfig(
                non_finite_policy="zero",
                max_samples=1000,
                max_features=64,
                random_seed=seed,
            ).model_dump(mode="json")
        ),
        encoding="utf-8",
    )
    selection_path = tmp_path / "adversarial-selection.json"
    selection = runner.invoke(
        app,
        [
            "features",
            "select",
            "--train",
            str(partition_paths["train"]),
            "--state",
            str(transformed_dir / "fitted_state.json"),
            "--config",
            str(selection_config_path),
            "--target",
            "churn",
            "--dataset-fingerprint",
            dataset_hash,
            "--partition-identity",
            partition_identity,
            "--problem-type",
            "binary_classification",
            "--output",
            str(selection_path),
            "--memory-gb",
            "2",
            "--threads",
            "1",
        ],
        env=env,
    )
    assert selection.exit_code == 0, selection.output + str(selection.exception)
    selection_artifact = json.loads(selection_path.read_text(encoding="utf-8"))
    assert selection_artifact["partition_identity"] == partition_identity
    assert "churn" not in selection_artifact["evaluated_features"]

    from glassbox.plans import validate_approved_plan

    original_logistic = plan.configurations["logistic"]
    changed_feature = feature_config.model_copy(
        update={
            "selection": feature_config.selection.model_copy(
                update={"retained_features": ["skewed__clipped"]}
            )
        }
    )
    changed_cleaning = cleaning_config.model_copy(
        update={
            "columns": [
                policy.model_copy(update={"imputation": "numeric_mean"})
                if policy.column == "feature"
                else policy
                for policy in cleaning_config.columns
            ]
        }
    )
    changed_operation = feature_config.model_copy(
        update={
            "transformations": feature_config.transformations.model_copy(
                update={
                    "operations": [
                        operation.model_copy(
                            update={
                                "params": {"lower_quantile": 0.2, "upper_quantile": 0.9}
                            }
                        )
                        if operation.operation_id == "clip_skewed"
                        else operation
                        for operation in feature_config.transformations.operations
                    ]
                }
            )
        }
    )
    changed_exclusions = feature_config.model_copy(
        update={
            "transformations": feature_config.transformations.model_copy(
                update={
                    "excluded_columns": ["target_shadow", "excluded_feature", "row_id"]
                }
            )
        }
    )
    mutations = [
        original_logistic.model_copy(
            update={"cleaning": changed_cleaning.model_dump(mode="json")}
        ),
        original_logistic.model_copy(
            update={"feature_engineering": changed_feature.model_dump(mode="json")}
        ),
        original_logistic.model_copy(
            update={"feature_engineering": changed_operation.model_dump(mode="json")}
        ),
        original_logistic.model_copy(
            update={"feature_engineering": changed_exclusions.model_dump(mode="json")}
        ),
        original_logistic.model_copy(
            update={
                "budget": original_logistic.budget.model_copy(update={"memory_gb": 3.0})
            }
        ),
    ]
    for tampered_config in mutations:
        configurations = dict(plan.configurations)
        configurations["logistic"] = tampered_config
        with pytest.raises(ValueError, match="stale|approval|identity"):
            validate_approved_plan(
                plan.model_copy(update={"configurations": configurations})
            )

    utility_path = tmp_path / "feature-utility.json"
    utility = runner.invoke(
        app,
        [
            "features",
            "evaluate",
            "--plan",
            str(plan_path),
            "--dataset",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--model",
            "logistic",
            "--output",
            str(utility_path),
        ],
        env=env,
    )
    assert utility.exit_code == 0, utility.output + str(utility.exception)
    utility_result = json.loads(utility_path.read_text(encoding="utf-8"))
    assert utility_result["comparable"] is True
    assert utility_result["test_partition_accessed"] is False
    assert (
        utility_result["arms"]["baseline"]["partition_identity"]
        == (utility_result["arms"]["engineered"]["partition_identity"])
    )
    assert utility_result["arms"]["baseline"]["manifest_verified"] is True
    assert utility_result["arms"]["engineered"]["manifest_verified"] is True
    from glassbox.experiments.feature_utility import verify_utility_comparison

    assert verify_utility_comparison(utility_path) == []
    utility_seconds = utility_result["elapsed_seconds"]
    utility_delta = utility_result["metric_difference_engineered_minus_baseline"]

    result = runner.invoke(app, ["run", "--plan", str(plan_path), "--yes"], env=env)
    assert result.exit_code == 0, result.output + str(result.exception)
    artifact = re.search(r"Artifact: (.+?) \(\d+ bytes;", result.stdout)
    assert artifact is not None, result.stdout
    package = Path(artifact.group(1))
    assert verify_manifest(package) == []
    plan_metadata = json.loads(
        (package / "metadata" / "plan.json").read_text(encoding="utf-8")
    )
    assert plan_metadata["plan_identity"] == approved_identity
    assert plan_metadata["approval_identity"] == plan.approval.approval_identity
    assert {override["field"] for override in plan_metadata["overrides"]} == {
        "configurations.dummy.split.strategy",
        "configurations.logistic.split.strategy",
        "configurations.logistic.feature_engineering",
        "configurations.logistic.cleaning",
        "configurations.dummy.search.strategy",
        "configurations.logistic.search.strategy",
        "configurations.dummy.search.initial_fraction",
        "configurations.logistic.search.initial_fraction",
        "configurations.dummy.search.reduction_factor",
        "configurations.logistic.search.reduction_factor",
        "configurations.dummy.search.max_rounds",
        "configurations.logistic.search.max_rounds",
    }
    assert (
        plan_metadata["executed_winner_configuration_hash"]
        == (plan_metadata["resolved_configuration_hashes"][plan_metadata["winner"]])
    )
    winner = plan_metadata["winner"]
    executed_config = json.loads(
        (package / "config" / "config.json").read_text(encoding="utf-8")
    )
    approved_config = plan.configurations[winner]
    assert executed_config["split"] == approved_config.split.model_dump(mode="json")
    assert executed_config["preprocessing"]["included_columns"] == (
        approved_config.preprocessing.included_columns
    )
    assert executed_config["preprocessing"]["excluded_columns"] == [
        item.model_dump(mode="json")
        for item in approved_config.preprocessing.excluded_columns
    ]
    assert executed_config["feature_engineering"] == feature_config.model_dump(
        mode="json"
    )
    assert executed_config["cleaning"] == cleaning_config.model_dump(mode="json")
    search_results = json.loads(
        (package / "metadata" / "search-results.json").read_text(encoding="utf-8")
    )
    assert [item["training_fraction"] for item in search_results["rounds"]] == [
        0.5,
        1.0,
    ]
    logistic_outcomes = [
        item["candidates"]["logistic"] for item in search_results["rounds"]
    ]
    assert all(
        item["run_info"]["partition_identity"] == partition_identity
        for item in logistic_outcomes
    )
    feature_state = json.loads(
        (package / "metadata" / "feature-engineering.json").read_text(encoding="utf-8")
    )
    assert feature_state["approved_config_identity"] == feature_config.identity
    assert feature_state["selected_feature_names"] == (
        feature_config.selection.retained_features
    )
    assert (
        feature_state["training_subset_identity"]
        == logistic_outcomes[-1]["run_info"]["training_subset_identity"]
    )
    assert "target_shadow" not in feature_state["generated_feature_names"]
    assert "excluded_feature" not in feature_state["generated_feature_names"]
    assert "post_outcome_timestamp" not in feature_state["generated_feature_names"]
    final_rung_rows = int(logistic_outcomes[-1]["run_info"]["rows_used"])
    final_rung_indices = train_indices[
        np.random.default_rng(seed).permutation(len(train_indices))[:final_rung_rows]
    ]
    final_training = registered_frame.iloc[final_rung_indices]
    finite_feature = final_training["feature"].to_numpy(dtype=np.float64)
    finite_feature = finite_feature[np.isfinite(finite_feature)]
    expected_feature_median = float(np.median(finite_feature))
    assert feature_state["cleaning_state"]["state"]["columns"]["feature"][
        "imputation_value"
    ] == pytest.approx(expected_feature_median)
    filled_feature = np.where(
        np.isfinite(final_training["feature"].to_numpy(dtype=np.float64)),
        final_training["feature"].to_numpy(dtype=np.float64),
        expected_feature_median,
    )
    fitted_operations = feature_state["fitted_state"]["fitted_state"]["operations"]
    assert fitted_operations["scale_feature"]["center"] == pytest.approx(
        float(filled_feature.mean())
    )
    assert fitted_operations["scale_feature"]["scale"] == pytest.approx(
        float(filled_feature.std(ddof=0))
    )
    raw_skewed = final_training["skewed"].to_numpy(dtype=np.float64)
    imputed_skewed = np.where(
        np.isfinite(raw_skewed),
        raw_skewed,
        float(final_training["skewed"].mean()),
    )
    assert fitted_operations["clip_skewed"]["lower"] == pytest.approx(
        float(np.quantile(imputed_skewed, 0.1))
    )
    assert fitted_operations["clip_skewed"]["upper"] == pytest.approx(
        float(np.quantile(imputed_skewed, 0.9))
    )
    learned_frequencies = fitted_operations["frequency_category"]["frequencies"]
    training_categories = set(final_training["low_category"].dropna().astype(str))
    assert set(learned_frequencies) == training_categories
    assert "validation-only-猫" not in learned_frequencies
    assert "test-only-\u2603" not in learned_frequencies
    assert fitted_operations["calendar_parts"]["timezone"] == "utc"
    assert fitted_operations["invalid_calendar"]["invalid_policy"] == "coerce"
    assert fitted_operations["test_missing_flag"]["training_has_missing"] is False
    assert (
        len(
            {item["run_info"]["training_subset_identity"] for item in logistic_outcomes}
        )
        == 2
    )
    assert (
        len(
            {
                item["run_info"]["feature_engineering"]["transformation_state_identity"]
                for item in logistic_outcomes
            }
        )
        == 2
    )
    assert all(
        item["run_info"]["cleaning"]["state_identity"] for item in logistic_outcomes
    )
    assert (
        len(
            {
                item["run_info"]["cleaning"]["state_identity"]
                for item in logistic_outcomes
            }
        )
        == 2
    )
    fitted_cleaning_values = []
    for outcome in logistic_outcomes:
        rung_output = (
            package.parent
            / "search_output"
            / outcome["output_directory"]
            / "feature_engineering_state.json"
        )
        rung_state = json.loads(rung_output.read_text(encoding="utf-8"))
        fitted_cleaning_values.append(
            rung_state["cleaning_state"]["state"]["columns"]["feature"][
                "imputation_value"
            ]
        )
        # Independently reconstruct the permitted training subset using the
        # fixture's known random split and search sampler contract.
        rung_rows = int(outcome["run_info"]["rows_used"])
        rung_indices = train_indices[
            np.random.default_rng(seed).permutation(len(train_indices))[:rung_rows]
        ]
        raw_training_feature = registered_frame.iloc[rung_indices]["feature"]
        expected_median = float(raw_training_feature.median())
        assert fitted_cleaning_values[-1] == pytest.approx(expected_median)
        fitted_skew_mean = rung_state["cleaning_state"]["state"]["columns"]["skewed"][
            "imputation_value"
        ]
        expected_skew_mean = float(registered_frame.iloc[rung_indices]["skewed"].mean())
        assert fitted_skew_mean == pytest.approx(expected_skew_mean)
    # Each rung learned its median from its own nested training subset.
    assert len(set(fitted_cleaning_values)) == 2
    package_ledger = json.loads(
        (package / "metadata" / "ledger.json").read_text(encoding="utf-8")
    )
    feature_decisions = [
        item for item in package_ledger if item["stage"] == "feature_engineering"
    ]
    assert {item["subject"] for item in feature_decisions} >= {
        "logistic:round_1",
        "logistic:round_2",
    }
    assert any(item["stage"] == "cleaning" for item in package_ledger)
    replay_dir = tmp_path / "isolated-replay"
    replay_started = time.perf_counter()
    replay = run_subprocess(
        [
            sys.executable,
            "-B",
            str(package / "source" / "training.py"),
            "--data",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--out",
            str(replay_dir),
            "--threads",
            "1",
        ],
        cwd=package / "source",
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=120,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=15),
    )
    assert replay.exit_code == 0, replay.stdout_tail + replay.stderr_tail
    replay_seconds = time.perf_counter() - replay_started
    original_dir = (
        package.parent / "search_output" / logistic_outcomes[-1]["output_directory"]
    )
    replay_metrics = json.loads(
        (replay_dir / "metrics.json").read_text(encoding="utf-8")
    )
    original_metrics = json.loads(
        (original_dir / "metrics.json").read_text(encoding="utf-8")
    )
    assert replay_metrics["validation"] == original_metrics["validation"]
    assert pq.read_table(replay_dir / "predictions_validation_sample.parquet").equals(
        pq.read_table(original_dir / "predictions_validation_sample.parquet")
    )
    replay_info = json.loads((replay_dir / "run_info.json").read_text(encoding="utf-8"))
    original_info = json.loads(
        (original_dir / "run_info.json").read_text(encoding="utf-8")
    )
    assert replay_info["partition_identity"] == original_info["partition_identity"]
    assert verify_manifest(package) == []

    search_replay_dir = tmp_path / "isolated-search-replay"
    search_replay_started = time.perf_counter()
    search_replay = run_subprocess(
        [
            sys.executable,
            "-B",
            str(package / "source" / "search.py"),
            "--data",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--out",
            str(search_replay_dir),
            "--memory-gb",
            "2",
            "--time-minutes",
            "15",
            "--threads",
            "1",
        ],
        cwd=package / "source",
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=180,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=15),
    )
    assert search_replay.exit_code == 0, (
        search_replay.stdout_tail + search_replay.stderr_tail
    )
    search_replay_seconds = time.perf_counter() - search_replay_started
    replay_search_results = json.loads(
        (search_replay_dir / "search-results.json").read_text(encoding="utf-8")
    )
    assert (
        replay_search_results["selected_candidate"]
        == search_results["selected_candidate"]
    )
    for original_round, replay_round in zip(
        search_results["rounds"], replay_search_results["rounds"], strict=True
    ):
        original_candidate = original_round["candidates"]["logistic"]
        replay_candidate = replay_round["candidates"]["logistic"]
        assert (
            replay_candidate["validation_metrics"]
            == original_candidate["validation_metrics"]
        )
        assert (
            replay_candidate["run_info"]["training_subset_identity"]
            == (original_candidate["run_info"]["training_subset_identity"])
        )
        assert (
            replay_candidate["run_info"]["feature_engineering"]
            == (original_candidate["run_info"]["feature_engineering"])
        )
    assert verify_manifest(package) == []

    report_path = tmp_path / "approved-experiment.html"
    report = runner.invoke(
        app,
        [
            "report",
            "--experiment",
            package.parent.name,
            "--output",
            str(report_path),
        ],
        env=env,
    )
    assert report.exit_code == 0, report.output + str(report.exception)
    rendered = report_path.read_text(encoding="utf-8")
    assert "Review plan and approval" in rendered
    assert approved_identity in rendered
    assert "Reviewed random split for this synthetic fixture." in rendered
    assert "Feature engineering execution" in rendered
    assert feature_config.identity in rendered
    assert "feature__standard_scale" in rendered
    prediction_path = tmp_path / "raw-input-predictions.parquet"
    prediction = run_subprocess(
        [
            sys.executable,
            "-B",
            str(package / "source" / "predict.py"),
            "--input",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(prediction_path),
            "--chunk-rows",
            "500",
        ],
        cwd=package / "source",
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=60,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=15),
    )
    assert prediction.exit_code == 0, prediction.stdout_tail + prediction.stderr_tail
    prediction_table = pq.read_table(prediction_path)
    assert prediction_table.num_rows == row_count
    assert "churn" not in prediction_table.column_names
    export_dir = tmp_path / "transformed-export"
    export_started = time.perf_counter()
    exported = runner.invoke(
        app,
        [
            "features",
            "export",
            "--package",
            str(package),
            "--input",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--output",
            str(export_dir),
            "--chunk-rows",
            "1000",
        ],
        env=env,
    )
    assert exported.exit_code == 0, exported.output + str(exported.exception)
    from glassbox.artifacts.feature_export import verify_export

    assert verify_export(export_dir) == []
    export_manifest = json.loads(
        (export_dir / "export-manifest.json").read_text(encoding="utf-8")
    )
    assert export_manifest["representation"] == "sparse_npz"
    assert export_manifest["row_count"] == row_count
    assert export_manifest["column_count"] == len(
        feature_state["selected_feature_names"]
    )
    assert (
        export_manifest["output_feature_names"]
        == feature_state["selected_feature_names"]
    )
    assert (
        export_manifest["feature_state_hash"]
        == hashlib.sha256(
            (package / "metadata" / "feature-engineering.json").read_bytes()
        ).hexdigest()
    )
    from scipy import sparse

    exported_matrix = sparse.load_npz(export_dir / "features.npz")
    assert sparse.isspmatrix_csr(exported_matrix)
    assert exported_matrix.shape == (
        row_count,
        len(feature_state["selected_feature_names"]),
    )
    assert np.isfinite(exported_matrix.data).all()
    first_export_row = exported_matrix.getrow(0)
    expected_first_timestamp = pd.to_datetime(
        registered_frame.loc[0, "issue_date"],
        format="%Y-%m-%dT%H:%M:%S%z",
        utc=True,
    )
    selected_names = feature_state["selected_feature_names"]
    for component, expected in (
        ("year", expected_first_timestamp.year),
        ("month", expected_first_timestamp.month),
    ):
        assert (
            first_export_row[0, selected_names.index(f"issue_calendar__{component}")]
            == expected
        )
    assert first_export_row[
        0, selected_names.index("issue_calendar__hour_sin")
    ] == pytest.approx(np.sin(2 * np.pi * expected_first_timestamp.hour / 24))
    from glassbox.artifacts.feature_export import _load_packaged_model

    packaged_model = _load_packaged_model(package, package / "model" / "model.joblib")
    required_inputs = executed_config["preprocessing"]["included_columns"]
    raw_head = (
        pq.read_table(
            home / "datasets" / dataset_hash / "data.parquet",
            columns=required_inputs,
        )
        .slice(0, 16)
        .to_pandas()
    )
    expected_head = packaged_model.named_steps["preprocessor"].transform(raw_head)
    assert sparse.issparse(expected_head)
    assert (exported_matrix[:16] != expected_head).nnz == 0
    exported_feature_names = feature_state["selected_feature_names"]
    first_export_row = exported_matrix.getrow(0)
    issue_timestamp = pd.to_datetime(
        registered_frame.loc[0, "issue_date"],
        format="%Y-%m-%dT%H:%M:%S%z",
        utc=True,
    )
    assert first_export_row[
        0, exported_feature_names.index("issue_calendar__year")
    ] == (issue_timestamp.year)
    assert first_export_row[
        0, exported_feature_names.index("issue_calendar__month")
    ] == (issue_timestamp.month)
    expected_hour_sin = np.sin(2 * np.pi * issue_timestamp.hour / 24)
    assert first_export_row[
        0, exported_feature_names.index("issue_calendar__hour_sin")
    ] == pytest.approx(expected_hour_sin)
    # The package export is non-overwriting. A rejected repeat must preserve
    # the already verified artifact byte-for-byte.
    prior_export_hash = hashlib.sha256(
        (export_dir / "features.npz").read_bytes()
    ).hexdigest()
    repeat_export = runner.invoke(
        app,
        [
            "features",
            "export",
            "--package",
            str(package),
            "--input",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--output",
            str(export_dir),
            "--chunk-rows",
            "1000",
        ],
        env=env,
    )
    assert repeat_export.exit_code != 0
    assert verify_export(export_dir) == []
    assert hashlib.sha256((export_dir / "features.npz").read_bytes()).hexdigest() == (
        prior_export_hash
    )

    # Kill a real export subprocess after its owned sibling stage exists but
    # before sparse output/manifest publication, then prove restart scavenges
    # only that owned stage and completes a fresh export.
    hook_dir = tmp_path / "python-hook"
    hook_dir.mkdir()
    (hook_dir / "sitecustomize.py").write_text(
        "import os, time\n"
        "from pathlib import Path\n"
        "from scipy import sparse\n"
        "_save = sparse.save_npz\n"
        "def _blocked_save(*args, **kwargs):\n"
        "    Path(os.environ['GLASSBOX_EXPORT_BARRIER']).write_text('ready')\n"
        "    while True: time.sleep(0.01)\n"
        "sparse.save_npz = _blocked_save\n",
        encoding="utf-8",
    )
    interrupted_dir = tmp_path / "interrupted-export"
    barrier = tmp_path / "export-barrier"
    child_env = os.environ.copy()
    child_env.update(env)
    child_env["PYTHONPATH"] = (
        str(hook_dir) + os.pathsep + child_env.get("PYTHONPATH", "")
    )
    child_env["GLASSBOX_EXPORT_BARRIER"] = str(barrier)
    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "from glassbox.cli.main import app; app()",
            "features",
            "export",
            "--package",
            str(package),
            "--input",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--output",
            str(interrupted_dir),
            "--chunk-rows",
            "1000",
        ],
        cwd=Path.cwd(),
        env=child_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    barrier_deadline = time.monotonic() + 60
    while (
        not barrier.exists()
        and child.poll() is None
        and time.monotonic() < barrier_deadline
    ):
        time.sleep(0.01)
    if child.poll() is None:
        child.terminate()
    child_stdout, child_stderr = child.communicate(timeout=15)
    assert barrier.exists(), child_stdout + child_stderr
    assert not interrupted_dir.exists()
    abandoned_stages = list(tmp_path.glob(".glassbox-stage-*-feature-export-*"))
    assert abandoned_stages
    recovered_export = runner.invoke(
        app,
        [
            "features",
            "export",
            "--package",
            str(package),
            "--input",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--output",
            str(interrupted_dir),
            "--chunk-rows",
            "1000",
        ],
        env=env,
    )
    assert recovered_export.exit_code == 0, recovered_export.output + str(
        recovered_export.exception
    )
    assert verify_export(interrupted_dir) == []
    assert not list(tmp_path.glob(".glassbox-stage-*-feature-export-*"))
    export_seconds = time.perf_counter() - export_started
    integrated_report_path = tmp_path / "feature-evidence-report.html"
    integrated_report = runner.invoke(
        app,
        [
            "report",
            "--experiment",
            package.parent.name,
            "--utility-comparison",
            str(utility_path),
            "--feature-export",
            str(export_dir),
            "--output",
            str(integrated_report_path),
        ],
        env=env,
    )
    assert integrated_report.exit_code == 0, integrated_report.output + str(
        integrated_report.exception
    )
    integrated_html = integrated_report_path.read_text(encoding="utf-8")
    assert "Recorded baseline versus engineered validation comparison" in (
        integrated_html
    )
    assert "Transformed-data export" in integrated_html
    assert "validation-only-猫" not in integrated_html
    assert "<img src=x onerror=alert(1)>" not in integrated_html
    assert "target_derived" in integrated_html
    final_logistic_info = logistic_outcomes[-1]["run_info"]
    experiment_workspace = package.parent
    workspace_bytes = sum(
        path.stat().st_size
        for path in experiment_workspace.rglob("*")
        if path.is_file()
    )
    measured = {
        "seed": seed,
        "dataset_fingerprint": dataset_hash,
        "partition_identity": partition_identity,
        "dataset_rows": 5000,
        "budget_gb": 2,
        "threads": 1,
        "workflow_wall_seconds": time.perf_counter() - workflow_started,
        "feature_fit_seconds": final_logistic_info["seconds"]["fit_preprocessor"],
        "feature_transform_seconds": final_logistic_info["seconds"]["transform"],
        "training_wall_seconds": logistic_outcomes[-1]["wall_seconds"],
        "candidate_peak_rss_mb": logistic_outcomes[-1]["peak_rss_bytes"] / 1024**2,
        "output_width": len(feature_state["generated_feature_names"]),
        "selected_width": len(feature_state["selected_feature_names"]),
        "fitted_state_bytes": (package / "metadata" / "feature-engineering.json")
        .stat()
        .st_size,
        "package_bytes": sum(
            path.stat().st_size for path in package.rglob("*") if path.is_file()
        ),
        "experiment_workspace_bytes": workspace_bytes,
        "training_replay_seconds": replay_seconds,
        "search_replay_seconds": search_replay_seconds,
        "utility_comparison_seconds": utility_seconds,
        "utility_metric_delta": utility_delta,
        "utility_baseline_metric": utility_result["arms"]["baseline"][
            "validation_metrics"
        ][utility_result["metric"]],
        "utility_engineered_metric": utility_result["arms"]["engineered"][
            "validation_metrics"
        ][utility_result["metric"]],
        "prediction_rows": prediction_table.num_rows,
        "contamination_cross_partition_groups": contamination_result["cross_partition"][
            "duplicate_groups"
        ],
        "export_seconds": export_seconds,
        "export_bytes": sum(
            path.stat().st_size for path in export_dir.rglob("*") if path.is_file()
        ),
        "feature_evidence_report_bytes": integrated_report_path.stat().st_size,
        "search_round_count": len(search_results["rounds"]),
        "winner": search_results["selected_candidate"],
        "metric_replay_identical": True,
        "manifest_valid": True,
    }
    print("M3_PART5_2_ADVERSARIAL_LIFECYCLE " + json.dumps(measured, sort_keys=True))

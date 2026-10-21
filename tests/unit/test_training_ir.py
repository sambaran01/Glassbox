"""Tests for the data-only IR compiled from approved execution plans."""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
from unittest.mock import Mock

import pytest

from glassbox.artifacts.plan_aware_codegen import (
    PLAN_AWARE_GENERATOR_VERSION,
    _format_generated_source,
    generate_approved_sources,
    resolve_generator,
)
from glassbox.artifacts.training_ir import compile_training_ir
from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.preprocessing.spec import ExcludedColumn, PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec, ProblemTask
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec
from glassbox.modeling.trainers import default_registry
from glassbox.plans.schema import (
    PlanDataset,
    PlanDecision,
    PlanDocument,
    approve_plan,
    plan_identity,
)


def _approved_plan() -> PlanDocument:
    config = ExperimentConfig(
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        problem=ProblemSpec(
            target="y",
            task="binary_classification",
            classes=["no", "yes"],
            positive_class="yes",
            primary_metric="roc_auc",
            metric_direction="maximize",
            n_target_rows_dropped=0,
        ),
        split=SplitSpec(seed=7),
        preprocessing=PreprocessingSpec(
            model_family="linear",
            included_columns=["x"],
            excluded_columns=[ExcludedColumn(name="leaky", reason="reviewed")],
            numeric_columns=["x"],
            boolean_columns=[],
            categorical_low_columns=[],
            categorical_high_columns=[],
            datetime_columns=[],
            gbdt_categorical_columns=[],
            target="y",
            numeric_impute_strategy="median",
            scale_numeric=True,
            log_transform_numeric=False,
            min_frequency=10,
            frequency_smoothing=1.0,
            missing_indicator_columns=[],
            nan_policy="impute_and_indicate",
            low_cardinality_max=30,
            gbdt_category_max_levels=5000,
        ),
        training_mode="IN_MEMORY",
        sample_rows=60,
        sample_seed=7,
        model=ModelSpec(name="logistic", params={"task": "binary_classification"}),
        search=SearchSpec(seed=7),
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=10),
        seed=7,
        primary_metric="roc_auc",
    )
    baseline_preprocessing = config.preprocessing.model_copy(
        update={
            "included_columns": [],
            "excluded_columns": [
                ExcludedColumn(name="x", reason="baseline"),
                ExcludedColumn(name="leaky", reason="baseline"),
            ],
            "numeric_columns": [],
            "feature_use_reason": "Dummy estimator ignores predictor feature values",
        }
    )
    baseline = config.model_copy(
        update={
            "model": ModelSpec(name="dummy", params={"task": "binary_classification"}),
            "preprocessing": baseline_preprocessing,
        }
    )
    draft = PlanDocument(
        schema_version=1,
        dataset=PlanDataset(
            reference="registered-dataset",
            fingerprint="a" * 64,
            schema_fingerprint="b" * 64,
            columns=["x", "leaky", "y"],
        ),
        configurations={"dummy": baseline, "logistic": config},
        suggested_configurations={"dummy": baseline, "logistic": config},
        decisions=[
            PlanDecision(
                decision_id="decision-1",
                ledger_run_id="run-1",
                ledger_sequence=1,
                evidence_reference="eda.column.x",
                action="include numeric feature",
                explanation="The approved profile classifies x as numeric.",
                evidence_summary={"source_dtype": "DOUBLE"},
                confidence=0.9,
                alternatives=["exclude feature"],
            )
        ],
    ).validate_consistency()
    return approve_plan(draft)


def _approved_plan_for_task(task: ProblemTask) -> PlanDocument:
    plan = _approved_plan()
    metric = (
        "mae"
        if task == "regression"
        else "roc_auc"
        if task == "binary_classification"
        else "f1_macro"
    )
    direction = "minimize" if task == "regression" else "maximize"
    classes = (
        []
        if task == "regression"
        else ["no", "yes"]
        if task == "binary_classification"
        else ["a", "b", "c"]
    )
    configurations: dict[str, ExperimentConfig] = {}
    for name, config in plan.configurations.items():
        problem = ProblemSpec(
            target="y",
            task=task,
            classes=classes,
            positive_class="yes" if task == "binary_classification" else None,
            primary_metric=metric,
            metric_direction=direction,
            n_target_rows_dropped=0,
        )
        model = config.model.model_copy(update={"params": {"task": task}})
        configurations[name] = config.model_copy(
            update={"problem": problem, "primary_metric": metric, "model": model}
        )
    draft = plan.model_copy(
        update={
            "configurations": configurations,
            "suggested_configurations": configurations,
            "approval": plan.approval.model_copy(update={"status": "pending"}),
        }
    ).validate_consistency()
    return approve_plan(draft)


def _approved_plan_for_model(
    model_name: str, task: ProblemTask = "binary_classification"
) -> PlanDocument:
    plan = _approved_plan_for_task(task)
    if model_name == "dummy":
        dummy = plan.configurations["dummy"].model_copy(
            update={
                "model": ModelSpec(
                    name="dummy",
                    params={"strategy": "prior", "task": task},
                    seed=7,
                )
            }
        )
        configurations = {**plan.configurations, "dummy": dummy}
        draft = plan.model_copy(
            update={
                "configurations": configurations,
                "suggested_configurations": configurations,
                "approval": plan.approval.model_copy(update={"status": "pending"}),
            }
        ).validate_consistency()
        return approve_plan(draft)
    trainer = default_registry().get(model_name)
    params_by_model = {
        "logistic": {
            "C": 0.75,
            "max_iter": 333,
            "task": task,
        },
        "random_forest": {
            "max_depth": 3,
            "min_samples_leaf": 1,
            "n_estimators": 11,
            "task": task,
        },
        "hist_gradient_boosting": {
            "max_iter": 11,
            "max_leaf_nodes": 5,
            "task": task,
        },
        "lightgbm": {
            "learning_rate": 0.2,
            "n_estimators": 11,
            "num_leaves": 5,
            "task": task,
            "verbosity": -1,
        },
    }
    if model_name not in params_by_model:
        raise ValueError(f"test fixture has no parameters for {model_name}")
    base = plan.configurations["logistic"]
    model = ModelSpec(name=model_name, params=params_by_model[model_name], seed=7)
    preprocessing_family = (
        trainer.family if trainer.family in {"linear", "gbdt"} else "linear"
    )
    preprocessing = base.preprocessing.model_copy(
        update={"model_family": preprocessing_family}
    )
    selected = base.model_copy(update={"model": model, "preprocessing": preprocessing})
    configurations = {**plan.configurations, model_name: selected}
    draft = plan.model_copy(
        update={
            "configurations": configurations,
            "suggested_configurations": configurations,
            "approval": plan.approval.model_copy(update={"status": "pending"}),
        }
    ).validate_consistency()
    return approve_plan(draft)


def test_ir_is_deterministic_and_preserves_approved_execution_choices() -> None:
    plan = _approved_plan()
    first = compile_training_ir(plan, "logistic")
    second = compile_training_ir(plan, "logistic")

    assert first.canonical_bytes() == second.canonical_bytes()
    assert first.identity == second.identity
    assert first.plan_identity == plan.approval.executable_hash
    assert first.approval_identity == plan.approval.approval_identity
    assert first.dataset.columns == ("x", "leaky", "y")
    assert first.target == "y"
    assert first.task == "binary_classification"
    assert [(item.name, item.reason) for item in first.approved_exclusions] == [
        ("leaky", "reviewed")
    ]
    assert first.model.name == "logistic"
    assert first.evaluation.recorded_metric_names == (
        "accuracy",
        "confusion_matrix",
        "precision",
        "recall",
        "f1",
        "roc_auc",
        "average_precision",
        "log_loss",
        "threshold",
    )
    assert "source/training.py" in first.artifact_outputs
    assert "metadata/generator.json" in first.artifact_outputs
    assert "model/model.joblib" in first.artifact_outputs
    assert "scikit-learn" in first.runtime_dependencies
    assert "experiment.ipynb" not in first.artifact_outputs
    payload = json.loads(first.canonical_json())
    assert payload["execution_config"]["problem"]["target"] == "y"


def test_ir_rejects_unapproved_or_stale_plan() -> None:
    approved = _approved_plan()
    draft = approved.model_copy(
        update={"approval": approved.approval.model_copy(update={"status": "pending"})}
    )
    with pytest.raises(ValueError, match="approval is pending"):
        compile_training_ir(draft, "logistic")

    approved = _approved_plan()
    config = approved.configurations["logistic"].model_copy(update={"seed": 99})
    stale = approved.model_copy(
        update={"configurations": {**approved.configurations, "logistic": config}}
    )
    with pytest.raises(ValueError, match="approval is stale"):
        compile_training_ir(stale, "logistic")


def test_ir_rejects_a_model_not_present_in_the_approved_plan() -> None:
    with pytest.raises(ValueError, match="not present in the approved plan"):
        compile_training_ir(_approved_plan(), "random_forest")


def test_ir_binds_review_evidence_without_changing_executable_plan_identity() -> None:
    plan = _approved_plan()
    decision = plan.decisions[0].model_copy(
        update={"explanation": "Updated recorded explanation."}
    )
    changed_evidence = plan.model_copy(update={"decisions": [decision]})

    assert plan_identity(plan) == plan_identity(changed_evidence)
    assert (
        compile_training_ir(plan, "logistic").identity
        != compile_training_ir(changed_evidence, "logistic").identity
    )


def test_ir_keeps_hostile_column_names_as_json_data() -> None:
    hostile_name = "__import__('pathlib').Path('should-not-run')"
    # The IR serializes approved identifiers as data; it never evaluates them.
    plan = _approved_plan()
    config = plan.configurations["logistic"]
    preprocessing = config.preprocessing.model_copy(
        update={
            "included_columns": [hostile_name],
            "numeric_columns": [hostile_name],
        }
    )
    modified = config.model_copy(update={"preprocessing": preprocessing})
    baseline = plan.configurations["dummy"]
    baseline_preprocessing = baseline.preprocessing.model_copy(
        update={
            "excluded_columns": [
                *baseline.preprocessing.excluded_columns,
                ExcludedColumn(name=hostile_name, reason="baseline"),
            ]
        }
    )
    modified_baseline = baseline.model_copy(
        update={"preprocessing": baseline_preprocessing}
    )
    draft = plan.model_copy(
        update={
            "dataset": plan.dataset.model_copy(
                update={"columns": [*plan.dataset.columns, hostile_name]}
            ),
            "configurations": {
                "dummy": modified_baseline,
                "logistic": modified,
            },
            "suggested_configurations": {
                "dummy": modified_baseline,
                "logistic": modified,
            },
            "approval": plan.approval.model_copy(update={"status": "pending"}),
        }
    ).validate_consistency()
    approved = approve_plan(draft)

    ir = compile_training_ir(approved, "logistic")
    decoded = json.loads(ir.canonical_json())
    assert hostile_name in decoded["preprocessing"]["included_columns"]
    assert "should-not-run" in decoded["preprocessing"]["included_columns"][0]


def test_ir_rechecks_nested_configuration_before_serializing() -> None:
    ir = compile_training_ir(_approved_plan(), "logistic")
    ir.execution_config.model.params["unexpected"] = "changed after approval"

    with pytest.raises(ValueError, match="configuration hash does not match"):
        ir.canonical_json()


@pytest.mark.parametrize(
    ("task", "expected_metrics"),
    [
        (
            "regression",
            ("mae", "mse", "rmse", "r2", "mape"),
        ),
        (
            "multiclass_classification",
            (
                "accuracy",
                "confusion_matrix",
                "f1_macro",
                "f1_weighted",
                "roc_auc_ovr",
                "log_loss",
            ),
        ),
    ],
)
def test_ir_exposes_task_appropriate_evaluation_metrics(
    task: ProblemTask, expected_metrics: tuple[str, ...]
) -> None:
    ir = compile_training_ir(_approved_plan_for_task(task), "logistic")

    assert ir.task == task
    assert ir.evaluation.recorded_metric_names == expected_metrics


def test_plan_aware_generator_consumes_ir_and_removes_unselected_models() -> None:
    ir = compile_training_ir(_approved_plan(), "logistic")
    sources, config_json, provenance = generate_approved_sources(
        ir, default_registry().get("logistic")
    )
    repeated_sources, repeated_config, repeated_provenance = generate_approved_sources(
        compile_training_ir(_approved_plan(), "logistic"),
        default_registry().get("logistic"),
    )
    source = sources["training.py"]

    ast.parse(source)
    assert source.encode("utf-8") == repeated_sources["training.py"].encode("utf-8")
    assert config_json == repeated_config
    assert provenance["training_sha256"] == repeated_provenance["training_sha256"]
    assert provenance["backend"] == PLAN_AWARE_GENERATOR_VERSION
    assert provenance["ir_identity"] == ir.identity
    assert (
        provenance["training_sha256"]
        == hashlib.sha256(source.encode("utf-8")).hexdigest()
    )
    assert 'TARGET = "y"' in source
    assert 'TASK = "binary_classification"' in source
    assert 'MODEL_PARAMS = {"task": "binary_classification"}' in source
    assert "LogisticRegression" in source
    assert "RandomForestClassifier" not in source
    assert "RandomForestRegressor" not in source
    assert "LGBMClassifier" not in source
    assert "HistGradientBoostingClassifier" not in source
    assert "DummyClassifier" not in source
    assert "average_precision" not in source
    assert "OUT_OF_CORE" not in source
    assert "train_shards" not in source
    assert "problem_task" not in {
        node.id
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    assert json.loads(config_json)["model"]["name"] == "logistic"


def test_plan_aware_formatter_failure_preserves_ruff_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "glassbox.artifacts.plan_aware_codegen.subprocess.run",
        Mock(
            return_value=subprocess.CompletedProcess(
                args=[], returncode=1, stdout="", stderr="No module named ruff"
            )
        ),
    )

    with pytest.raises(RuntimeError, match="No module named ruff"):
        _format_generated_source("value = 1\n")


@pytest.mark.parametrize("model_name", ["dummy", "logistic"])
def test_plan_aware_serialization_keeps_dummy_finally_suite_valid(
    model_name: str,
) -> None:
    ir = compile_training_ir(_approved_plan_for_model(model_name), model_name)
    sources, _, _ = generate_approved_sources(ir, default_registry().get(model_name))
    source = sources["training.py"]

    compile(source, "training.py", "exec")
    assert "finally:" in source
    assert "for attribute_name, value in transient_timing_metadata:" in source


@pytest.mark.parametrize(
    ("model_name", "expected_class", "unexpected_classes", "approved_parameter"),
    [
        ("dummy", "DummyClassifier", ["LogisticRegression", "Ridge"], None),
        ("logistic", "LogisticRegression", ["RandomForestClassifier", "Ridge"], 333),
        (
            "random_forest",
            "RandomForestClassifier",
            ["LogisticRegression", "LGBMClassifier"],
            11,
        ),
        (
            "hist_gradient_boosting",
            "HistGradientBoostingClassifier",
            ["LogisticRegression", "RandomForestClassifier"],
            11,
        ),
        ("lightgbm", "LGBMClassifier", ["LogisticRegression", "Ridge"], 11),
    ],
)
def test_plan_aware_generator_emits_only_the_approved_builtin_estimator(
    model_name: str,
    expected_class: str,
    unexpected_classes: list[str],
    approved_parameter: int | None,
) -> None:
    plan = _approved_plan_for_model(model_name)
    ir = compile_training_ir(plan, model_name)
    sources, _config_json, provenance = generate_approved_sources(
        ir, default_registry().get(model_name)
    )
    source = sources["training.py"]

    assert provenance["backend"] == PLAN_AWARE_GENERATOR_VERSION
    assert expected_class in source
    for class_name in unexpected_classes:
        assert class_name not in source
    if approved_parameter is not None:
        assert str(approved_parameter) in source
    assert "train_shards" not in source
    constants = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, (ast.Constant, ast.Dict, ast.List, ast.Tuple))
    }
    assert constants["MODEL_PARAMS"] == ir.model.model_dump(mode="json")["params"]


def test_plan_aware_generator_rejects_an_ir_mutated_after_approval() -> None:
    ir = compile_training_ir(_approved_plan(), "logistic")
    tampered = ir.model_copy(update={"target": "attacker_expression"})

    with pytest.raises(ValueError, match="target does not match"):
        generate_approved_sources(tampered, default_registry().get("logistic"))


def test_plan_aware_generator_keeps_adversarial_column_name_as_data() -> None:
    plan = _approved_plan()
    hostile = "x'\\n__import__('pathlib').Path('owned').touch()__ λ"
    base = plan.configurations["logistic"]
    preprocessing = base.preprocessing.model_copy(
        update={
            "included_columns": [hostile],
            "numeric_columns": [hostile],
        }
    )
    config = base.model_copy(update={"preprocessing": preprocessing})
    configurations = {**plan.configurations, "logistic": config}
    dataset = plan.dataset.model_copy(update={"columns": ["x", hostile, "leaky", "y"]})
    draft = plan.model_copy(
        update={
            "dataset": dataset,
            "configurations": configurations,
            "suggested_configurations": configurations,
            "approval": plan.approval.model_copy(update={"status": "pending"}),
        }
    ).validate_consistency()
    ir = compile_training_ir(approve_plan(draft), "logistic")
    sources, _config_json, _provenance = generate_approved_sources(
        ir, default_registry().get("logistic")
    )
    source = sources["training.py"]
    tree = ast.parse(source)
    assert any(
        isinstance(node, ast.Constant) and node.value == hostile
        for node in ast.walk(tree)
    )
    assert not any(
        isinstance(node, ast.Call)
        and (
            isinstance(node.func, ast.Name)
            and node.func.id == "__import__"
            or isinstance(node.func, ast.Attribute)
            and node.func.attr == "touch"
        )
        for node in ast.walk(tree)
    )
    assignments = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, (ast.Constant, ast.List, ast.Tuple, ast.Dict))
    }
    assert assignments["PREPROCESSING_CONFIGURATION"]["included_columns"] == [hostile]


@pytest.mark.slow
@pytest.mark.parametrize(
    "task",
    ["regression", "binary_classification", "multiclass_classification"],
)
def test_generated_training_executes_differentially_and_packages_exact_bytes(
    tmp_path, task: ProblemTask
) -> None:
    import sys
    from pathlib import Path

    import numpy as np
    import pandas as pd
    import pyarrow as pa
    import pyarrow.parquet as pq

    from glassbox.artifacts.generator import generate_sources
    from glassbox.artifacts.package import build_package, verify_manifest
    from glassbox.core.budget import ResourceBudget
    from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
    from glassbox.features.execution import FeatureEngineeringConfig
    from glassbox.features.specs import TransformOperation, TransformSpec
    from glassbox.orchestration.runner import run_subprocess

    random = np.random.default_rng(7801)
    feature = random.normal(size=480)
    if task == "regression":
        target = feature * 2.5 + random.normal(scale=0.25, size=len(feature))
    elif task == "binary_classification":
        target = np.where(
            feature + random.normal(scale=0.3, size=len(feature)) > 0, "yes", "no"
        )
    else:
        target = np.asarray(["a", "b", "c"])[np.digitize(feature, [-0.5, 0.5])]
    data_path = tmp_path / f"{task}.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame(
                {
                    "x": feature,
                    "leaky": random.normal(size=len(feature)),
                    "y": target,
                }
            ),
            preserve_index=False,
        ),
        data_path,
    )

    plan = _approved_plan_for_task(task)
    if task == "regression":
        feature_config = FeatureEngineeringConfig(
            transformations=TransformSpec(
                operations=[
                    TransformOperation(
                        operation_id="scale_x",
                        type="standard_scale",
                        sources=["x"],
                    )
                ],
                target="y",
            )
        )
        configurations = dict(plan.configurations)
        configurations["logistic"] = configurations["logistic"].model_copy(
            update={"feature_engineering": feature_config.model_dump(mode="json")}
        )
        plan = plan.model_copy(
            update={
                "configurations": configurations,
                "suggested_configurations": configurations,
                "approval": plan.approval.model_copy(update={"status": "pending"}),
            }
        ).validate_consistency()
    fingerprint = dataset_hash(data_path)
    schema_fingerprint = schema_hash(parquet_schema(data_path))
    configurations = {
        name: config.model_copy(
            update={"dataset_hash": fingerprint, "schema_hash": schema_fingerprint}
        )
        for name, config in plan.configurations.items()
    }
    draft = plan.model_copy(
        update={
            "dataset": plan.dataset.model_copy(
                update={
                    "fingerprint": fingerprint,
                    "schema_fingerprint": schema_fingerprint,
                    "columns": ["x", "leaky", "y"],
                }
            ),
            "configurations": configurations,
            "suggested_configurations": configurations,
            "approval": plan.approval.model_copy(update={"status": "pending"}),
        }
    ).validate_consistency()
    approved = approve_plan(draft)
    ir = compile_training_ir(approved, "logistic")
    trainer = default_registry().get("logistic")
    specialized_sources, config_json, generator_record = generate_approved_sources(
        ir, trainer
    )
    legacy_sources, legacy_config_json = generate_sources(
        ir.execution_config, ir.model, trainer
    )
    assert config_json == legacy_config_json

    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=5)
    execution_hashes: dict[str, str] = {}

    def execute_source(
        label: str, sources: dict[str, str], directory: Path
    ) -> tuple[Path, dict[str, object]]:
        source_dir = directory / "source"
        output_dir = directory / "output"
        source_dir.mkdir(parents=True)
        for name, content in sources.items():
            path = source_dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
        (source_dir / "config.json").write_text(
            config_json, encoding="utf-8", newline="\n"
        )
        command = [
            sys.executable,
            "-B",
            str(source_dir / "training.py"),
            "--data",
            str(data_path),
            "--out",
            str(output_dir),
            "--threads",
            "1",
            "--runner-hash-verified",
            "--experiment-id",
            "EXP-2026-00001",
            "--plan-identity",
            ir.plan_identity,
        ]
        before = (source_dir / "training.py").read_bytes()
        execution_hashes[label] = hashlib.sha256(before).hexdigest()
        result = run_subprocess(
            command,
            cwd=source_dir,
            env={"PYTHONDONTWRITEBYTECODE": "1"},
            timeout=budget.time_minutes * 60,
            budget=budget,
        )
        after = (source_dir / "training.py").read_bytes()
        assert after == before
        assert result.exit_code == 0, result.stderr_tail + result.stdout_tail
        metrics = json.loads((output_dir / "metrics.json").read_text(encoding="utf-8"))
        return output_dir, metrics

    legacy_output, legacy_metrics = execute_source(
        "legacy", legacy_sources, tmp_path / "legacy"
    )
    specialized_output, specialized_metrics = execute_source(
        "specialized", specialized_sources, tmp_path / "specialized"
    )
    assert legacy_metrics == specialized_metrics
    legacy_diagnostics = json.loads(
        (legacy_output / "diagnostics.json").read_text(encoding="utf-8")
    )
    specialized_diagnostics = json.loads(
        (specialized_output / "diagnostics.json").read_text(encoding="utf-8")
    )
    assert (
        legacy_diagnostics["split"]["identity"]
        == specialized_diagnostics["split"]["identity"]
    )
    assert json.loads(
        (legacy_output / "features.json").read_text(encoding="utf-8")
    ) == json.loads((specialized_output / "features.json").read_text(encoding="utf-8"))

    package = tmp_path / "package"
    package_metadata: dict[str, object] = {"generator.json": generator_record}
    if ir.feature_engineering is not None or ir.cleaning is not None:
        package_metadata["feature-engineering.json"] = json.loads(
            (specialized_output / "feature_engineering_state.json").read_text(
                encoding="utf-8"
            )
        )
    build_package(
        package,
        source_files=specialized_sources,
        config_json=config_json,
        model_dir=specialized_output / "model",
        metadata_files=package_metadata,
        comparison={},
        metrics=specialized_metrics,
        environment={"seed": ir.execution_config.seed},
        model_name=ir.model.name,
    )
    packaged_script = (package / "source" / "training.py").read_bytes()
    assert (
        packaged_script
        == (tmp_path / "specialized" / "source" / "training.py").read_bytes()
    )
    assert (
        hashlib.sha256(packaged_script).hexdigest() == execution_hashes["specialized"]
    )
    assert generator_record["training_sha256"] == execution_hashes["specialized"]
    assert verify_manifest(package) == []

    prediction_input = tmp_path / "prediction-input.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"x": np.asarray([-0.5, 0.0, 0.5], dtype=np.float64)}),
            preserve_index=False,
        ),
        prediction_input,
    )
    prediction_output = tmp_path / "prediction-output.parquet"
    prediction_script = package / "source" / "predict.py"
    prediction = run_subprocess(
        [
            sys.executable,
            "-B",
            str(prediction_script),
            "--input",
            str(prediction_input),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(prediction_output),
        ],
        cwd=package,
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=budget.time_minutes * 60,
        budget=budget,
    )
    assert prediction.exit_code == 0, prediction.stderr_tail + prediction.stdout_tail
    predictions = pq.read_table(prediction_output).to_pydict()
    assert len(predictions["prediction"]) == 3
    if task == "regression":
        assert all(np.isfinite(value) for value in predictions["prediction"])
    else:
        assert set(predictions["prediction"]) <= set(
            ir.execution_config.problem.classes
        )


@pytest.mark.parametrize(
    ("task", "expected_model", "unexpected_model"),
    [
        ("regression", "Ridge", "LogisticRegression"),
        ("multiclass_classification", "LogisticRegression", "Ridge"),
    ],
)
def test_plan_aware_generator_specializes_task_branches(
    task: ProblemTask, expected_model: str, unexpected_model: str
) -> None:
    ir = compile_training_ir(_approved_plan_for_task(task), "logistic")
    sources, _config_json, provenance = generate_approved_sources(
        ir, default_registry().get("logistic")
    )
    source = sources["training.py"]

    assert provenance["backend"] == PLAN_AWARE_GENERATOR_VERSION
    assert expected_model in source
    assert unexpected_model not in source
    if task == "regression":
        assert 'TASK = "regression"' in source
        assert "classification_diagnostics(" not in source
        assert "regression_diagnostics(" in source
    else:
        assert 'TASK = "multiclass_classification"' in source
        assert "classification_diagnostics(" in source
        assert "regression_diagnostics(" not in source


def test_plan_aware_generator_uses_explicit_legacy_for_search() -> None:
    plan = _approved_plan()
    search = SearchSpec(strategy="successive_halving", seed=7)
    configurations = {
        name: config.model_copy(update={"search": search})
        for name, config in plan.configurations.items()
    }
    draft = plan.model_copy(
        update={
            "configurations": configurations,
            "suggested_configurations": configurations,
            "approval": plan.approval.model_copy(update={"status": "pending"}),
        }
    ).validate_consistency()
    approved = approve_plan(draft)
    ir = compile_training_ir(approved, "logistic")

    selection = resolve_generator(ir, default_registry().get("logistic"))
    sources, _config_json, provenance = generate_approved_sources(
        ir, default_registry().get("logistic")
    )

    assert selection.backend == "legacy-v1"
    assert selection.reason is not None and "search coordinator" in selection.reason
    assert provenance["backend"] == "legacy-v1"
    assert sources["training.py"].startswith('"""Generated experiment entrypoint')


def test_plan_aware_generator_uses_explicit_legacy_for_out_of_core_and_plugins() -> (
    None
):
    from types import SimpleNamespace

    ir = compile_training_ir(_approved_plan(), "logistic")
    out_of_core = ir.model_copy(update={"training_mode": "OUT_OF_CORE"})
    out_of_core_selection = resolve_generator(
        out_of_core, default_registry().get("logistic")
    )
    plugin_trainer = SimpleNamespace(
        name="logistic",
        tasks=("binary_classification",),
        plugin_binding={"distribution": "example-plugin"},
    )
    plugin_selection = resolve_generator(ir, plugin_trainer)  # type: ignore[arg-type]

    assert out_of_core_selection.backend == "legacy-v1"
    assert out_of_core_selection.reason is not None
    assert "out-of-core" in out_of_core_selection.reason
    assert plugin_selection.backend == "legacy-v1"
    assert plugin_selection.reason is not None
    assert "plugins" in plugin_selection.reason

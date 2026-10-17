"""Render portable experiment source from specs and trusted project fragments."""

from __future__ import annotations

import ast
import inspect
import json
from types import ModuleType
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined

from glassbox.core import budget as resource_budget
from glassbox.engine import batches as batch_runtime
from glassbox.engine import fingerprints as hashing
from glassbox.engine import lightgbm_sequence as lightgbm_sequence_runtime
from glassbox.experiments import search_runtime
from glassbox.features import cleaning as feature_cleaning
from glassbox.features import (
    execution,
)
from glassbox.features import (
    pipeline as feature_pipeline,
)
from glassbox.features import (
    runtime as feature_runtime,
)
from glassbox.features import (
    specs as feature_specs,
)
from glassbox.ingest.formats import _sample_csv_dialect
from glassbox.modeling import diagnostics as diagnostics_runtime
from glassbox.modeling import evaluation, labels
from glassbox.modeling import incremental as incremental_runtime
from glassbox.modeling import incremental_config as incremental_config_runtime
from glassbox.modeling import lightgbm_sequence as lightgbm_sequence_training
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.preprocessing import (
    builder,
    portable,
    transformers,
)
from glassbox.modeling.preprocessing import (
    spec as preprocessing_spec,
)
from glassbox.modeling.split import (
    _group_split,
    _is_timezone_aware,
    _temporal_split,
    nested_training_sample,
    split_indices,
)
from glassbox.modeling.trainers.base import Trainer
from glassbox.provenance import runtime as execution_provenance_runtime

_ALLOWED_ROOTS = {
    "base64",
    "codecs",
    "__future__",
    "argparse",
    "collections",
    "ctypes",
    "csv",
    "diagnostics",
    "gc",
    "datetime",
    "hashlib",
    "importlib",
    "inspect",
    "io",
    "json",
    "math",
    "os",
    "pathlib",
    "platform",
    "psutil",
    "re",
    "resource",
    "shutil",
    "statistics",
    "struct",
    "subprocess",
    "sys",
    "tempfile",
    "time",
    "typing",
    "types",
    "warnings",
    "numpy",
    "pandas",
    "pyarrow",
    "sklearn",
    "lightgbm",
    "xgboost",
    "joblib",
    "preprocessing",
    "provenance_runtime",
    "out_of_core",
    "evaluation",
    "scipy",
    "pydantic",
    "glassbox",
}


def _template(name: str, context: dict[str, Any]) -> str:
    environment = Environment(
        loader=PackageLoader("glassbox.artifacts", "templates"),
        undefined=StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    rendered = environment.get_template(name).render(**context)
    return rendered.replace("\r\n", "\n").replace("\r", "\n")


def _portable_source(module: ModuleType) -> str:
    return inspect.getsource(module).replace("from __future__ import annotations\n", "")


def _portable_module_source(module: ModuleType) -> str:
    """Copy a complete module while preserving its annotation semantics."""
    return inspect.getsource(module)


def _split_source() -> str:
    return "\n\n".join(
        inspect.getsource(function)
        for function in (
            split_indices,
            _temporal_split,
            _group_split,
            _is_timezone_aware,
            nested_training_sample,
        )
    )


def _validate_source(name: str, source: str, *, allow_glassbox: bool = False) -> None:
    tree = ast.parse(source, filename=name)
    compile(tree, name, "exec")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = [alias.name.split(".", 1)[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module_name = node.module or ""
            roots = [module_name.split(".", 1)[0]]
        else:
            continue
        if "glassbox" in roots and not allow_glassbox:
            raise ValueError(f"Generated {name} imports glassbox")
        rejected = sorted(set(roots) - _ALLOWED_ROOTS)
        if rejected:
            raise ValueError(f"Generated {name} imports disallowed modules: {rejected}")


def generate_sources(
    experiment_config: ExperimentConfig,
    model_spec: ModelSpec,
    trainer: Trainer,
) -> tuple[dict[str, str], str]:
    """Render portable training, diagnostics, evaluation, and preprocessing sources.

    Dataset names, target names, paths and feature values remain JSON data. The
    estimator class is selected from the trusted trainer implementation while
    every constructor value is read from config.json at runtime.
    """
    spec = experiment_config.model_copy(update={"model": model_spec})
    config = spec.model_dump(mode="json")
    feature_engineering_enabled = (
        spec.feature_engineering is not None or spec.cleaning is not None
    )
    if spec.feature_engineering is None:
        config.pop("feature_engineering", None)
    if config.get("cleaning") is None:
        config.pop("cleaning", None)
    config["validation_threshold"] = None
    config_json = (
        json.dumps(
            config, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n"
    )
    preprocessing_context = {
        "transformer_source": _portable_source(transformers),
        "builder_helpers": "\n\n".join(
            inspect.getsource(function)
            for function in (builder._imputer, builder.build_preprocessor_from_dict)
        ),
        "loader_source": _portable_source(portable) + "\n\n" + _portable_source(labels),
        "split_source": (
            "import numpy as np\n"
            "from sklearn.model_selection import train_test_split\n\n"
        )
        + _split_source(),
    }
    preprocessing_source = _template("preprocessing.py.j2", preprocessing_context)
    evaluation_source = _template(
        "evaluation.py.j2", {"evaluation_source": _portable_source(evaluation)}
    )
    plugin_binding = getattr(trainer, "plugin_binding", None)
    fragment = trainer.render_code(model_spec)
    estimator_class = (
        "None"
        if plugin_binding is not None
        else "None"
        if model_spec.name == "xgboost"
        else "DummyRegressor"
        if model_spec.name == "dummy" and spec.problem.task == "regression"
        else "DummyClassifier"
        if model_spec.name == "dummy"
        else "Ridge"
        if model_spec.name == "logistic" and spec.problem.task == "regression"
        else "LogisticRegression"
        if model_spec.name == "logistic"
        else "RandomForestRegressor"
        if model_spec.name == "random_forest" and spec.problem.task == "regression"
        else "RandomForestClassifier"
        if model_spec.name == "random_forest"
        else "HistGradientBoostingRegressor"
        if model_spec.name == "hist_gradient_boosting"
        and spec.problem.task == "regression"
        else "HistGradientBoostingClassifier"
        if model_spec.name == "hist_gradient_boosting"
        else "SGDRegressor"
        if model_spec.name == "sgd_regressor"
        else "SGDClassifier"
        if model_spec.name == "sgd_classifier"
        else "LGBMRegressor"
        if spec.problem.task == "regression"
        else "LGBMClassifier"
    )
    imports = [line for line in fragment.imports if "early_stopping" not in line]
    if plugin_binding is not None:
        imports = ["from glassbox.plugins.runtime import build_estimator"]
    if model_spec.name == "dummy":
        imports = []
    training_source = _template(
        "training.py.j2",
        {
            "estimator_imports": "\n".join(imports),
            "estimator_class": estimator_class,
            "hashing_source": _portable_source(hashing),
            "feature_engineering_enabled": feature_engineering_enabled,
            "out_of_core_enabled": spec.training_mode == "OUT_OF_CORE",
            "plugin_enabled": plugin_binding is not None,
        },
    )
    # Correct the standalone evaluation script's config location for both its
    # work directory and its final packaged source directory.
    predict_source = _template(
        "predict.py.j2",
        {
            "feature_engineering_enabled": feature_engineering_enabled,
            "out_of_core_enabled": spec.training_mode == "OUT_OF_CORE",
            "csv_dialect_source": inspect.getsource(_sample_csv_dialect),
        },
    )
    source_files = {
        "training.py": training_source,
        "preprocessing.py": preprocessing_source,
        "evaluation.py": evaluation_source,
        "predict.py": predict_source,
        "diagnostics.py": _portable_module_source(diagnostics_runtime),
        "provenance_runtime.py": _portable_module_source(execution_provenance_runtime),
    }
    if spec.model.name == "xgboost":
        from glassbox.modeling import xgboost_external_memory as xgboost_training

        source_files.update(
            {
                "glassbox/modeling/xgboost_external_memory.py": _portable_module_source(
                    xgboost_training
                ),
            }
        )
    if spec.training_mode == "OUT_OF_CORE":
        source_files["out_of_core.py"] = _template("out_of_core.py.j2", {})
        source_files.update(
            {
                "glassbox/core/__init__.py": '"""Core runtime."""\n',
                "glassbox/core/budget.py": _portable_module_source(resource_budget),
                "glassbox/engine/__init__.py": '"""Engine runtime."""\n',
                "glassbox/engine/batches.py": _portable_module_source(batch_runtime),
                "glassbox/engine/lightgbm_sequence.py": _portable_module_source(
                    lightgbm_sequence_runtime
                ),
                "glassbox/engine/fingerprints.py": _portable_module_source(hashing),
                "glassbox/modeling/__init__.py": '"""Modeling runtime."""\n',
                "glassbox/modeling/evaluation.py": _portable_module_source(evaluation),
                "glassbox/modeling/incremental.py": _portable_module_source(
                    incremental_runtime
                ),
                "glassbox/modeling/incremental_config.py": _portable_module_source(
                    incremental_config_runtime
                ),
                "glassbox/modeling/lightgbm_sequence.py": _portable_module_source(
                    lightgbm_sequence_training
                ),
                "glassbox/modeling/preprocessing/__init__.py": (
                    '"""Preprocessing configuration runtime."""\n'
                ),
                "glassbox/modeling/preprocessing/spec.py": _portable_module_source(
                    preprocessing_spec
                ),
            }
        )
    if feature_engineering_enabled:
        source_files.update(
            {
                "glassbox/__init__.py": '"""Bundled Glassbox feature runtime."""\n',
                "glassbox/core/__init__.py": '"""Bundled core runtime."""\n',
                "glassbox/core/budget.py": _portable_module_source(resource_budget),
                "glassbox/features/__init__.py": '"""Bundled feature runtime."""\n',
                "glassbox/features/specs.py": _portable_module_source(feature_specs),
                "glassbox/features/pipeline.py": _portable_module_source(
                    feature_pipeline
                ),
                "glassbox/features/execution.py": _portable_module_source(execution),
                "glassbox/features/cleaning.py": _portable_module_source(
                    feature_cleaning
                ),
                "glassbox/features/runtime.py": _portable_module_source(
                    feature_runtime
                ),
            }
        )
    columns = [
        *experiment_config.preprocessing.included_columns,
        *[entry.name for entry in experiment_config.preprocessing.excluded_columns],
        experiment_config.problem.target,
    ]
    for filename, source in source_files.items():
        _validate_source(
            filename,
            source,
            allow_glassbox=filename.startswith("glassbox/")
            or (filename == "out_of_core.py" and spec.training_mode == "OUT_OF_CORE")
            or (
                filename in {"training.py", "predict.py"}
                and (
                    feature_engineering_enabled
                    or spec.training_mode == "OUT_OF_CORE"
                    or plugin_binding is not None
                )
            ),
        )
        for column in columns:
            if len(column) > 3 and any(char in column for char in " \n\\'\"<>"):
                if (
                    column in source
                    or repr(column) in source
                    or json.dumps(column) in source
                ):
                    raise ValueError(
                        f"Dataset column name leaked into generated {filename}"
                    )
    return source_files, config_json


def generate_search_source() -> str:
    """Generate a standalone coordinator embedding the production search kernel."""
    runtime_source = "\n\n\n".join(
        inspect.getsource(item).rstrip()
        for item in (
            search_runtime.SearchExecutionError,
            search_runtime.CandidateOutputError,
            search_runtime._rank,
            search_runtime._promote,
            search_runtime._failure_category,
            search_runtime._failure_status,
            search_runtime.run_search_rounds,
        )
    )
    source = _template(
        "search.py.j2",
        {"runtime_source": runtime_source},
    )
    _validate_source("search.py", source)
    return source

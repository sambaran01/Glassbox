"""Logistic and ridge linear trainers."""

from __future__ import annotations

from typing import Any

from sklearn.exceptions import ConvergenceWarning  # type: ignore[import-untyped]
from sklearn.linear_model import (  # type: ignore[import-untyped]
    LogisticRegression,
    Ridge,
)

from glassbox.core.budget import ResourceBudget
from glassbox.ledger.ledger import LedgerDraft
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers.base import CodeFragment, Eligibility, TrainerFamily
from glassbox.profiling.models import DatasetProfile


class LogisticTrainer:
    name = "logistic"
    tasks = ("binary_classification", "multiclass_classification", "regression")
    family: TrainerFamily = "linear"
    supports_in_memory = True
    supports_out_of_core = False
    notes = "LBFGS, max_iter=2000; linear inputs receive train-fitted robust scaling."
    convergence_warning = ConvergenceWarning

    @staticmethod
    def convergence_warning_draft(message: str) -> LedgerDraft:
        """Represent sklearn convergence output as run-result ledger data."""
        return {
            "stage": "training",
            "subject": "logistic_convergence",
            "decision": "warning=convergence",
            "reasons": [message],
            "evidence": {"warning_category": "ConvergenceWarning"},
        }

    def eligible(
        self, profile: DatasetProfile, problem: ProblemSpec, budget: ResourceBudget
    ) -> Eligibility:
        return Eligibility(
            ok=True, reasons=["In-memory linear model is supported for this task"]
        )

    def default_params(
        self, profile: DatasetProfile, budget: ResourceBudget
    ) -> dict[str, Any]:
        if profile.rows > 500_000:
            return {
                "C": 1.0,
                "max_iter": 2000,
                "solver": "lbfgs",
                "threads": budget.threads,
            }
        return {
            "C": 1.0,
            "max_iter": 2000,
            "solver": "lbfgs",
            "threads": budget.threads,
        }

    def estimate_memory_bytes(self, spec: ModelSpec, rows: int) -> int:
        features = int(spec.params.get("input_features", 50))
        # Process-tree measurements on 100K-2M row artifacts calibrate the
        # generated float32 matrix and LBFGS workspace at 10 bytes per
        # row-feature, plus the 320 MiB imported-process baseline. The current
        # sklearn build retains float32 coefficients; this allowance covers
        # solver temporaries rather than assuming a persistent float64 copy.
        return int(rows * features * 10 + 320 * 1024**2)

    def build_estimator(self, model_spec: ModelSpec) -> LogisticRegression | Ridge:
        params = dict(model_spec.params)
        params.pop("task", None)
        params.pop("threads", None)
        params.pop("input_features", None)
        params.pop("dataset_rows", None)
        task = str(model_spec.params.get("task", "binary_classification"))
        if task == "regression":
            params.pop("solver", None)
            params.pop("max_iter", None)
            return Ridge(
                **{
                    key: value
                    for key, value in params.items()
                    if key in {"alpha", "fit_intercept"}
                }
            )
        params.setdefault("solver", "lbfgs")
        params.setdefault("max_iter", 2000)
        return LogisticRegression(random_state=model_spec.seed, **params)

    def render_code(self, model_spec: ModelSpec) -> CodeFragment:
        task = str(model_spec.params.get("task", "binary_classification"))
        estimator = "Ridge" if task == "regression" else "LogisticRegression"
        params = dict(model_spec.params)
        params.pop("task", None)
        params.pop("threads", None)
        params.pop("input_features", None)
        params.pop("dataset_rows", None)
        if task == "regression":
            params = {
                key: value
                for key, value in params.items()
                if key in {"alpha", "fit_intercept"}
            }
            params.pop("max_iter", None)
            params.pop("solver", None)
            imports = ["from sklearn.linear_model import Ridge"]
        else:
            params.setdefault("solver", "lbfgs")
            params.setdefault("max_iter", 2000)
            params["random_state"] = model_spec.seed
            imports = ["from sklearn.linear_model import LogisticRegression"]
        return CodeFragment(
            imports=imports,
            constructor=f"{estimator}(**{params!r})",
            fit_call="model.fit(X_train, y_train)",
        )

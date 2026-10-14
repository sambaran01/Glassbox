"""M1 trainer implementations and registry."""

from glassbox.modeling.trainers.base import CodeFragment, Eligibility, Trainer
from glassbox.modeling.trainers.dummy import DummyTrainer
from glassbox.modeling.trainers.hist_gradient_boosting import (
    HistGradientBoostingTrainer,
)
from glassbox.modeling.trainers.lightgbm import LightGBMTrainer
from glassbox.modeling.trainers.logistic import LogisticTrainer
from glassbox.modeling.trainers.random_forest import RandomForestTrainer
from glassbox.modeling.trainers.registry import TrainerRegistry, default_registry
from glassbox.modeling.trainers.sgd import SGDClassifierTrainer, SGDRegressorTrainer
from glassbox.modeling.trainers.xgboost_external_memory import (
    XGBoostExternalMemoryTrainer,
)

__all__ = [
    "CodeFragment",
    "DummyTrainer",
    "Eligibility",
    "LightGBMTrainer",
    "HistGradientBoostingTrainer",
    "LogisticTrainer",
    "RandomForestTrainer",
    "SGDClassifierTrainer",
    "SGDRegressorTrainer",
    "XGBoostExternalMemoryTrainer",
    "Trainer",
    "TrainerRegistry",
    "default_registry",
]

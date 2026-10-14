"""Explicit trainer registry with no process-global instances."""

from __future__ import annotations

from typing import cast

from glassbox.core.errors import InvalidConfigError
from glassbox.modeling.trainers.base import Trainer
from glassbox.modeling.trainers.dummy import DummyTrainer
from glassbox.modeling.trainers.hist_gradient_boosting import (
    HistGradientBoostingTrainer,
)
from glassbox.modeling.trainers.lightgbm import LightGBMTrainer
from glassbox.modeling.trainers.logistic import LogisticTrainer
from glassbox.modeling.trainers.random_forest import RandomForestTrainer
from glassbox.modeling.trainers.sgd import SGDClassifierTrainer, SGDRegressorTrainer
from glassbox.modeling.trainers.xgboost_external_memory import (
    XGBoostExternalMemoryTrainer,
)


class TrainerRegistry:
    def __init__(self) -> None:
        self._trainers: dict[str, Trainer] = {}

    def register(self, trainer: Trainer) -> None:
        if trainer.name in self._trainers:
            raise InvalidConfigError(f"Trainer {trainer.name!r} is already registered")
        self._trainers[trainer.name] = trainer

    def get(self, name: str) -> Trainer:
        try:
            return self._trainers[name]
        except KeyError as exc:
            raise InvalidConfigError(f"Unknown trainer {name!r}") from exc

    def list_trainers(self) -> list[Trainer]:
        return [self._trainers[key] for key in sorted(self._trainers)]


def default_registry() -> TrainerRegistry:
    registry = TrainerRegistry()
    for trainer in (
        DummyTrainer(),
        LogisticTrainer(),
        LightGBMTrainer(),
        RandomForestTrainer(),
        HistGradientBoostingTrainer(),
        SGDClassifierTrainer(),
        SGDRegressorTrainer(),
        XGBoostExternalMemoryTrainer(),
    ):
        registry.register(cast(Trainer, trainer))
    return registry

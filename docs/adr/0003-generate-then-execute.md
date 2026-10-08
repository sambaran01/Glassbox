# ADR-0003: Generated `training.py` is the executed experiment

- Status: Accepted
- Date: 2026-10-08

## Context

Generated code can drift from what actually trained the model.

## Decision

Generate `training.py` (and companions) from `ExperimentConfig` via templates, validate with `ast.parse` and `ruff format`, then execute that file in a subprocess to produce the model and metrics.

## Alternatives considered

- Train in-process and generate code afterwards: risk of divergence.

## Consequences

The artifact reproduces the experiment by construction; subprocess execution gives isolation and resource limits; templates need careful testing, with a CI round-trip test.

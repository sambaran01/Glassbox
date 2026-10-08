# ADR-0006: `venv` and `requirements.txt` for dependencies

- Status: Accepted
- Date: 2026-10-08

## Context

The project owner prefers the standard library `venv` and plain `requirements.txt` files over additional package managers.

## Decision

Use `python -m venv .venv`, `requirements.txt` (runtime), `requirements-dev.txt` (tooling), optional extras files, and a minimal `pyproject.toml` for package metadata and tool configuration. Pin exact versions after M0.

## Alternatives considered

- uv, poetry, conda: faster or richer, but not needed for this project.

## Consequences

Simple and widely understood; no built-in lockfile resolution (mitigated by pinned requirements and `pip freeze`); dependencies must not be duplicated in `pyproject.toml`.

# ADR-0013: Additive leakage and failure evidence contracts

- Status: Accepted
- Date: 2026-10-17

## Context

The M2 EDA leakage analyzer produces review-only sampled evidence. The M3
predictor overlap audit and M6 training diagnostics are separate, useful
capabilities, but neither is a complete leakage workflow or a queryable model
failure lab. Plan-aware code generation is being migrated incrementally.

## Decision

Introduce strict version-1 contracts for leakage findings, scan limits, and
partition-scoped diagnostic provenance. Findings have content-derived stable
IDs, separate severity and evidence status, and explicit verification scope.
Sampled or metadata-only evidence cannot claim confirmed leakage. Diagnostic
coverage distinguishes exact partition results from deterministic samples.

The contracts are additive. Existing EDA reports, plan identities, generated
training source, package manifest v1, and historical diagnostics remain valid.
Later scanning and failure analysis run as allowlisted durable worker jobs;
HTTP handlers only submit jobs or read verified artifacts. The implementation
must work with both legacy-v1 and plan-aware-v2 generated training sources.

## Alternatives considered

- Extend the existing EDA `Finding` in place: its three severity values and
  generic evidence object would break historical reports or obscure proof
  status.
- Replace diagnostics schema version 1: historical packages and UI readers
  would need migration. Additive versioned components preserve compatibility.

## Consequences

Stage L2 extends verification scope with `execution_record` for structural
pipeline facts and adds a finding cap. The scanner keeps all execution
read-only. It consumes caller-supplied split assignments and executed-pipeline
facts; their provenance must be authenticated by L3 before publication.

L1 provides contracts only. It detects no new leakage and persists no new
failure artifacts. Subsequent stages must implement bounded execution,
manifest verification, ledger and plan revision integration, and UI behavior
before either feature can be called complete.

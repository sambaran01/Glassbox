# ADR-0010: Entry-point trainer and analyzer plugins

- Status: Accepted
- Date: 2026-10-15

## Context

Glassbox has per-caller trainer and analyzer contracts, approval-bound
configuration, generated training, and resource admission. Extensions should
reuse those seams while avoiding eager import of third-party Python during
ordinary CLI startup.

## Decision

Discover plugins with Python entry-point groups `glassbox.trainers` and
`glassbox.analyzers`. Metadata listing reads installed entry-point/distribution
metadata only. Explicit inspection, validation, planning for a selected
trainer, execution, and analyzer selection may import only the selected plugin.
An imported plugin is trusted installed code, not a sandboxed extension.

Trainer selection is bridged into the existing `TrainerRegistry`. Its
plugin identity and JSON-validated configuration are included in the frozen
model configuration and therefore the existing plan approval identity. The
generated training script invokes a stable runtime adapter; it does not embed
plugin source. This first adapter supports in-memory sklearn-style estimators
only. Plugin out-of-core execution and plugin search fail closed until they
have explicit generated implementations. Analyzer plugins use the existing
`Analyzer`/`Estimate`/`AnalysisResult` scheduler and namespaced result IDs.

## Consequences

The built-in registries remain authoritative for built-ins, with collision
rejection for third-party IDs. Approved plugin identity changes invalidate
plan validation and package reproduction. Python entry-point import and
joblib deserialization execute code; resource-monitored subprocesses do not
provide a security sandbox. API version 1 is intentionally narrow; unsupported
capabilities are rejected rather than approximated.

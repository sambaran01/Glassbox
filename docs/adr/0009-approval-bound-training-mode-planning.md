# ADR-0009: Approval-bound resource-aware training mode planning

- Status: Accepted
- Date: 2026-10-15

## Context

Glassbox has in-memory and out-of-core trainers with different task,
preprocessing, memory, and scratch-disk constraints. Choosing a mode only during
execution would make the approved plan ambiguous, while treating planning-time
host availability as a reservation would overstate resource guarantees.

## Decision

Planning accepts `auto`, `in_memory`, or `out_of_core`. It consults the
registered trainer's declared capabilities, existing mode-specific estimators,
the configured budget, and snapshots of available host memory and scratch disk.
With `auto`, it prefers in-memory when that mode is compatible and admitted;
otherwise it selects a compatible admitted out-of-core path. Explicit requests
are either admitted as requested or rejected. The plan stores both the request
and concrete resolution, the estimate inputs, alternatives, assumptions, and a
canonical decision identity. This evidence participates in approval identity.

Generated execution receives only the concrete approved mode. Runtime resource
checks may reject that mode if conditions have changed, but execution cannot
replan or fall back to another mode. Older plans with no mode decision retain
their original configuration and canonical identity.

## Alternatives considered

- Resolve mode at runtime: rejected because the executed behavior could differ
  from what the user approved.
- Prefer out-of-core whenever it is available: rejected because in-memory is
  simpler and remains the default when both choices fit.
- Treat planning snapshots as resource reservations: rejected because host
  memory and disk availability can change before execution.

## Consequences

The planner can explain its choice and bind it to generated execution without
adding another trainer or orchestration path. Estimates and host snapshots are
planning evidence, not hard memory guarantees or reservations. New mode plans
fail closed when no compatible mode is admitted. Existing plans remain
backward-compatible. Native LightGBM/XGBoost allocations, Linux/POSIX behavior,
out-of-core search, and the 2M-row M4 criterion remain outstanding.

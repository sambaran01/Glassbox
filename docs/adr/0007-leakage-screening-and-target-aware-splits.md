# ADR-0007: Review-only leakage screening and constrained splits

- Status: Accepted
- Date: 2026-10-13

## Context

M2 requires explainable leakage warnings and reproducible time- or entity-aware
partitions without compromising the existing generated-training and one-use
test lockbox contract.

## Decision

- Leakage screening is a bounded EDA analyzer with three review-only tiers:
  semantic/configured metadata signals, train-partition association statistics,
  and a capped set of single-feature models fit on train and scored on validation.
  No tier automatically removes a feature. Explicit exclusions continue through
  the existing preprocessing override and are frozen into experiment configs.
- `SplitSpec` owns the split strategy and its timestamp/group column names.
  The shared split implementation is embedded into generated preprocessing
  source; generated training and final evaluation use the same row filtering,
  split settings, and data columns. A deterministic partition digest is stored
  in run metadata.
- Temporal partitions are chronological, keep equal timestamps together, reject
  null/invalid or mixed aware/naive values, normalize aware values to UTC, and
  interpret an optional gap as an embargo before each later partition.
- Group partitions assign complete groups deterministically and approximate the
  requested row fractions. They reject null IDs and fewer than three groups;
  class stratification is not guaranteed.
- A combined temporal-plus-group strategy is rejected. Without a bounded and
  reviewed optimization method, the two constraints can conflict; neither
  constraint may be weakened silently.

## Consequences

Leakage conclusions remain advisory pending temporal semantics and domain review.
The bounded probe does not use test rows. Temporal gaps can omit rows and the
omitted count is recorded. Temporal/group exact scale behavior remains deferred
to cloud benchmarks.

# ADR-0008: Explicit XGBoost external-memory training

- Status: Accepted
- Date: 2026-10-14

## Context

M4 needs an XGBoost CPU trainer that consumes Glassbox's verified shard-backed
`BatchSource` while retaining the approval and generated-script boundaries.
XGBoost APIs differ by version, and use of an iterator does not guarantee that
native quantile pages or histogram workspaces stay within a configured RAM
budget.

## Decision

The optional XGBoost backend is pinned and verified against XGBoost 3.1.1. It
uses the public `xgboost.DataIter` reset/next protocol and constructs
`xgboost.ExtMemQuantileDMatrix` for the training partition with CPU `hist`
training only. Each generated experiment uses an isolated temporary cache
directory below its run scratch directory. The cache is sampled for actual
bytes and removed when the matrix/training scope ends. It is never reused
across experiments. Validation is transformed and predicted in bounded batches
using the frozen train-fitted numeric/boolean preprocessor; exact validation
scores are retained only after resource preflight.

Plan selection is explicit (`--model xgboost --out-of-core`) and approval binds
the trainer settings, supported model parameters, seed, thread count, and
resource limits. Generated training performs matrix construction, fitting and
validation. Packages contain a UBJ model, fitted JSON preprocessing state,
generated runtime source, versioned dependencies, and file hashes. There is no
in-memory fallback, out-of-core search, GPU, custom objective, multiclass, or
unsupported preprocessing path.

The native Dataset, quantile, histogram, and library allocations are not hard
bounded by the Python batch size. Admission uses conservative estimates and
scratch free-space checks; the existing watchdog and process-tree measurement
remain authoritative runtime protections. Small local measurements do not
establish large-scale reliability or satisfy the M4 2M-row exit criterion.

## Alternatives considered

- A regular `DMatrix` or `QuantileDMatrix` from concatenated batches was
  rejected because it materializes the full training matrix and would not be
  external-memory execution.
- A custom cache manager was rejected because XGBoost owns its external-memory
  page format and `DataIter` cache lifecycle.
- Automatic trainer substitution and planner mode selection were rejected;
  the user explicitly approves XGBoost and out-of-core mode.

## Consequences

Installing the base Glassbox package does not install XGBoost. Users who select
this backend install the optional, API-verified dependency from
`requirements-extras.txt`. Other XGBoost versions are not yet verified. CPU
training, disk-cache use, exact validation buffers, and native-memory estimates
are recorded in execution evidence. Linux/POSIX and large-scale behavior
remain unverified.

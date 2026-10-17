# Decision Ledger

The ledger is an append-only record of automatic choices and explicit user
overrides. Its package is independent of persistence: `glassbox.ledger` defines
the entry model, `LedgerStore` protocol, in-memory store, query operations and
renderers. Persistence is implemented in `glassbox.orchestration.metadata` and
can use SQLite for local workflows or PostgreSQL in the service deployment.
Both backends use the same SQLAlchemy metadata-store operations and migrations;
orchestration bridges ingestion reports to the ledger. Ingest does not import
orchestration.

L3-B leakage reviews use this same `ledger_entries` table. A verified scan job
ID is the review `run_id`; each user decision appends a new `leakage_review`
entry for the stable finding ID. Evidence includes the scan manifest digest,
detector/version, evidence status, observed measurements, selected predictors,
reason, and base/proposed plan identities. The versioned decision index stores
the Ledger `(run_id, seq)` reference and idempotency key in the same metadata
transaction. A later dismissal, acknowledgement, expectation, or exclusion
adds another entry; no earlier review is overwritten. The existing plan
approval command records its own Ledger event and links it from the approved
plan. Follow the decision's proposed plan path to see that later approval.

## Entry schema

```text
run_id, seq, stage, subject, decision, reasons, evidence, confidence,
alternatives, overridable, overrides, actor, reason_for_override, timestamp
```

`seq` starts at 1 independently for each run. The display id is derived as
`D-0001`, `D-0002`, and so on; it is not a separately stored identifier.
Reasons must be non-empty, evidence must be JSON serializable, confidence is
in `[0, 1]`, and timestamps are timezone-aware UTC.

## Overrides

An override appends a new entry with `overrides` pointing at the sequence it
replaces. It records the actor and reason. The original entry is never modified
or removed. `query()` hides superseded entries by default; pass
`include_superseded=True` to view the complete history. `effective()` returns the
latest decision for each `(stage, subject)` pair.

## Persistence schema

The `ledger_entries` table stores one row per decision and has a unique
`(run_id, seq)` constraint plus an index on `(run_id, stage, subject)`. JSON
arrays and evidence are stored in JSON text columns. Both database backends
allocate the next sequence within a write transaction. PostgreSQL uses row
locks for project and ledger sequence concurrency; SQLite uses its serialized
write transaction. Project selection, leakage decision index, proposed
revision head, and Ledger entry share the same transaction in either backend.

## Leakage review decisions

L3-B and L3-C use existing `LedgerRecord` rows for leakage review. Each event
references the verified scan/finding identity, detector and evidence,
recommended action, user decision, optional reason, selected feature columns,
and resulting plan identity when an exclusion creates a revision. The
`ledger_run_id` is the scan ID and its sequence is stable within that run. The
versioned `LeakageDecisionRecord` provides bounded project lookup and
idempotency; it does not replace or rewrite Ledger history.

The four decisions retain distinct meaning: `exclude_features` records an
explicit predictor choice and links to a pending plan revision; `dismiss`,
`acknowledge`, and `expected` record review without changing a plan. A later
decision appends another Ledger event. Approval uses the existing plan
approval event and the immutable proposed plan's approval identity. The
project workspace links each decision back to its finding and scan evidence.

### L3-D PostgreSQL/browser acceptance

The live `hour.csv` workflow recorded the confirmed mathematical finding
`cnt = casual + registered` from scan
`2b736965c27a4ada84c8478bf291b565`, with artifact-manifest SHA-256
`c70b7416995b5cb2026919d5641e8dc9b880354a53aa7c8371e974128b668e2b`. The
reviewer explicitly selected `casual` and `registered`; Decision ID
`3c0a1c7c838accf3bf50df084300cb0630eb311e49ad9d7d19eed13cb2e89a77` references
that scan and finding and the resulting pending revision. The normal approval
job later recorded the revision's approved state without rewriting this
decision event. Mathematical status remains separate from prediction-time
availability, which the reviewer must assess.

The post-H2 browser revalidation exercised the same workflow with project and
decision metadata in PostgreSQL as well as the PostgreSQL job queue. Its
decision and Ledger entry remained after page refresh. The run used a fresh
isolated schema; no persistent user records were migrated or rewritten. The
original Compose plan file remained unchanged. The exact new scan, finding,
decision and artifact identities are recorded in the
[leakage engine acceptance record](leakage-engine.md).

## Usage

```python
ledger.record(
    stage="ingestion",
    subject="csv_type_inference",
    decision="inferred_types",
    reasons=["DuckDB inferred types from the sample"],
    evidence={"fallback": False},
)
ledger.override(seq=1, new_decision="varchar", reason="Keep source values")
ledger.query(stage="ingestion", subject="csv_type_inference")
```

Markdown and HTML fragment renderers are available. The HTML renderer escapes
all data-derived text before emitting it.

The profiler writes one `column_classification` entry per column and batches
those appends. Dataset-level profiling entries capture duplicate counts,
high-missingness findings, and columns that failed an analysis. User role
overrides are appended as new entries that override the corresponding system
classification; the original classification remains in history.

M1 modeling uses `problem_detection` entries for the selected task, metric,
class balance and dropped target rows; `split` records the resolved strategy,
sizes, seed and fallback reason. The `preprocessing` stage records one entry for
each column's inclusion or exclusion and a dataset-level warning that leakage
detection has not run (plus configured suspect-name warnings). `glassbox plan`
creates a fresh run, so cached profiling never reuses old classification or
planning ledger decisions.

M1 part 5 adds `model_selection` entries for eligible/rejected trainer choices,
validation rankings, final selection, and a warning when the best validation
score does not beat the dummy baseline. `training_mode` entries record estimated
peak versus budget allowance, requested and selected train rows, and sampling
method. Logistic convergence warnings are represented as run-result ledger data.

M1 part 5 adds `model_selection` entries for eligible/rejected trainer choices,
validation rankings, final selection, and a warning when the best validation
score does not beat the dummy baseline. `training_mode` entries record estimated
peak versus budget allowance, requested and selected train rows, and sampling
method. Logistic convergence warnings are represented as run-result ledger data.
## M1 final-stage entries

Experiment orchestration appends `experiment` entries for lifecycle and skipped
models, `model_selection` entries for validation rankings and selection,
`training` warning entries for convergence or failed runs, and `artifact`
entries when the final package is written. Test metrics are added only after
the selected model's one-time final evaluation.

Ingestion additionally records the effective null-token list, each per-column
VARCHAR fallback with inferred type, offending value and conversion reason,
and any last-resort whole-file fallback as a warning with DuckDB's error text.
When footer auto-detection removes a trailing summary record, the
`trailing_summary_rows` entry records its source line, escaped preview, populated
field count, fill ratio, confidence 0.9 and the alternative `keep as data`.
Lenient malformed-row handling records the skipped count and up to twenty
line-numbered escaped examples. Re-ingest source-cache hits are ledgered as
`already registered (source hash match)`.

Target problem-detection entries use non-null labels only. Empty or whitespace
labels are counted with null targets, and `dropped_target_rows` records the
exact total removed from supervised data. Rare-class errors name every class
and count and include the suggested `glassbox derive ... --where` filter.

Dataset derivation writes stage `derivation` entries for the typed filter spec,
rows before/after, dropped columns (first 20 plus total), and expanded glob
patterns, including no-match warnings. Plan/run glob and exclusion-file choices
expand into the same user override entries used by explicit `--exclude` flags.

M2 EDA adds `analysis_planning` entries for the chosen mode, estimated seconds
and peak memory, query count, selected columns, caps and skipped columns.
`eda_findings` contains one entry per finding, with severity in the decision and
evidence and an investigation recommendation. Re-running a cached analysis
still writes planning and finding entries for its new run.

Target-aware leakage screening also checks a bounded set of numeric feature
pairs for near-exact sums and differences that reproduce a regression target.
The analyzer uses at most 200 pairs and reports a candidate only when at least
25% of sampled rows have finite values and at least 99.5% of those rows match
within the recorded numeric tolerance. This is a review signal, not proof of
causality or leakage: the finding is written to the Decision Ledger with the
expression, sample counts, match fraction, and a required-user-approval flag.
Feature eligibility is unchanged until the user explicitly excludes features
and acknowledges review in the normal plan workflow.

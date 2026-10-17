# Leakage & Shortcuts and Model Failure Lab: staged design

## Existing capabilities

- Target-aware EDA offers review-only semantic, association, bounded probe,
  and sampled arithmetic findings. It does not silently exclude features.
- A separate audit compares predictor rows across caller-supplied fixed
  partitions; it does not read test labels or assert record identity.
- Plans bind dataset/schema identities and exclusions; approval is immutable.
- The generated training script is the executed path. Version-1 diagnostics
  include bounded train/validation/test evidence and native importance where
  available, packaged under the existing SHA-256 manifest.
- The persistent queue, worker, API, and React workspace already exist.

## Gaps and artifact changes

L2 now provides the read-only Parquet scanner and versioned result/coverage
models documented in [the scanner guide](leakage-engine.md). It does not
publish an artifact or connect to the queue, API, Ledger, or plan revision
workflow. Those remain L3. The original design below describes the intended
L3 artifact boundary.

L2 will verify arithmetic candidates with a complete bounded pass before
calling them confirmed, add structured proxy, identifier, temporal, duplicate,
and pipeline checks, and report skipped coverage. A separate leakage scan
artifact will contain versioned findings plus dataset/schema/target/split
identity, detector coverage, limits, and a manifest checksum. It will not
rewrite EDA bundles or old packages.

F1 will extend generated evaluation outputs with actual prediction-derived
summaries and a bounded Parquet prediction index. Each component will name
experiment, model, split, partition, metric, coverage, and SHA-256. Optional
components will be absent when unsupported. The existing `diagnostics.json`
reader continues to accept historical schema version 1.

## Execution and resource boundaries

Heavy scans and diagnostics run in the existing worker under admission,
watchdog, cancellation, and retry-safe staging. Candidate rejection uses
deterministic samples; exact claims require full verification. The initial
contract caps scans at 30 columns, 200 pairs, 20,000 sample rows, two full
verification passes, 100,000 duplicate rows, 512 MiB estimated memory,
300 seconds, and 2 GiB temporary disk by default. The prediction index is
capped at 20,000 rows, server responses at 100 rows, and automatic slice
search at 200 candidates of depth two with at least 30 rows. Worker code must
report any unmet limit as partial coverage. These are admission defaults,
not measured 2M-row performance claims.

## API and UI integration

Use existing project/dataset and training-job identities. A scan submission
returns a durable job ID; reads return only artifacts bound to that project
and verified by manifest. Decision requests record actor and reason, append
Ledger entries, and create a pending plan revision; approval remains a
separate existing gate. Failure reads use typed filters, stable opaque row
references, bounded pagination, and allowlisted sort fields over a Parquet
index. No arbitrary expressions or paths enter SQL or artifact resolution.

Add **Leakage & Shortcuts** to the project workflow after target-aware EDA,
with status, evidence scope, coverage, and review actions. Add **Model Failure
Lab** to a successful run, scoped to a named partition and verified package.
The current diagnostics UI remains available for historical packages.

## Test strategy and stage gates

L1 tests contract identity, proof scope, limits, and partition coverage. L2
requires detector unit and fault tests plus Bike Sharing full-row evidence.
L3-A now uses the existing queue and worker subprocess for registered-dataset
scans and publishes checksum-verified, job-scoped artifacts. No authenticated
row assignment or executed-pipeline facts are supplied yet, so those checks
remain unsupported. L3-B adds verified, append-only review decisions and
pending plan revisions with a project revision head; see ADR-0014 and the
scanner guide. L3-C API/UI and L3-D browser acceptance remain open. F1/F2 require
classification and regression fixtures, parity against recorded metrics,
calibration and slice tests, artifact verification, and index pagination.
F3 requires responsive browser tests at 375, 768, 1280, and 1536 px. Stage V
requires real end-to-end runs and measured 1M/2M performance. Each stage is
reported separately; L1 is not feature completion.

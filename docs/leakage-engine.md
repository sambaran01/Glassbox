# Stage L2 leakage scanner

`glassbox.leakage.scan.scan_leakage` is an analysis-only Python API. It reads a
registered Parquet file, validates the supplied schema and logical dataset
fingerprints, and returns a versioned `LeakageScanResult`. It does not write a
plan, Ledger entry, package, or dataset file. L3-A adds a durable job wrapper
and immutable scan artifact; review, approval, API, and UI integration remain
separate checkpoints.

## L3-A durable execution and artifact boundary

The existing worker accepts the `leakage_scan` job kind. Its validated payload
binds project, registered dataset and schema fingerprints, target, task,
predictor exclusions, optional plan identity, and scanner limits. It carries no
HTTP-supplied file path. The worker resolves the project's registered Parquet
version from metadata, checks the bound plan if supplied, and runs the scanner
in its watched subprocess. The same registration checks run again in the child.
The existing queue handles leasing, retries, cancellation, and restart recovery.
The subprocess reports real validation, scanning, and publication stages; the
worker watchdog supplies a hard process deadline beyond the scanner's own
cooperative deadline.

Successful jobs publish `scan.json`, `provenance.json`, and `manifest.json` under
the job ID in the Glassbox home `leakage` directory. A sibling staging directory
is renamed into place only after all files and SHA-256 entries are written.
`verify_scan_artifact` checks file layout, checksums, L1/L2 result validation,
project and dataset binding, and the manifest digest stored in the completed
job result when supplied. Retries return an existing verified artifact with
the same request identity; conflicting or tampered artifacts are rejected.
At-least-once execution may still leave an unpublished staging directory after
a hard crash. Such a directory is never exposed as a completed scan.

No row-level split assignment or authenticated executed-pipeline record was
found in the existing persisted metadata. This wrapper passes neither to L2:
cross-partition contamination and pipeline checks report unsupported, even if
a plan contains a split seed or preprocessing configuration. It does not
reconstruct partitions, infer execution compliance, or alter a plan. The L3-B
decision and plan workflow, L3-C endpoints and workspace, and L3-D real
PostgreSQL/browser acceptance are pending.

```python
from pathlib import Path

from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.leakage.scan import scan_leakage

path = Path("registered-data.parquet")
result = scan_leakage(
    path,
    target="outcome",
    task="regression",
    dataset_fingerprint=dataset_hash(path),
    schema_fingerprint=schema_hash(parquet_schema(path)),
)
```

Pass `PartitionAssignment(split_identity=..., labels=...)` only for a split
already persisted by the caller. The labels must follow original Parquet row
order. Optional `strategy="temporal"` plus `timestamp_column` enables a full
chronology check; `entity_column` enables exact cross-partition entity overlap.
`PipelineEvidence` accepts facts from an executed legacy-v1 or plan-aware-v2
run, but the caller must authenticate that record. No split is regenerated.
`excluded_predictors` removes only explicitly named predictors from active
analysis; it never changes the approved plan.

## Detector coverage and interpretation

| Detector | Evidence | Boundary |
|---|---|---|
| Target arithmetic identity | Copy, affine, addition, subtraction, multiplication, division screened on deterministic spaced rows, then checked on a full projected Parquet pass | A confirmed finding proves numeric agreement on eligible rows under the recorded tolerance. It does not prove prediction-time unavailability. Values beyond exact float64 integer range make the check incomplete. |
| Cross-partition contamination | Canonical byte equality after SHA-256 grouping in bounded SQLite temporary storage | Reports full selected-row, feature-vector, conflicting-label, and designated entity overlap separately. Repeated values do not prove common real-world record identity. Requires caller-supplied split. |
| Suspicious proxy | Training-sample Pearson correlation for regression or supported-category purity for classification | Advisory association only; high correlation is never proof. High-cardinality classification columns are skipped. |
| Identifier shortcut | Near-unique values plus sequential order, identifier-style name, or string type | Requires domain review. Uniqueness alone does not establish leakage. |
| Temporal availability | Timestamp type or name heuristic | Requires domain review; names do not establish the prediction moment. |
| Temporal split | Full scan of parsed date/timestamp ranges for a supplied temporal split | Reports observed chronological overlap, without claiming all temporal leakage mechanisms were examined. |
| Pipeline audit | Explicit caller-supplied executed-pipeline facts | Flags target inclusion, non-train fitting, holdout feature selection, or pre-split oversampling as suspected until L3 authenticates the record. |

Each detector has a status: passed, findings, skipped, unsupported, incomplete,
or failed. `result.clean` is false whenever any detector did not pass. The
scanner catches detector failures by type and does not return a false clean
result. The dataset fingerprint pass is separately admitted before analysis;
wide schemas that exceed the conservative memory estimate return incomplete
coverage with `fingerprint_verified=false`.

Default limits: 30 active columns, 200 arithmetic pairs, 20,000 sample rows,
two allowed full verification passes, 100,000 duplicate-audit rows, 100
findings, 512 MiB estimated memory, 300 seconds, and 2 GiB temporary disk.
The arithmetic detector uses at most one projected verification pass. The
duplicate audit is omitted above its row cap; it never retains an unbounded
2M-row hash set. Time checks occur between Arrow batches. The logical
fingerprint pass and SQLite index creation can overrun the deadline, so L3
must run this API under the existing worker watchdog for a hard process limit.
The memory estimate is admission screening, not an OS-enforced cap.

## Real Bike Sharing acceptance

The local source was `C:\Users\Lenovo\Desktop\datas\bike\hour.csv`.
Arrow converted it to temporary Parquet without changing the CSV or any
registered dataset. Target `cnt` had 17,379 rows. The scanner discovered
`cnt = casual + registered` generically and verified 17,379 eligible/matching
rows, zero mismatches, and zero maximum deviation. The temporary Parquet
logical fingerprint was
`fa73e160d459e116c56b77ec41446ce6cbc34323a84ee3407fc29ea3d1fff56b`;
schema fingerprint was
`0d76ecfbc5e1e0ba7a8eb00ef713ba9c688f4f8d3708335afde3e7d6615557fd`.
The finding ID was
`c8df936c7946d01c9d105e876e213e93c328824aa05ae91b5b83bd1c51663695`.
It is **confirmed mathematical reconstruction**, with prediction-time
availability explicitly left for domain review. A second scan with `casual`
and `registered` excluded produced no active target-identity finding.
No plan or historical artifact changed. The source CSV fingerprint is distinct
from the temporary Parquet logical fingerprint.

## Measured synthetic throughput

`python -m benchmarks.leakage_scan --rows N` writes a temporary three-column
Parquet file and samples process RSS every 50 ms. The measurements below are
local Windows/Python 3.12 runs; scan time includes two logical fingerprint
calls in the benchmark harness and excludes temporary data generation.

| Rows | Runtime | Sampled peak RSS | Parquet bytes | Candidate pairs | Confirmed identities |
|---:|---:|---:|---:|---:|---:|
| 100,000 | 0.226 s | 205,979,648 | 1,199,084 | 1 | 1 |
| 1,000,000 | 1.099 s | 205,725,696 | 12,005,245 | 1 | 1 |
| 2,000,000 | 2.130 s | 204,062,720 | 24,012,834 | 1 | 1 |

These measure a narrow numeric fixture, without a supplied split. Duplicate
and pipeline coverage were unsupported in that run; this is not a claim that
all detectors finish on arbitrary 2M-row, wide, or high-cardinality datasets.

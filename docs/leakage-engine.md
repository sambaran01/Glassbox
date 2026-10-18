# Stage L2 leakage scanner

`glassbox.leakage.scan.scan_leakage` is an analysis-only Python API. It reads a
registered Parquet file, validates the supplied schema and logical dataset
fingerprints, and returns a versioned `LeakageScanResult`. It does not write a
plan, Ledger entry, package, or dataset file. L3-A adds durable job execution
and immutable scan artifacts. L3-B adds verified review decisions and
immutable proposed revisions. L3-C exposes those services through
project-scoped API routes and the React workspace. Local L3-D browser and
service acceptance has passed, including a current-code PostgreSQL-metadata
workflow. The H3-D integration now accepts authenticated split and pipeline
evidence from a selected successful training job. Historical runs and scans
without a selected verified training job still report those checks as
unsupported. Wide split-bound 2M-row coverage is not established, and hosted
acceptance is pending; see the hardening results below.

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

At the L3-A checkpoint, no row-level split assignment or authenticated
executed-pipeline record was available in persisted metadata. The L3-D
integration described below adds an opt-in binding to a selected successful
training job. A scan without that verified run still passes neither evidence
type to L2: cross-partition contamination and pipeline checks report
unsupported, even if a plan contains a split seed or preprocessing
configuration. No partition is reconstructed and no execution compliance is
inferred from configuration.

## L3-B verified decisions and corrective plans

`record_leakage_decision` in `glassbox.orchestration.leakage_decisions` takes a
typed `LeakageDecisionRequest`, the existing `JobQueue`, metadata store, and
Glassbox home. A request names a completed scan job, finding ID, exact plan ID
and executable identity, project, decision, optional reason and selected
columns, and a project-scoped idempotency key. The service reads the finding
only from a checksum-verified L3-A artifact. It requires the scan's completed
job result manifest digest, the plan binding, registered dataset/target/task,
matching detector coverage, and the exact active predictor set. A fabricated
finding or changed plan is rejected. A scan may have unsupported or incomplete
checks while an individually verified finding is reviewable; review does not
change the scan's coverage or claim that the dataset is clean.

The four decisions are `exclude_features`, `dismiss`, `acknowledge`, and
`expected`. The latter three append user Ledger entries and leave the plan
untouched. Exclusion requires an explicit subset of the finding's active
predictors, creates a validated pending plan copy, and records every actual
executable field change in a structured diff. If a dependent cleaning or
feature operation becomes invalid, plan validation rejects the revision.
Non-dummy candidates must retain at least one predictor. No model or split
setting is silently changed.

The selected metadata adapter atomically advances the project leakage-plan
head and inserts the versioned decision and its existing Ledger entry. Local
workflows default to SQLite; service deployments can use PostgreSQL through
`GLASSBOX_JOB_BACKEND=postgresql` and `GLASSBOX_DATABASE_URL`, sharing the
existing job database. A staged plan file is renamed into place before commit;
rollback removes a file
created by that attempt. A hard crash may leave an unreferenced complete plan
file; an identical retry adopts it only if its entire validated content
matches. A repeated project/idempotency key with identical request returns
the original decision; changed payload is rejected. Different concurrent
exclusions against one head cannot both succeed. Plan revisions are never
auto-approved or trained. The existing `plan-approve` command writes the
approval Ledger event and hash binding; canonical IR compilation still rejects
the pending revision.

The existing `ProjectPlanHead` is also the explicit selected-plan pointer.
L3-C lists compatible successful generated plans and project-owned correction
revisions, validates dataset/schema/target/task/identity, and selects only on
an explicit request with expected-current-identity compare-and-swap. Historical
projects remain unselected until a user chooses a plan. Scan submission binds
that exact identity, and the worker checks that the project selection has not
changed before execution.

Local backend acceptance registered the real `hour.csv` as a temporary Parquet
version in an isolated project, ran the L3-A worker, and verified the same
logical dataset fingerprint
`fa73e160d459e116c56b77ec41446ce6cbc34323a84ee3407fc29ea3d1fff56b`.
The arithmetic finding ID was
`c8df936c7946d01c9d105e876e213e93c328824aa05ae91b5b83bd1c51663695`:
17,379 eligible and matching rows. The test excluded `casual` and
`registered`, retained `hr`, proved the original approved plan bytes unchanged,
then approved the new plan with the existing CLI and compiled canonical IR.
No training or corrected model metrics were produced. This was an isolated
backend acceptance, not the existing project's historical plan or the L3-C UI.

## L3-C project workspace and API

The workspace is available at `/projects/{project_id}/leakage`; the existing
project workspace links to it. It lists compatible plans and shows the exact
selected revision, dataset identity, target/task, approval state, latest job,
summary counts, finding evidence, and detector coverage. A plan must be
explicitly selected before scan submission. Scan jobs use the existing durable
queue, progress snapshots, SSE endpoint, registered dataset resolver, and
L3-A artifact publisher.

Project-scoped routes are listed in `docs/api.md`. Findings, coverage, and
provenance are returned only after the job succeeds and the server verifies
the manifest and artifact checksums. Results are stably ordered and bounded.
An individually verified finding may be reviewed while unrelated detectors
are incomplete or unsupported; the coverage limitation stays visible and does
not become a clean-dataset claim. A scan without authenticated split identity
explains that partition contamination could not be established.

Feature exclusion has a non-persisting preview route. It verifies the scan,
finding, current selected plan, and active predictor set, then returns the
actual validated executable plan diff. The user selects each active column
explicitly and confirms. The decision appends the existing Decision Ledger
event and creates a new pending revision. Dismissal, acknowledgement, and
expected-relationship decisions append history without changing a plan. The
approval action queues the existing `plan_approval` job; it never trains.

This checkpoint uses the existing `ProjectPlanHead`; no second plan registry
was introduced. H2 made the PostgreSQL metadata backend use the same metadata
store implementation and migrations as SQLite. Browser requests contain no
dataset path, plan file path, or finding evidence trusted by the server.
Existing trusted-local deployment assumptions remain in force. Importing
existing SQLite metadata into PostgreSQL is explicit and dry-run by default;
see [Storage and Metadata](storage-and-metadata.md).

L3-C verification covers the API-to-worker correction path, PostgreSQL
metadata, React component tests, typecheck, lint and production build. H1
reproduced the seven initial Python-suite failures by category. The three
generated-script failures shared a runtime configuration identity defect:
package construction reserialized the winner configuration and restored
non-normalized null sections that source generation had omitted. The package
now uses the exact normalized `config.json` emitted for the executed source;
regression tests compare generated/executed/packaged/replayed source hashes,
runtime configuration, approved-plan and canonical IR identities. The four
LightGBM out-of-core failures were safe admission rejections (estimated
1.275 GB required, less than host-available memory), not training regressions.
The production guard remains unchanged; resource-dependent lifecycle tests
preflight measured host headroom and deterministic rejection coverage remains.
The four LightGBM parameter cases were invoked individually after the fix:
`test_approved_lightgbm_sequence_plan_runs_generated_training_and_prediction`
for binary classification and regression, and
`test_approved_ooc_search_runs_generated_trials_and_replays` for LightGBM
binary classification and regression. They were skipped by their explicit
prerequisite because this host exposed about 1.392 GB while the test requires
about 1.812 GB including its additional runner reserve. No native LightGBM
training result is claimed. The focused generated-script regression
`tests/unit/test_plan_aware_run.py::test_approved_cli_run_executes_and_packages_the_ir_generated_script`
passed and checks the generated/executed/package hashes and configurations,
approved-plan identity and canonical plan evidence. The initial three
generated-config failure node IDs were not retained in the original aggregate
pytest output; their shared root cause was isolated by this focused reproducer.

The latest full Python suite, run with the PostgreSQL integration URL enabled,
completed with **682 passed, 8 skipped, 2 warnings in 1,302.37 seconds**.
The benchmark temp-file race fix made after that run was covered by a focused
regression test and by a repeat of the benchmark matrix. Ruff, format, strict
mypy and `git diff --check` were also run on the final source changes. Pytest's
reported skip count is preserved without inferring unrecorded skip reasons.

H3 did not find authenticated exact historical row assignments or an
independent run-to-artifact provenance anchor. Cross-partition checks therefore
remain unsupported for integrated historical scans. Pipeline checks likewise
remain unsupported: approved settings and self-reported runtime metadata do
not prove execution. Standalone caller-supplied pipeline facts with no reported
violation now yield incomplete, not passed, coverage unless authenticated.

### H3 provenance audit

Current experiment packages include the approved split strategy and seed,
dataset and schema fingerprints, split/partition identity digests, row counts,
and generated-run diagnostics. The generated program computes exact partition
indices during execution, but the normal package stores only the resulting
identity digest and counts, not the original-row membership vector. Out-of-core
shard manifests additionally record a digest of selected row indices and a
fixed source-row order; they still do not retain the assignment itself. A seed
and row counts cannot authenticate a historical partition after row filtering,
ordering, dependency, or fallback changes. The leakage job therefore does not
reconstruct a historical split and keeps cross-partition contamination
unsupported unless a caller supplies independently verified assignments.

Runtime packages include checksummed `run_info.json`, diagnostics and generated
source. Their package manifest detects content changes relative to itself but
is not a publisher signature. The experiment metadata record does not currently
pin the package-manifest digest or authenticated runtime events to a project
scan request. Approved plan configuration and self-reported runtime facts are
not treated as proof of executed fit boundaries. Integrated pipeline audit
remains unsupported; caller-supplied violations remain suspected evidence.
Persisting exact split membership and a trusted run-to-artifact anchor are
future provenance work, not established by a split seed or plan setting.
When standalone callers supply `PipelineEvidence`, violations remain suspected
and a no-violation result has `incomplete` coverage until the record is
independently authenticated. Integrated jobs still supply no such evidence and
report pipeline auditing as unsupported.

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
`PipelineEvidence` accepts caller-supplied facts from an executed legacy-v1 or
plan-aware-v2 run. The scanner cannot authenticate those facts by itself; an
integrated scan must keep pipeline coverage unsupported until it can validate
the runtime record against a trusted run identity. No split is regenerated.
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
| Pipeline audit | Caller-supplied execution facts; integrated jobs currently have no trusted runtime-record binding | A violation from an unverified record is only suspected; no verified clean result is claimed without authenticated execution provenance. |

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

### L3-D repeat benchmark (2026-10-17)

Repeated the narrow synthetic Parquet measurements on the L3-C implementation.
The harness samples its own process RSS every 50 ms and records additional
temporary files created under the benchmark's temporary directory, excluding
the generated source Parquet. Dataset generation is outside the scan timer.

| Rows | Scan seconds | Sampled peak RSS | Source Parquet bytes | Extra temporary disk peak | Candidate pairs | Confirmed findings |
|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | 0.228 | 203,390,976 B | 1,199,084 | 0 B | 1 | 1 |
| 1,000,000 | 1.333 | 205,258,752 B | 12,005,245 | 0 B | 1 | 1 |
| 2,000,000 | 2.526 | 203,386,880 B | 24,012,834 | 0 B | 1 | 1 |

This is still a three-column numeric fixture with one candidate pair and no
persisted split. Cross-partition contamination and pipeline auditing reported
unsupported; the result does not establish full detector coverage on wide,
high-cardinality, or split-bound 2M-row data. The real 17,379-row, 17-column
Bike Sharing scan completed in the durable worker in 4.035 s with sampled peak
RSS 265.324 MB. Its artifact directory contained a 295-byte manifest,
941-byte provenance file, and 4,087-byte scan file. Those worker measurements
are separate from the narrow synthetic benchmark.

### PostgreSQL queue and browser acceptance (2026-10-17)

The actual `hour.csv` source (1,156,736 bytes; upload SHA-256
`e03de4ee4ef4dc376ac6e04bf829673c6269e8eba5c60fa121640fa2f829504f`) was
uploaded through `POST /api/v1/datasets/upload` and ingested by the durable
worker. Registered identity: dataset fingerprint
`fa73e160d459e116c56b77ec41446ce6cbc34323a84ee3407fc29ea3d1fff56b`, schema
fingerprint `0d76ecfbc5e1e0ba7a8eb00ef713ba9c688f4f8d3708335afde3e7d6615557fd`,
17,379 rows, 17 columns, 153,556-byte stored Parquet. The plan was explicitly
selected in the workspace before scanning.

The verified scan job `2b736965c27a4ada84c8478bf291b565` emitted finding
`c8df936c7946d01c9d105e876e213e93c328824aa05ae91b5b83bd1c51663695`:
`cnt = casual + registered`, 17,379 eligible, 17,379 matching, zero
mismatching, maximum deviation 0.0. Artifact manifest, `scan.json`, and
`provenance.json` checksums and sizes were independently recomputed and
matched. Manifest SHA-256 was
`c70b7416995b5cb2026919d5641e8dc9b880354a53aa7c8371e974128b668e2b`.
The scan reported 2 passed checks and 2 unsupported checks, so the UI correctly
showed incomplete coverage. The cross-partition check lacked an authenticated
persisted split; pipeline auditing lacked authenticated executed-pipeline
facts. `dteday` remained a domain-review temporal finding.

Through the browser, the reviewer selected `casual` and `registered`, previewed
the plan diff, submitted the exclusion, and approved the new revision through
the existing `plan_approval` job. The Decision Ledger decision was
`3c0a1c7c838accf3bf50df084300cb0630eb311e49ad9d7d19eed13cb2e89a77`; the
approved revision identity was
`cf6e6ec46108a85133aa7cb42c411f591df080dbca9b19332492d36d2a777c38`. The
original approved plan remained byte-for-byte equivalent: SHA-256 before and
after the browser workflow was
`b5bc020e79e089aa252349b07fb6fe854bebb02c3e543f7a0ac5f9c114bbd070`, and its
identity stayed `a380c047220c6763a8bc3853dc05346a2d884217351f4277c830af6aa9649295`.
No training job was started and no model metric is claimed.

Earlier L3-D browser acceptance ran against the Compose API, web app,
PostgreSQL job queue and separate worker, while its metadata still used SQLite.
The follow-up current-code browser acceptance ran the React production build
and FastAPI/worker against a fresh isolated schema in the Compose PostgreSQL
server. A lightweight static proxy served the current frontend build; the
Compose web/API images themselves were not restarted or replaced. It uploaded
and scanned the registered real `hour.csv`, verified the artifact, created a
correction, approved it, refreshed the workspace, and re-read PostgreSQL
Ledger/project state. Its scan job was `611075977fb24661adc0213e89a6899e`,
finding `c8df936c7946d01c9d105e876e213e93c328824aa05ae91b5b83bd1c51663695`,
decision `f48314c622a8ca3925956ff95d93f3cb4390ea7d6d4fbc2f3d370a26829a56bc`,
and proposed revision `f48314c622a8ca3925956ff95d93f3cb`. The target identity
matched 17,379/17,379 eligible rows with 0 mismatches and maximum deviation
0.0. Two checks remained unsupported (historical split contamination and
authenticated pipeline audit); coverage was shown incomplete in the UI.

Independent artifact verification matched manifest SHA-256
`0f3a5c00bce8d0091f3bae2fee29fe29aaa92adf4c469f13d7f9687c99f06d56`,
`scan.json` SHA-256
`c6d32c863e0b19b667c9c46a9c9a613a1735abec8f562206866beb33be8c9ac2`, and
`provenance.json` SHA-256
`de162990fe1bd4db2362ad1affa56a0275583e516d729221ac7380bb1366b899`.
The original approved Compose plan file still hashes to
`b5bc020e79e089aa252349b07fb6fe854bebb02c3e543f7a0ac5f9c114bbd070`.
No training ran and no model metric is claimed.

Playwright tested viewport widths 375, 768, 1280 and 1536; document width
matched viewport width at each size, and browser error collection was empty.
Screenshots are saved at
`.audit_tmp/l3d_h2_pg_01/screenshots-pg-final/leakage-{375,768,1280,1536}.png`.
Frontend tests passed (48), with typecheck, lint and production build passing;
the build emitted its advisory that the main JS chunk is 520 KB (over the
500 KB guidance threshold). The full Python run included PostgreSQL
integration tests.

An isolated disposable PostgreSQL 16 server was restarted without touching the
existing Compose container or volumes. Project/dataset metadata and one Ledger
event persisted; a running job and lease persisted, then an expired lease was
recovered and retried to `SUCCEEDED` on attempt 2. The existing Compose
PostgreSQL service remained healthy. This verifies local restart behavior for
the exercised metadata/queue path, not every worker-kill, approval-race or
power-loss scenario.

### Wide mixed-schema benchmark (2026-10-17)

The new `benchmarks/leakage_realistic.py` harness generated a deterministic
20-column mixed Parquet fixture (14 numeric columns plus categorical,
high-cardinality, timestamp and target fields). A fixed 2 GiB coordinator
admission budget was used; scanner defaults were not increased. Dataset
generation is excluded from scan runtime. RSS and temporary disk are sampled
while the run is active. The 100K split labels are synthetic benchmark
assignments, not authenticated training provenance.

| Rows / split evidence | Dataset fingerprint | Input bytes | Result bytes | Candidate pairs | Admission / runtime | Sampled peak RSS | Sampled temporary disk | Coverage notes |
|---|---|---:|---:|---:|---|---:|---:|---|
| 100K / synthetic partition labels | `897035b38afd78bba75976086b26735278420e810a2b11688c0228991794f417` | 2,292,992 | 7,681 | 91 | passed / 12.011 s | 256,913,408 B | 176,898,968 B | Arithmetic and duplicate checks scanned 100K; synthetic entity overlap found; temporal split passed; pipeline unsupported |
| 1M / no split | `6a310e78c241f2de24c1c1860c5879c38b8f9298aae55249d0b4c9accb9f104a` | 22,907,931 | 7,181 | 91 | passed / 2.292 s | 268,349,440 B | 918 B | Arithmetic scanned 1M; duplicate and pipeline unsupported |
| 2M / no split | `d7177ff326b800c69e010dd4e592ed7e0136f60cda7771be58716c3c6a9ff584` | 45,802,851 | 7,184 | 91 | passed / 4.017 s | 258,863,104 B | 919 B | Arithmetic scanned 2M; duplicate and pipeline unsupported |

These are synthetic wide-schema measurements, not 2M-row full detector
coverage: split-bound contamination ran only on the 100K case, and the 1M/2M
cases had no persisted split. The benchmark temp-file sampler tolerates spill
files being removed between directory enumeration and `stat`; this fixed a
measurement-harness race and does not change scanner behavior.

### H3-D verified training provenance integration (2026-10-18)

The project workspace can list successful training jobs bound to the exact
selected plan and registered dataset. It verifies the durable job result's
package-manifest checksum, package manifest, dataset/schema identity, plan
identity, generated/executed script hashes, split artifact, and pipeline event
stream before offering a run for a leakage scan. Scan requests contain only
the training job ID; worker code resolves the package through the existing
durable queue and rejects missing, failed, mismatched, tampered, or
out-of-home references. No run is required for a pre-training scan.

For a selected run, assignment codes are checksum- and content-verified, then
read through an mmap-backed sequence against the same registered Parquet
version. The existing contamination detector therefore compares physical row
ordinals, not feature hashes as row identities. Pipeline events are supplied
through a separate internal verified-evidence adapter. Paired preprocessing
and model-fit events on a non-training partition produce confirmed execution
findings; unknown or incomplete boundaries remain incomplete. The scan summary
records the training job, run, package manifest hash, split identity and event
stream checksum. The workspace coverage panel displays that provenance or an
explicit unsupported state.

The durable training-to-scan integration was exercised with a 120-row
synthetic dataset in both SQLite and PostgreSQL. A real generated training job
emitted the assignment and event artifacts; the later durable leakage job
verified the package reference, consumed mmap-backed assignments, found
cross-partition duplicate feature vectors with conflicting labels, and passed
the train-only pipeline audit. The PostgreSQL case passed against an isolated
schema on the local Compose PostgreSQL service. This validates the capture,
verification, and scanner-consumption path for that supported in-memory
classification case; it is not evidence for 2M-row split-bound performance.

The current-source Playwright workflow also passed against the rebuilt Compose
API, worker, web app, and PostgreSQL metadata backend. The real Bike Sharing
scan confirmed `cnt = casual + registered` on 17,379/17,379 eligible rows,
with zero mismatches and zero maximum deviation. The workflow persisted the
feature exclusion decision, approved the proposed revision through the
existing approval path, preserved the original plan, and verified Ledger and
approval state after refresh. The browser scan intentionally had no training
run selected, so cross-partition and execution checks remained visibly
unsupported. Screenshots were captured at 375, 768, 1280, and 1536 pixels.

The full Python suite passed **692 tests, with 25 skipped and 2 warnings, in
1,248.02 seconds**. Ruff, formatting, strict mypy on affected modules, frontend
tests/typecheck/lint/build, the focused PostgreSQL provenance integration,
and `git diff --check` passed. The 25 skips include environment-, platform-,
and resource-gated cases; four LightGBM out-of-core variants were not run on
this host because their measured admission prerequisite was unavailable. No
resource guard was weakened.

`python -m benchmarks.provenance_capture --rows 100000 1000000 2000000`
measured the split-assignment mapping, atomic artifact write, artifact
verification, checksum, and three-event write primitives. The 2M-row compact
assignment artifact was 2,000,016 bytes; its measured process-tree peak was
63.28 MiB and the complete subprocess took 0.94 seconds. This isolates
provenance artifact work; it does **not** measure a paired model-training
runtime delta or establish full 2M-row scanner coverage. The wide 2M scan
benchmark remains no-split evidence only.

H3-D scanner integration and local browser acceptance are implemented and
verified at these scopes. H3-E1 has since executed clean and deliberately
leaky generated runs through durable training and leakage-scan jobs in SQLite
and isolated PostgreSQL. The clean pipeline audit passed; the leaky run
produced a verified `fit_outside_training_partition` finding for its actual
`train,validation` fit. Training-overhead measurement, additional
corruption/recovery acceptance, full regression/browser revalidation,
fold-specific CV assignments, and hosted CI remain open. Runtime events are
tied to the controlled Glassbox worker and exact source/package hashes, but
are not independent host attestation and do not inspect arbitrary third-party
estimator internals. Historical packages remain unchanged and unsupported
when they lack original evidence.

The Compose API initially observed an empty PostgreSQL metadata store while
the preserved shared Glassbox home contained prior SQLite metadata. The
documented rollback-only migration dry run reported no conflicts; the explicit
transactional import copied 51 datasets, 51 dataset versions, 358 runs, 7,163
Ledger entries, 66 experiments, 132 experiment runs, 54 ingest-source rows,
5 projects, 4 plan heads, and 4 leakage decisions. The SQLite file remained
intact. This local import was required for the current-source browser workflow;
it is not performed automatically at application startup.

After the browser workflow, the Compose PostgreSQL container was restarted.
The API returned ready on the PostgreSQL queue and all seven project rows
(including the preserved Bike Sharing seed project and the browser-created
acceptance projects) remained queryable.

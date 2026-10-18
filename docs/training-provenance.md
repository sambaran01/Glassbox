# Training execution provenance

## Current execution order

Glassbox has two generated execution routes. They both use the generated
`training.py` as the training executable; out-of-core mode also bundles and
executes its generated `out_of_core.py` runtime.

| Route | Row filtering and partitioning | Fitting and model execution |
|---|---|---|
| In-memory | Generated `training.py` verifies the registered Parquet identity, drops rows with invalid targets, computes train/validation/test indices, then chooses any bounded train sample. | Training rows are loaded; optional cleaning is fitted on train; feature operations and the ordinary preprocessor are fitted on train; train is transformed and the estimator is fitted. Validation is transformed/predicted after fitting. Test remains a later lockbox evaluation. |
| Out-of-core | `run_experiment` computes the eligible-row split, resolves source row indices, and writes verified ordered train/validation shards (and test shards when the lockbox is opened). | Generated `out_of_core.py` validates shard manifests and fits incremental preprocessing from the train source. The estimator consumes train batches and validates on the validation source. |
| Historical replay | Uses the exact packaged script and supplied dataset, then follows the package's historical generator/runtime behavior. | Historical packages have no authenticated split assignments or fit events unless those artifacts were captured at original execution. No provenance is reconstructed later. |

Plan-aware-v2 is selected for the validated in-memory subset. Compatibility,
plugin, search, and out-of-core cases use the legacy-v1 generated path. These
labels identify generator/code paths; they do not imply different approval or
training semantics.

## Row identity and trust

The row identity scheme is the zero-based physical row ordinal of the immutable
registered Parquet dataset, bound to its dataset fingerprint and schema
fingerprint. Ingestion's registered Parquet row order is authoritative; row
values are not used as identities, so duplicate records remain distinct. The
compact assignment artifact uses one byte per source row and can be memory
mapped. Target-filtered and temporal-gap rows are represented explicitly.

The provenance manifest is not its own trust anchor. A controlled training
worker verifies the exact generated script around subprocess execution, checks
the resulting package, and stores the package-manifest checksum in the durable
job result. A later scanner must match the successful job ID and checksum,
dataset, plan, source script, split artifact, and event stream before treating
the claims as verified execution. A self-consistent package without that
durable reference is only integrity-checked metadata.

Trust levels are:

- **Verified execution:** controlled runner, durable job, exact package and
  execution artifacts all agree.
- **Verified configuration:** approved plan/IR identities are valid, but there
  is no evidence that the configured fit operations executed as intended.
- **Historical metadata:** recorded historical facts lack the above trust
  anchor.
- **Unsupported:** evidence is absent, incomplete, mismatched, or belongs to an
  unsupported execution route.

H3 implementation status is recorded in `STATE.md`; this contract alone does
not make old or new runs verified.

## Split capture status

New generated in-memory executions write `split-assignments.bin` and
`split-provenance.json` from the exact target-filtered row ordinals and split
indices used by the generated script. Before packaging, the coordinator
recomputes the canonical split identity and expected assignment bytes from its
own split object and rejects a mismatch. Out-of-core assignments are written
from that same coordinator split after final test evaluation; the worker's
verified shard manifests bind the train/validation membership used by the
generated out-of-core executable. The package manifest covers both files, and
the successful worker job result stores the package-manifest SHA-256 and job
identity. Assignment access can be memory-mapped and does not materialize a
row-sized list of strings.

This checkpoint covers the generated in-memory/sampled path and supported
out-of-core training modes. Existing historical packages were not modified.
H3-D connects these artifacts to leakage scans only when the caller selects a
successful durable training job for the exact selected plan and registered
dataset. Historical packages and runs without the controlled job reference
remain unsupported.

## Pipeline event capture

The generated `training.py` creates a sequence-numbered JSONL event stream
after checking the exact executing script hash against the controlled runner's
binding. In-memory events are emitted at the split, cleaning fit, feature
pipeline or grouped preprocessor fit, train/validation transform, model fit,
and validation evaluation call sites. Out-of-core callbacks are emitted
inside the incremental preprocessing and model training functions, where the
actual `fit(train_source)` and estimator fit occur. Validation evaluation is
recorded after the generated out-of-core call returns. A started fit without a
matching completion remains incomplete evidence.

Before packaging, the coordinator validates every event's schema, sequence,
run/job, dataset, plan, canonical IR, and generated/executed script bindings.
It writes `metadata/execution-provenance.json` with the event-file checksum,
size and count. The existing package manifest covers that manifest, the event
stream and split assignments. The worker verifies the full package and the
provenance bindings against the approved plan and dataset before marking the
durable training job successful; the job result then retains the package
manifest checksum as the external reference.

These events report operation-group fit boundaries. The in-memory
`ColumnTransformer` is recorded as a group around Glassbox's bounded group-fit
routine; feature engineering and cleaning are separate operation groups. The
out-of-core preprocessor and model are separate events. This is runtime
evidence tied to the controlled source and durable job, not an independent
hardware attestation. Checksums establish that the bytes match the trusted job
reference; they do not establish truth without that controlled execution
boundary.

## Leakage scan consumption

The project API lists successful training jobs that use the exact selected
plan and whose package, external package-manifest checksum, dataset/schema,
script, split assignment, and event stream all verify. A scan may optionally
bind one of those job IDs. The worker resolves the job from the existing queue;
the request cannot supply a filesystem path or row assignments. The scan child
repeats the verification before opening the assignment artifact.

Assignment labels are exposed as an mmap-backed sequence; the scanner does not
materialize a row-sized Python list. The L2 contamination detector consumes
the physical-row assignment sequence against the exact registered Parquet
version. It reports incomplete coverage if row counts or resource limits do
not permit a complete comparison. Temporal and entity split context is passed
only when the single-model plan configuration agrees with the authenticated
split strategy. A missing or ambiguous plan context is not reconstructed.

The pipeline auditor receives a distinct internal verified-evidence adapter,
not the caller-supplied `PipelineEvidence` contract. It checks event bindings,
split-before-fit ordering, paired fit/model start and completion events,
the model-to-plan predictor binding, training-only fit partitions, and
evaluation ordering. Proven non-training fits produce confirmed execution
findings. Missing, unmatched, or unbound events produce incomplete coverage.
The audit is limited to operation boundaries recorded by the generated
Glassbox runtime; it does not inspect arbitrary third-party estimator internals
or independently attest the host process.

Scans without a selected training job continue as pre-training scans. Their
partition contamination and executed-pipeline checks remain unsupported. A
verified finding from a selected run does not imply that every detector
completed; the scan retains each detector's own coverage state.

The version-1 assignment format describes the outer train/validation/test
partition only. It does not yet persist per-fold cross-validation membership;
training modes whose effective fit membership cannot be represented by this
outer assignment must remain unsupported for fold-specific contamination
claims.

## H3-D verification scope (2026-10-18)

A real generated training job and a subsequent durable leakage job were run on
a deterministic 120-row synthetic classification dataset. The scanner
consumed the verified assignment artifact and reported cross-partition
duplicate feature vectors with conflicting labels. Its pipeline audit passed
for the captured train-only fit events. This path passed once through SQLite
and once against an isolated schema on the local PostgreSQL Compose service.
The integration validates actual capture and consumption for this supported
in-memory route; it does not establish large-data training overhead.

The real Bike Sharing browser acceptance ran without selecting a training
execution. It confirmed the target arithmetic identity and correctly kept
partition contamination and executed-pipeline coverage unsupported. A
training run is optional for pre-training scans; unsupported checks must not
be read as passed.

The event verifier has adversarial tests for tampering, missing or unpaired
fit events, mismatched run/dataset/plan bindings, and unknown partitions. The
generated clean path fits preprocessing on training rows. H3-E additionally
executes a test-only generated script variant that fits on the actual training
and validation frames; its runtime event records both partitions and is
verified through the durable package and scan artifacts.

The 100K/1M/2M provenance primitive benchmark measures assignment mapping,
atomic write, verification, checksum, and a bounded event write in isolation.
At 2M rows it used a 2,000,016-byte assignment file, peaked at 63.28 MiB RSS,
and took 0.94 seconds including subprocess startup. It is not a paired
training-on/training-off comparison. Total training-runtime overhead remains
unquantified. The provenance benchmark is reproducible with:

```powershell
python -m benchmarks.provenance_capture --rows 100000 1000000 2000000
```

The complete Python suite on 2026-10-18 passed 692 tests, skipped 25, and
reported 2 warnings in 1,248.02 seconds. Four LightGBM out-of-core variants
remained gated by the host memory prerequisite. Hosted CI and fold-specific
CV assignment evidence remain outstanding.

## H3-E checkpoint (2026-10-18)

A test-only generated-source hook now defines the H3-E deliberate-leak case.
It changes the generated Logistic preprocessing fit call to load the actual
validation rows and fit the preprocessing pipeline on the concatenated train
and validation frames. The matching runtime events identify both its input and
fit partitions as `train,validation`. The hook is
only injected into the dedicated integration test worker, updates the exact
generated-source hash before execution, and marks the package's generator
record with `test_only_instrumentation`. Normal production training has no
switch for this behavior. The clean and deliberate-leak generated training to
scan acceptance passed against SQLite and against an isolated schema in the
running PostgreSQL service. Both used the same 120-row fixture, approved plan,
and dataset fingerprint. Clean scans passed the verified pipeline audit; the
deliberate-leak scans emitted a confirmed `fit_outside_training_partition`
finding from the verified `glassbox.column_transformer` event, with no passed
pipeline status.

The artifact bindings were checked end to end. The SQLite leaky run used
training job `cf6a5258884749258592c98c20040c65`, script SHA-256
`e8f41a9bdfa5a0013cd4ed20021e37c6f1f62121c0c6bd9451f996ba195dcc34`, event
artifact SHA-256
`89be476933c00247c593732e5031995f0d135d5e4cf0138a12900f65caba6a86`, and scan
job `526a1a880c084df0a57d999f7fc5ebe5`. The isolated PostgreSQL leaky run used
training job `7cce06ce0dfb4ad683ddc2ab021b5519`, script SHA-256
`f95f40a0a03072a367ac9b855e3859ffaf183896ed21d4f639cd38a66e86e808`, event
artifact SHA-256
`631e759fd6c141ff2f1d1a77b8f12271716e5947ef1af3239de239cfa6ebf6ea`, and scan
job `af17058c78464e2c824faec764d680ca`. In both backends, generated, executed,
and packaged `training.py` hashes matched; the worker-anchored package
manifest, event checksum, plan identity, dataset fingerprint, and run identity
were verified before the scan result was accepted. PostgreSQL test schema was
dropped by the isolated test fixture; the shared database and volumes were
left intact.

The earlier 0.38 GiB attempt was a resource-gated skip. This later acceptance
ran only when Glassbox's unchanged preflight passed; no memory guard was
changed. H3-E1 is complete. H3-E2 paired training overhead, H3-E3 additional
failure/recovery acceptance, and H3-E4 full regression/browser verification
are tracked in the checkpoint sections below. No training-overhead claim is
supported by the E1 acceptance.

### H3-E2 paired generated-training measurement

`benchmarks.provenance_training_overhead` runs the exact same approved
generated `training.py` in a fresh output directory for each pair. The
benchmark-only control injects a `sitecustomize` hook in the child process
that suppresses split-assignment, runtime-event, and split-manifest writes.
The control's outputs are deliberately not valid provenance and are never
packaged or trusted. Dataset, target, task, seed, model, plan, canonical IR,
runtime config, script bytes, and process budget are identical within each
pair. Workload order alternates. The existing estimated-headroom admission
function runs before every measured subprocess; it is not disabled.

Each condition was repeated three times. Wall overhead uses the requested
formula over median process-tree wall times. `Script time` is the generated
runtime's own elapsed `run_info.seconds.total`. Exact Parquet equality was
required for all validation predictions, along with identical split identity,
partition counts, training-row count, features, runtime config hash, and
metrics (maximum metric delta 0.0).

| Workload | Source rows (fit rows) | Wall median enabled / disabled | Wall delta | Script-time delta | Peak RSS median enabled / disabled | Output-dir disk peak enabled / disabled | Provenance bytes (enabled) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Small classification | 120 (72) | 4.075 / 4.132 s | -1.40% | +3.13% | 176.5 / 175.4 MiB | 25.6 / 18.5 KiB | 7,333 B |
| Small regression | 120 (72) | 4.141 / 4.139 s | +0.06% | +8.07% | 173.6 / 173.5 MiB | 42.1 / 35.0 KiB | 7,293 B |
| Medium classification | 10,000 (6,000) | 4.129 / 4.253 s | -2.92% | +12.64% | 182.6 / 181.4 MiB | 55.1 / 38.3 KiB | 17,187 B |
| 1M-row classification | 1,000,000 (600,000) | 7.806 / 7.090 s | +10.10% | +8.04% | 377.5 / 371.6 MiB | 2.08 / 1.12 MiB | 1,007,323 B |

The small-workload process wall results are dominated by interpreter and
library startup; their wall deltas are within observed run-to-run variation.
The generated runtime's in-script medians show a positive cost in these runs,
but three repetitions on one Windows host are not a portable performance
guarantee. The 1M result is also variable: its enabled wall-time standard
deviation was 1.16 s versus 0.57 s disabled. Treat these as local measured
comparisons, not a stable universal overhead percentage. Host availability
fell to a sampled minimum of 0.55 GiB during the final 1M matrix; the
unchanged estimated-headroom check passed before each run, but it does not
reserve memory against concurrent host activity.

A separately launched three-pair 1M-row batch on the same dataset fingerprint
but a distinct approved plan and generated-script identity measured +3.20%
median process-wall delta and +5.80% in-script delta. It is preserved in
[`docs/audits/provenance-overhead-h3e-1m.json`](audits/provenance-overhead-h3e-1m.json)
and is not pooled with the matrix above.

These measurements cover the generated runtime's split-assignment creation,
event writes, and split-manifest writes. They do not measure durable worker
startup, package construction, checksum verification, or artifact publication.
Out-of-core training was not measured because its generated entrypoint needs
coordinator-created shards and their verified identities; no shard inputs
were fabricated. The paired 1M run used an in-memory generated plan under the
2 GiB configured budget. Machine-readable results are in
[`docs/audits/provenance-overhead-h3e.json`](audits/provenance-overhead-h3e.json).

### H3-E3 failure and recovery checks

Fault-injection tests cover split-write interruption before atomic replacement,
interrupted event append, checksum-tampered assignment and event artifacts,
missing events, duplicate and out-of-order event sequences, and event bindings
with changed run, dataset, plan, or executed-script identities. The split
writer left the prior artifact byte-identical when replacement was
interrupted; a retry replaced its temporary file and passed assignment
verification. A partial event line was rejected even when its size and digest
were reflected in the supplied reference; a fresh output attempt produced a
valid event. Tampered provenance was rejected, and incomplete historical
evidence remained unsupported. A legacy package without provenance still
passed the existing package integrity verifier, while a new training-job
result refused to treat it as a verified run.

The focused provenance/runner group passed 34 tests. Existing PostgreSQL worker
lifecycle tests also passed for forced worker-process crash recovery and
running-job cancellation. Crash recovery ended the unsafe job as failed with
no result; cancellation ended the job as cancelled with no result. Those two
tests exercise the generic worker lifecycle using isolated UUID schemas; the
artifact fault-injection tests independently cover provenance corruption and
partial writes. No historical artifact or shared database volume was changed.

H3-E3 is complete. H3-E4 full Python regression, current browser workflow, and
final acceptance remain pending. Hosted CI is not claimed.

### H3-E4 verification attempt (2026-10-18)

The full Python suite was attempted on Windows with Python 3.12.10. The
restricted run first blocked in Windows asyncio while creating its local
socket pair; it was stopped before test execution and was not counted. The
elevated run then progressed through 29% of the suite, but host available
memory fell from 0.89 GiB at start to 0.39 GiB. The run was interrupted at
that point. Its quiet output contained multiple failure markers, but because
pytest did not reach its summary, the complete count and failing test names
were not captured. This is an incomplete run, not a passing regression gate.

The host reports 7.73 GiB total RAM. After the run stopped, available memory
recovered to 0.66 GiB. The still-running Compose services used about 74 MiB
(PostgreSQL), 252 MiB (worker), 14 MiB (web), and 278 MiB (API); they were not
stopped. The process inventory available in the sandbox exposed only the
test shell, so no unrelated process could be safely identified for stopping.
The four LightGBM out-of-core cases still need the previously
measured 1.275 GiB estimated-memory prerequisite, which was not available.
No admission limit was changed. The full suite and browser scan workflow are
pending a host with enough headroom to remain above the 0.50 GiB scan floor
through execution and satisfy the out-of-core estimate where those cases run.

The live PostgreSQL jobs integration file passed separately: 9 passed in
45.92 seconds. Its tests used isolated UUID schemas and did not change the
shared schema or Docker volume. Ruff and format checks passed for tracked
source/test/benchmark directories (299 Python files formatted), and strict
mypy passed for the affected pipeline, provenance, benchmark, and test
modules. A root-wide Ruff invocation also traversed generated, untracked test
packages and reported their generated-source formatting; those files were
excluded from the source-scoped check.

The real Compose Bike Sharing workflow was also attempted through Playwright.
It created project `dfca75c769894ed4ae21e9de30c89a51` and durable scan
`93bc9ea297b042928d11b7d21b7f6318` for dataset fingerprint
`fa73e160d459e116c56b77ec41446ce6cbc34323a84ee3407fc29ea3d1fff56b`. The job
completed and the retrieved artifact-backed finding confirmed
`cnt = casual + registered` across 17,379/17,379 eligible rows, with zero
mismatches and maximum deviation 0.0. The finding's artifact manifest SHA-256
was `3542097e6724c8bfa3ac8f24fbfd91b5b24c55d0393474a39c4db325a937a27f`.
The browser workflow persisted exclusion decision
`fd2354368124c0bf9608dbc8d48215e33a9b7d7773b87fabc8ca9d5bf4d17587` for
`casual` and `registered`; its proposed plan identity
`cf6e6ec46108a85133aa7cb42c411f591df080dbca9b19332492d36d2a777c38` was
approved with approval identity
`336cac90b933debcff30ed1c9ce07512d701ac571d939f9d8fc68724b263ef4c`. The
base plan identity `a380c047220c6763a8bc3853dc05346a2d884217351f4277c830af6aa9649295`
remained listed as approved. The scan correctly showed split and execution
provenance checks as unsupported.

Host availability briefly fell to 0.32 GiB while the Playwright scan worker
was active, so the browser test runner was stopped; the already-submitted job
completed successfully. A separate read-only Playwright continuation verified
the persisted evidence and Decision Ledger after page refresh and checked
375, 768, 1280, and 1536 px layouts with no horizontal overflow. Screenshots
are in `frontend/test-results/h3e-e4-resume-20261018/`. The original end-to-end
test command did not return a pass summary, so this is recorded as successful
job/API and browser-state evidence, not a completed formal Playwright test.
The full Python suite completed twice in this checkpoint. The first attempt
reported 710 passed, 23 skipped, and one plan-lifecycle feature-export failure:
Windows denied the staged-directory rename with `WinError 5`. Isolated Windows
reproduction also showed that hard-link publication can be denied by the host
policy. The shared file publisher now uses atomic same-volume rename on Windows
and hard-link publication on POSIX. Staged-directory publication retries
transient permission failures up to five times without replacing an existing
destination. Related focused API, plan, pickle, contamination, package, and
feature-export regressions passed.

After that fix, the full suite reported 703 passed, 24 skipped, and 10 failed
in 25m18s. Nine failures were resource-admission outcomes while host available
memory was 0.41–0.54 GiB, below the tests' 0.50–0.60 GiB or 604 MB requirements. The
remaining benchmark assertion compared a sampled process-tree peak of 109.44
MiB against individual peaks totaling 122.66 MiB and expected a 40 MiB excess;
it passed in a focused rerun with recovered headroom. All ten affected cases
passed in that focused rerun. Admission remained enabled.

The native LightGBM sequence tests were retried through their normal
prerequisite checks. Both classification and regression were skipped when the
test-time host snapshots were 457,949,184 and 451,616,768 bytes, below the
1,811,964,096-byte requirement. Four native LightGBM lifecycle cases remain
unexecuted.

After the publication changes, PostgreSQL job, leakage-workspace, and metadata
integration files passed 13/13 tests in 60.09 seconds against isolated UUID
schemas. The formal Playwright Bike Sharing workflow also passed 1/1 in 36.0
seconds against the running PostgreSQL-backed Compose app. It created project
`ed15ed5e59b2457c9a8d7eaa2eb5acb0` and scan
`9bfb12ffe87943498ff992821cfc879e`; the verified finding
`c8df936c7946d01c9d105e876e213e93c328824aa05ae91b5b83bd1c51663695` again
confirmed `cnt = casual + registered` with 17,379 matches and zero
mismatches. Decision `20d2e843e44d32848f43ba12a2e66bb450737123d7b12bffa3c2050b1df0dbf0`
produced an approved revision, and the test verified the original plan stayed
unchanged. The test reported incomplete coverage as expected. Viewport document
width equaled viewport width at 375, 768, 1280, and 1536 px; screenshots are in
`frontend/test-results/h3e-e4-final-20261018/`.

Hosted CI remains unverified. H3-E4 is incomplete because a clean full-suite
result and the native LightGBM lifecycle runs are still pending.

### H3-E4 test-reliability follow-up (2026-10-18)

The prior full-suite JUnit report was inspected rather than treating all ten
failures as benign. Nine tests entered CLI workflows with 0.41–0.54 GiB
available, below the 0.50 GiB coordinator admission floor or the explicit
604,049,152-byte SGD plan estimate. The failures were test-precondition gaps:
small worker, generated OOC, training-mode, and shard lifecycle tests started
without a test-runner reserve. The error output did not show an OOM or model
corruption; Glassbox rejected the work before the operation began. A later
targeted retry passed after memory recovered, but does not replace a green
full-suite run.

Tests now share `tests.resource_requirements` preflights. In default local mode,
shortage before work yields an explicit skip with required and measured byte
counts. `GLASSBOX_REQUIRE_RESOURCE_TESTS=1` turns that same precondition into a
failure in CI. Errors after a test begins are never caught by this helper and
remain failures. Generated OOC workflows include a baseline for the coordinator
floor, training planner headroom, and 512 MiB test reserve, then check an
approved model estimate when available. LightGBM uses its per-fixture estimate
plus production planning headroom and the test reserve. Production admission
is unchanged.

The remaining benchmark assertion failure was a test assumption, not a
production resource fault: it required a fixed 40 MiB distance between the sum
of process lifetime working-set peaks and the maximum concurrently sampled
process tree. Under a 292 MiB starting / 199 MiB minimum host-availability
snapshot, observed values were 122.66 MiB and 109.44 MiB. The test now asserts
the metric invariant (lifetime per-process peak sum bounds the concurrent
sample, within a 1 MiB counter tolerance) rather than a fixed gap. Test
preflight tests cover normal skip behavior and strict CI failure behavior.

The benchmark subprocess harness now terminates and reaps only the root and
descendants it owns when measurement is interrupted. Glassbox's training
runner already performed this cleanup. The inspected Windows process inventory
contained only the current shell and no leftover child from these tests; Docker
Desktop's named pipe was inaccessible, so Compose process/service status could
not be inspected in this follow-up. No process, PostgreSQL service, volume, or
repository scratch directory was stopped or deleted.

`ci.yml` now has an explicit Ubuntu 24.04 full-suite job with a PostgreSQL 16
service and strict resource preconditions, a strict POSIX/OOC job, and a
Windows Server 2022 atomic-publication job. This is prepared configuration
only; hosted CI has not run. Local available-memory samples started at 0.50
GiB, briefly held at 2.02–2.05 GiB, then fell to 1.63 GiB after focused tests.
A later sample was 1,611,300,864 bytes (about 1.50 GiB), below the native
LightGBM prerequisite of 1,811,952,000–1,811,964,096 bytes. One LightGBM
binary-classification lifecycle case was checked once and skipped before model
execution at 1.55 GiB available; the remaining three native variants were not
attempted. The full suite was not started after the reliability changes. No
PostgreSQL URL was configured
and Docker Desktop's named pipe was inaccessible. Focused reliability
regressions passed (9 tests in the final combined run); the coordinator and
batch-source group passed 18, and the enhanced interrupted parent/child cleanup
test passed separately. Frontend unit tests ran freshly and passed (53);
frontend typecheck/lint/build, Playwright, and PostgreSQL were not rerun in
this follow-up. A broad `tests/unit` attempt did not complete; an isolated
`test_health_readiness_and_job_lifecycle` reproduction stalled before its
first API request while Python 3.12's Windows Proactor loop was creating its
internal socket pair in `socket.py`'s fallback `accept`. The faulthandler stack
was outside Glassbox code. The invocation was stopped; it is an incomplete
environment-limited test, not a pass or an assertion failure. The full Python
suite was not run. Earlier H3-E4/PostgreSQL/browser evidence remains historical,
not fresh. Ruff check/format, strict mypy on the three affected Python modules,
workflow YAML parsing, frontend typecheck/lint, and `git diff --check` passed.
See [Testing](testing.md) for commands and the job matrix. H3-E4 remains
incomplete pending a strict, zero-failure full suite with PostgreSQL and the
resource-heavy variants on a qualified runner.

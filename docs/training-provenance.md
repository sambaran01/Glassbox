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
fit events, mismatched run/dataset/plan bindings, and unknown partitions. A
confirmed held-out fit from verified event evidence is exercised through the
pipeline audit contract, but an intentionally leaky generated training
execution has not yet been run end to end. The generated Glassbox paths tested
here fit preprocessing on training rows.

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
and validation frames. The matching runtime events identify that operation as
using `train,validation` input and the `validation` fit partition. The hook is
only injected into the dedicated integration test worker, updates the exact
generated-source hash before execution, and marks the package's generator
record with `test_only_instrumentation`. Normal production training has no
switch for this behavior. A static generated-source test passed, and the
focused provenance/pipeline group passed 12 tests with 2 integration tests
skipped.

The durable clean/leaky train-to-scan integration was not executed on this
host. Glassbox's existing plan preflight measured 0.38 GiB available against
its 0.50 GiB admission floor and rejected the attempt. The test now reports
that prerequisite as a measured skip; the guard was not changed. A PostgreSQL
URL was not configured for this run. Therefore the deliberately leaky audit
has not yet been proven through a verified training package and leakage scan.
The paired provenance-on/off training benchmark and H3-E failure/recovery
acceptance were not started because the ordered H3-E1 gate is still pending.
No new training-overhead measurement is supported by this checkpoint.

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
Leakage jobs do not yet load these records, and pipeline event capture is still
pending; integrated contamination and pipeline audit coverage must therefore
remain unsupported until H3-C/D.

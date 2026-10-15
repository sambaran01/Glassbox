# Experiment presets and pickle exports

M5 experiment presets are declarative inputs to `glassbox plan`. They are not
approved plans and cannot execute training. The canonical Glassbox package,
approved plan, and generated training source remain the reproducibility
artifacts. A `.pkl` export is an explicitly requested interoperability copy.

## Experiment presets

Schema version 1 uses a strict YAML mapping with `schema_version`, `preset_id`,
`kind: experiment`, and a description. Optional supported fields are `model`,
`family`, `training_mode`, `seed`, `resources` (`memory_gb`, `threads`,
`time_minutes`), `preprocessing`, `primary_metric`, bounded `search`, and
JSON-only `plugin_config`. Unknown fields, duplicate YAML keys, aliases,
environment interpolation, and inputs larger than 64 KiB are rejected. Presets
cannot contain dataset identities, approval hashes, executable expressions,
imports, or filesystem references. Model capability, task, resource, and
preprocessing validation still runs through the normal planner.

The resolution order is: Glassbox defaults, selected preset values, explicit
CLI values, then the ordinary capability and resource planner. Explicit options
currently include model, family, mode, seed, resource limits, and bounded search
controls. The final complete configuration is written to the normal plan and
must pass `plan-validate` and `plan-approve`. Execution consumes the frozen plan;
it never rereads the preset file. Each candidate config binds the preset ID,
schema version, canonical content SHA-256, resolved preset values, and explicit
overrides into the plan approval identity. The Decision Ledger records the
preset resolution and planner capability/resource decisions.

Built-in experiment presets are:

| Preset | Use | Default budget |
|---|---|---|
| `fast-classification` | Linear binary classification baseline | 2 GiB, 1 thread, 10 minutes |
| `fast-regression` | Linear regression baseline | 2 GiB, 1 thread, 10 minutes |
| `ooc-sgd-classification` | Binary SGD on verified shards | 2 GiB, 1 thread, 30 minutes |
| `ooc-sgd-regression` | SGD regression on verified shards | 2 GiB, 1 thread, 30 minutes |
| `ooc-sgd-bounded-search` | Existing sequential OOC SGD successive-halving search | 2 GiB, 1 thread, 45 minutes |

These are conservative starting points, not universal recommendations. The
search preset inherits Glassbox's fixed candidate/rung caps and requires the
same explicit approval lifecycle as other generated searches. Existing `quick`
and `thorough` EDA presets and `glassbox eda --preset` behavior are unchanged.

```text
glassbox presets list --format json
glassbox presets show fast-classification
glassbox presets validate my-baseline.yaml --kind experiment
glassbox plan DATASET --target churn --preset fast-classification \
  --memory-gb 3 --threads 1 --output-yaml plan.yaml
glassbox plan-validate plan.yaml
glassbox plan-approve plan.yaml
glassbox run --plan plan.yaml
```

Custom presets are passed to `--preset` by file path and validated with the
same schema. Preset schema/configuration is versioned independently from EDA
presets; there is no marketplace, arbitrary Python configuration, download, or
global mutable preset state.

## Optional `.pkl` export

Export is available only after the canonical package's SHA-256 manifest passes.
The exporter refuses unsupported model families, dummy baselines, cleaning or
feature-engineering states it cannot preserve, and unsupported native backends.
Verified support covers compatible in-memory sklearn estimator pipelines and
in-memory/out-of-core SGD. LightGBM and XGBoost native artifacts are rejected.
Plugin export is opt-in and requires the plugin's declared `joblib`
serialization capability and installed identity. Plugin portability still
depends on its recorded runtime distribution.

The pickle contains a raw-input prediction adapter, fitted estimator or fitted
pipeline, feature ordering, frozen preprocessing or fitted pipeline state,
task/target/class metadata, configuration, package identity, and dependency
metadata. It does not include source training rows, validation/test labels,
experiment paths, or scratch cache paths. In-memory generated preprocessing
classes are rebound to their equivalent stable Glassbox transformer classes;
out-of-core SGD carries only its frozen incremental preprocessing state.

```text
glassbox export-pkl PATH/TO/package --output model.pkl
glassbox verify-pkl model.pkl
```

The external `model.pkl.manifest.json` sidecar binds the export schema version,
pickle byte length and SHA-256, source package manifest identity, export
metadata, metadata digest, timestamp, and a binding digest over the artifact
digest plus metadata identity. `verify-pkl` reads JSON and hashes bytes; it does
not import the pickle or call `pickle.load`. Export refuses an
existing artifact or sidecar unless `--overwrite` is explicitly supplied.
Publication uses temporary files and atomic filesystem operations and does not
modify the canonical package.

Python pickle deserialization can execute arbitrary code. Only load an export
from a trusted, independently reviewed source, and verify its sidecar before
loading. A matching digest detects accidental or unauthorized changes relative
to the sidecar; it does not establish trust if both files came from an
untrusted party. Compatible Python, Glassbox, sklearn, NumPy, SciPy, pandas, and
joblib versions are required as listed in the export metadata. Glassbox does
not automatically load `.pkl` files during package T1 verification, plugin
listing, preset discovery, or ordinary manifest inspection. The canonical
package remains the artifact for `glassbox verify` T1/T2/T3 evidence.

Prediction parity tests use `rtol=1e-6` and `atol=1e-6` for numeric outputs and
probabilities to account for separate-process floating-point execution. Class
labels are compared exactly except when a score differs from the approved
decision threshold by at most the same absolute tolerance. This narrow boundary
case can change a label while the probability remains within numerical
tolerance; the report/test must retain that fact rather than claim bitwise
equivalence.

# Training code generation

## Current generator audit

**Audit date:** 2026-10-17

**Current implementation:** legacy Jinja generator
**Status:** canonical approved-plan IR v1 implemented; specialized generator and
notebook generation remain pending.

`glassbox.artifacts.generator.generate_sources` receives an `ExperimentConfig`,
`ModelSpec`, and registered `Trainer`. It serializes experiment choices to
`config.json`, renders `artifacts/templates/training.py.j2`, and builds
portable preprocessing, evaluation, prediction, and diagnostics modules.
Column names and other dataset-derived strings are held in JSON configuration,
not inserted into Python source.

The current training template is a shared runtime program. Its only Jinja
specialization flags decide whether feature-engineering and out-of-core imports
are included. The selected trainer contributes imports and an estimator-class
mapping, but the template retains runtime branches for several estimator
families, tasks, plugins, model fitting, and evaluation. `CodeFragment`
provides constructor and fit-call source, but the current generator does not
use those fields. The shared evaluation and diagnostics code also remains in
the generated program regardless of the selected model.

The current file is not a fixed 995 lines. A measured local unit fixture
rendered **1,237 lines** for each of Dummy, Logistic, Random Forest, and
LightGBM (roughly 49 KB). This describes that fixture and current template; it
is not a line-count contract.

Successive-halving uses a separate generated `search.py` coordinator and
candidate/rung training directories. Out-of-core execution bundles its
versioned runtime helpers; feature-engineering plans bundle their feature
runtime. These paths are important compatibility cases for a future backend.

### Existing generate-then-execute identity

For each run, orchestration writes generated source to the experiment's run
directory and invokes that `training.py` through the monitored subprocess
runner. Package assembly later reads the same persisted source file into
`source/training.py`. Existing run tests verify the generated program can be
executed and replayed. The plan path validates approval, dataset and schema
fingerprints, configuration identity, and code version before training; the
package stores the approved plan payload and winner configuration hashes.

The current manifest is schema v1 and hashes the packaged files, including
generated source, config, model and metadata. It does not identify the generator
version as a dedicated manifest field. Historical packages are therefore
recognized by their existing schema and contents rather than rewritten.

## Canonical plan-aware IR v1

`glassbox.artifacts.training_ir.compile_training_ir(plan, configuration_name)`
is a data-only compiler boundary. It first validates the approved plan and
then emits a canonical IR for exactly one model configuration. The IR binds:

- Plan schema, executable plan identity and approval identity.
- Registered dataset reference, fingerprints and ordered column schema.
- Target, task, configuration hash, approved exclusions and preprocessing.
- Optional cleaning and feature-engineering specifications.
- Recorded plan decisions and user overrides, with a separate review-evidence
  digest. These records do not alter the existing executable plan identity.
- Model family and parameters, split, search and training mode.
- Task-appropriate metric contract, including validation selection and the
  one-use final test policy.
- Resource budget, runtime identity, expected package outputs and dependency
  names.

Canonical bytes use sorted JSON keys, UTF-8, finite JSON numbers, and no time or
machine-local path fields. The IR identity is SHA-256 over those bytes. Nested
configuration is revalidated at serialization time because Pydantic's frozen
models do not make nested dictionaries immutable. Dataset column names and
plugin metadata remain values; this stage does not evaluate them or interpolate
them into Python. Decision and override records are separately hashed because
the existing approval identity intentionally covers executable choices, not
review prose.

The IR compiler is preparatory: **the legacy generator remains the only
execution path in this revision**. The IR is not yet written into a training
package and does not mean `training.py` has become plan-specialized.

## Migration stages

1. **Audit and IR (implemented):** record the legacy behavior and provide a
   canonical, approval-bound input model with focused validation tests.
2. **Specialized script backend (pending):** render model/task/mode-specific
   source from the IR; keep unsupported plugin or mode combinations on an
   explicit compatibility path or fail closed. The resulting persisted file
   must be the file executed and packaged.
3. **Differential acceptance (pending):** compare split identities, features,
   transformations, predictions, metrics, manifests and resource behavior for
   in-memory, sampled, out-of-core, search and plugin cases before switching.
4. **Notebook and package provenance (pending):** generate a valid notebook
   from approved plan and persisted run evidence without another model fit;
   version new package metadata and test old manifest-v1 packages unchanged.
5. **Frontend access (pending):** expose safe, job-scoped script/notebook
   previews and downloads with hashes and honest notebook execution status.

No notebook is currently generated. No notebook dependency is introduced, and
no historical package is changed. A generated notebook must distinguish
recorded run output from optional analysis cells and must not claim execution
unless a separate supported execution step records that fact.

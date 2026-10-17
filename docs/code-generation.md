# Training code generation

## Current generator audit

**Audit date:** 2026-10-17

**Current implementation:** legacy Jinja plus plan-aware-v2 specialization
**Status:** Stage C implementation is active for approved built-in in-memory
and sampled single-model runs; compatibility and notebook stages remain pending.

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

## Stage C — plan-aware-v2 source generation

For approved plans, `run_experiment` compiles the selected approved candidate
into the validated IR and calls `generate_approved_sources`. The capability
resolver selects `plan-aware-v2` for the built-in Dummy, Logistic, Random
Forest, HistGradientBoosting, and LightGBM trainers in `IN_MEMORY` or
`SAMPLED` mode, when successive-halving search is not enabled. Other approved
cases use the existing generator and are marked `legacy-v1` in
`generator.json`; an unsupported case is not labelled specialized.

The v2 implementation uses the legacy template as a source of proven shared
dataset, split, preprocessing, evaluation, diagnostics, and artifact routines.
It then applies an AST-based, data-only specialization pass using the validated
IR and the generated JSON config. The pass removes non-selected estimator,
task, plugin, search, and out-of-core branches and unused imports, and exposes
approved plan, dataset, target, task, split, preprocessing, exclusion, feature,
model, and resource values as Python literals. It does not evaluate dataset
values or interpolate column names into executable syntax. The final file is
formatted with the pinned Ruff formatter and checked by the existing source
validator and Python AST parser.

The following measurements use deterministic approved binary-classification
fixtures and the same host/runtime. They describe those fixtures only; they are
not size targets.

| Model | Legacy source | Plan-aware-v2 source | Generation time, legacy → v2 |
|---|---:|---:|---:|
| Dummy | 1,237 lines / 49,143 bytes | 851 lines / 32,046 bytes | 0.085 s → 0.387 s |
| Logistic | 1,237 / 49,197 | 968 / 36,771 | 0.074 s → 0.380 s |
| Random Forest | 1,237 / 49,201 | 917 / 34,459 | 0.073 s → 0.381 s |
| HistGradientBoosting | 1,237 / 49,217 | 907 / 34,411 | 0.074 s → 0.376 s |
| LightGBM | 1,237 / 49,177 | 915 / 34,524 | 0.077 s → 0.375 s |

Generation time includes a Ruff subprocess for v2 and is slower in these
measurements; no generation-speed improvement is claimed. The source retains
shared Glassbox runtime helpers, so it is a package-portable script rather
than a single-file standalone program.

The generator emits `metadata/generator.json` additively inside existing
manifest-v1 packages. It records backend, generator/IR/plan/approval/config
identities, formatter version, and the exact `training.py` SHA-256. The manifest
schema remains v1. Before execution, orchestration writes the generated source
once; the monitored runner receives that path. After execution, Glassbox checks
the on-disk source hash, then checks the packaged source bytes against the same
hash and byte sequence. The generated script also checks its loaded config
identity and records generator/IR identity in run metadata. No historical
package is rewritten.

The differential acceptance fixture ran legacy and plan-aware programs over
the same fingerprinted Parquet input for regression, binary classification,
and multiclass classification. The regression case used an approved standard-
scaling feature operation. Metrics, split identity, and feature schema matched
exactly in the local environment; package-manifest verification and raw-input
prediction also passed for each generated package. A real approved-plan CLI
run captured the monitored training source and confirmed it matches the
package copy and recorded SHA-256. The existing HTTP upload-to-training API
workflow also returned the exact packaged `training.py` bytes from its
job-scoped artifact endpoint, with the manifest SHA-256 header, and completed
raw-input prediction. Source generation was checked for all five supported
built-in estimators and for task-specific model/diagnostic branches. This is
focused evidence, not the complete M4–M6 compatibility matrix.

Explicit legacy compatibility remains for out-of-core training, successive-
halving search, trainer plugins, and model names outside the tested v2 set.
Those paths retain their existing batch/search/plugin runtime; they are not
silently substituted with another estimator. Feature-engineering and cleaning
continue to use the existing packaged helpers; standard scaling has one
differential execution fixture, while the rest of that feature matrix remains
pending. No resource-admission, watchdog, split, preprocessing, metric, or
approval policy was changed.

Compatibility execution evidence includes the approved out-of-core SGD CLI
workflow, which passed with its legacy-v1 generator selection. The existing
LightGBM Sequence lifecycle test was also attempted for binary and regression
plans, but both runs stopped during planning: each required 1,275,093,184 bytes
of available host memory while the planning snapshots reported 865,693,696 and
882,450,432 bytes. No LightGBM training started, and admission thresholds were
not changed. This is an environment resource block, not a generator failure.

## Migration stages

1. **Audit and IR (implemented):** record the legacy behavior and provide a
   canonical, approval-bound input model with focused validation tests.
2. **Specialized script backend (implemented for the stated v2 capability
   set):** consume the IR and select one estimator/task branch while preserving
   the monitored execution and v1 package format. The expanded cross-product
   remains pending.
3. **Differential acceptance (in progress):** the three-task Logistic fixture,
   regression standard-scaling fixture, and five-estimator source matrix pass.
   Approved out-of-core SGD compatibility also passes. In-memory/sampled
   variations, remaining feature/cleaning operations, LightGBM Sequence under
   sufficient host memory, search, and plugin comparisons remain to be
   completed before claiming full migration acceptance.
4. **Notebook and package provenance (pending):** generate a valid notebook
   from approved plan and persisted run evidence without another model fit;
   version new package metadata and test old manifest-v1 packages unchanged.
5. **Frontend access (pending):** expose safe, job-scoped script/notebook
   previews and downloads with hashes and honest notebook execution status.

No notebook is currently generated. No notebook dependency is introduced, and
no historical package is changed. A generated notebook must distinguish
recorded run output from optional analysis cells and must not claim execution
unless a separate supported execution step records that fact.

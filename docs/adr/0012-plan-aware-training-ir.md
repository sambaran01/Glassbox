# ADR-0012: Plan-aware training IR and experiment notebooks

- Status: Accepted for staged implementation
- Date: 2026-10-17

## Context

The current generated `training.py` is one shared template with runtime
branches for multiple model families and execution paths. Approved experiment
values are largely read from `config.json`, while trainer constructor and fit
fragments are not currently the source of the executed estimator code. Users
need generated code that shows the approved experiment decisions directly and
an educational notebook grounded in the same persisted run evidence.

Replacing the generator affects in-memory, sampled, out-of-core, search,
feature-engineering, cleaning and plugin workflows, as well as replay and
package verification. A separate display script or a notebook that retrains
through a second implementation would violate Glassbox's generate-then-execute
contract.

## Decision

Introduce a versioned, data-only IR compiled only after `validate_approved_plan`
accepts the plan. Bind plan and approval identity, dataset/schema identity,
execution config, exclusions, split, model, training mode, evaluation,
resources, dependencies, package outputs, and the recorded plan decisions and
overrides. Serialize the IR canonically and hash its bytes. Keep the review
evidence digest separate from the existing executable-plan approval identity.
Do not include timestamps or machine-local input paths.

A future specialized backend must consume this IR. Glassbox must persist the
generated source, execute that exact file through the existing monitored path,
and package the same bytes. Model plugins without a supported source contract
must use a clearly labelled compatibility path or fail before training; output
must not be described as specialized when it is not.

The notebook is a derived explanation of the approved plan and recorded run,
not a second trainer. It must reuse stored metrics and diagnostics, avoid
automatic untrusted pickle loading, and state whether notebook cells were
executed. Notebook generation must not trigger another model fit.

Version new generator/package metadata additively. Preserve manifest-v1
packages and historical artifacts byte-for-byte. Switch execution only after
differential tests cover every supported task, trainer, training mode, search
path, plugin compatibility, prediction, and reproducibility contract.

## Alternatives considered

- Generate a short display-only script while keeping the generic script as the
  hidden execution path: rejected because the displayed code would not explain
  the actual run.
- Put all experiment decisions only in runtime JSON: rejected as the final
  experience because users cannot see key approved choices in the source.
- Generate notebooks by rerunning training: rejected because it duplicates
  work, can exceed resource budgets, and can diverge from the approved run.
- Rewrite historical scripts/packages: rejected because historical artifacts
  are immutable reproducibility evidence.

## Consequences

The canonical IR and its binding tests are implemented. Stage C now specializes
the validated generated program for the tested built-in in-memory/sampled
single-model set and leaves out-of-core, search, plugin, and other unvalidated
configurations on an explicit legacy path. The existing monitored execution
and package-v1 layout remain in place; `metadata/generator.json` is an
additive, manifest-hashed provenance file. The pinned Ruff formatter is a
runtime dependency of plan-aware source generation. The full differential
matrix, notebooks, package-v2 changes, and frontend code access remain later
stages.

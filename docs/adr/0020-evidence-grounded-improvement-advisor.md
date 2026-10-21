# ADR-0020: Evidence-grounded model improvement advisor

- Status: Accepted; F1-E locally complete within SQLite/browser verification scope
- Date: 2026-10-21

## Context

Verified F1-A predictions, F1-B failure reports, and F1-D paired reports show
where a model performs poorly, but do not establish why. F1-E turns selected
observations into reviewable experiments without presenting associations as
causes, changing an approved plan, or starting training.

## Decision

Add a deterministic rules engine that publishes
`glassbox.improvement-advice/1` using rule registry
`glassbox.improvement-advice-rules/1`. Admission re-verifies F1-A package and
prediction evidence, the immutable approved plan, and any supplied F1-B/F1-D
report and artifact digests. F1-D findings must be paired and bound to one of
the selected model's exact evidence identities. Feature-backed findings are
rechecked against the authoritative server-side F1-C eligibility policy.

Rules cover model-capacity investigation, class-specific performance,
calibration, regression error, supported cohorts, and F1-D comparison
follow-ups. Each recommendation stores observed evidence, a non-causal
hypothesis, a structured experiment proposal, trade-offs, validation criteria,
evidence strength, limitations, transparent rank reasons, and exact source
identities. IDs and report hashes bind canonical content, configuration,
evidence digests, and rule version. Empty results are valid and return
`INSUFFICIENT_EVIDENCE` with reason codes.

All current proposals are `investigative` and `human_plan_required`. The
trainer capability registry is inspected to avoid inventing estimator or
parameter support, but draft plan generation is deferred because no safe
review-and-approval path has been established for this workflow. Reports use
the existing durable worker and atomic artifact path. Advice reads have no
training, plan-edit, or model-artifact side effects.

## Evaluation protocol and limitations

Proposals identify a baseline and require a newly approved candidate, a
compatible held-out population, paired F1-D analysis, primary/guardrail
metrics, cohort monitoring, meaningful-change and regression thresholds, and
uncertainty review. Repeated selection on the same validation sample can
overfit that sample. Where an untouched final test set cannot be established,
follow-up conclusions remain exploratory. No success probability, cost,
runtime, or expected gain is inferred.

The rules are descriptive heuristics; high cohort error, class recall, or
comparison differences do not prove underfitting, causation, or generalization.
Historical/out-of-core evidence, unsupported tasks, missing required reports,
stale/corrupt bindings, or ambiguous feature eligibility fail closed. This
version does not make proposals executable or launch training.

## Alternatives considered

- Use an LLM: rejected for initial delivery because suggestions are not
  constrained by the trainer registry and exact evidence bindings.
- Automatically change a plan or start training: rejected because report
  viewing is not human approval and the revised-plan workflow is not wired to
  this surface.
- Generate generic advice when evidence is absent: rejected; empty reports
  communicate insufficiency.
- Reuse raw F1-B category values in proposal text: rejected; proposals use
  eligible feature names and bounded report evidence, not raw sensitive values.

## Consequences

SQLite worker/API and browser acceptance are required before local completion.
F1-E2 met local acceptance with a real adequately supported Ridge regression
failure, a durable positive recommendation, persisted Chromium review, and
API/worker rejection of stale/corrupt F1-A/B/D sources. A self-consistent F1-D
report with mismatched dataset or split identity exposed an incomplete selected-
run check; the engine now binds those fields and other model/evidence identities
to the exact F1-A manifest. PostgreSQL 16, hosted CI, the broad suite, and H3-E
M6 remain release gates. F1-E does not establish multi-user authorization or
production-scale capacity.

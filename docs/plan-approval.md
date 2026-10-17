# Plan review and approval after leakage correction

L3-B reviews require a successful, plan-bound leakage scan. An exclusion
decision creates a separate plan file in the existing plans directory. Its
executable identity and machine-readable diff are returned with the decision.
The source plan remains byte-for-byte unchanged. The new file has approval
status `pending`, even when the source was approved.

`validate_approved_plan` and canonical IR compilation reject the pending
revision. The existing `glassbox plan-approve <revision.yaml>` command checks
the registered dataset, validates the entire plan, records a `plan_approval`
Decision Ledger event, and binds approval to the current executable hash.
Training continues through the existing approved-plan admission and generated
source path. Neither L3-B nor L3-C launches training. The project workspace
exposes revision review and approval without inferring approval from the source
plan.

The existing project leakage-plan head is also the explicit current-plan
pointer. A user selects a generated plan or a project-owned correction before
scanning. Selection validates exact dataset and schema fingerprints, target,
task, plan identity, and source ownership. An expected-current-identity
compare-and-swap prevents concurrent selections from silently overwriting one
another. Historical projects remain unselected until a user chooses a
compatible plan.

Scan submission binds the current plan ID and executable identity. The worker
rechecks the registered dataset, target, plan file, identity, and project head
before invoking L2. Review and preview operations independently resolve the
finding from the completed checksum-verified scan artifact. If the dataset,
target, active predictor set, or plan head changes, the operation returns a
stale conflict and requires a fresh scan or explicit plan selection.

The L3-C correction approval endpoint creates the same `plan_approval` job
used by generated plans and invokes the existing `plan-approve` command. The
revision is not trainable before that job succeeds, inherits no approval from
its source, and is never automatically trained. Local workflows use SQLite;
service deployments may use the shared PostgreSQL metadata backend and durable
job queue. Both use the existing plan approval boundary; no second approval
registry was added.

## L3-D Bike Sharing acceptance

The browser acceptance selected an approved plan for the registered 17,379-row
Bike Sharing dataset, proposed a revision after the user explicitly selected
`casual` and `registered`, and approved it through the existing PostgreSQL
`plan_approval` worker. The correction retained `hr`; the revised plan identity
is `cf6e6ec46108a85133aa7cb42c411f591df080dbca9b19332492d36d2a777c38`. The
approved source plan identity remains
`a380c047220c6763a8bc3853dc05346a2d884217351f4277c830af6aa9649295`, and the
acceptance test compared its plan document before and after byte-for-byte.
The deployment file SHA-256 was independently checked around a fresh browser
run and stayed `b5bc020e79e089aa252349b07fb6fe854bebb02c3e543f7a0ac5f9c114bbd070`.
Approval did not queue training.

Post-H2 acceptance repeated the workflow using PostgreSQL for project,
decision, Ledger and job metadata in a fresh isolated schema. The historical
approved plan stayed unchanged. The API, artifact and browser evidence, plus
the screenshot paths and exact hashes, are recorded in the
[leakage engine guide](leakage-engine.md).

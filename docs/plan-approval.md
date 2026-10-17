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
its source, and is never automatically trained. PostgreSQL durable jobs and
current SQLite project/decision metadata use the existing service boundaries;
no second approval registry was added.

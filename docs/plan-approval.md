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
source path. L3-B does not launch training. L3-C must expose revision review
and approval through the project workspace; it must not infer approval from
the source plan.

The project leakage-plan head prevents two competing corrections to the same
scanned revision. A stale conflict requires a scan bound to the new head.
Historically generated plans do not yet have a project head until a plan-bound
review establishes one; L3-C must add explicit project plan selection.

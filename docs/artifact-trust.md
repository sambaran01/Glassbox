# Training artifact trust

Glassbox records trust as versioned, append-only metadata events. The history
is shown in experiment job history, model comparison run selection, Failure
Lab, and the downloadable package ZIP (`glassbox-artifact-trust.json`). The
package manifest and model files remain unchanged.

| Status | Evidence and meaning | Analysis behavior |
|---|---|---|
| `Verified` | Successful training result with a checked package manifest and execution provenance. | Eligible, subject to existing per-request evidence checks. It does not claim model quality or leakage-free predictors. |
| `Superseded` | A later approved plan changed the selected plan identity in the same project. | Historical package remains eligible for historical analysis. |
| `Invalidated` | A verified leakage scan is bound to the exact job/package/plan/dataset/schema/target/split and confirms leakage in an included predictor. | Failure Lab and model comparison reject the artifact. Export remains available with its history. |
| `Unverified` | Legacy artifact has no trust events, or the trust-event digests do not verify. | Legacy artifacts use the existing package/provenance checks. Corrupted trust history is ineligible for analysis. |

Status resolution is deterministic: `Invalidated` takes precedence over
`Superseded`, which takes precedence over `Verified`. Sampled or suspected
leakage warnings do not invalidate an artifact. The event and evidence hashes
detect changes to stored records, but do not make a local database a signed or
tamper-proof audit system. If recording a new event fails after a job completes,
the worker logs the failure and the artifact stays `Unverified`.

The schema is added by migration `0010_artifact_trust`; normal API/worker startup
applies the packaged migration for SQLite or PostgreSQL. See
[ADR-0025](adr/0025-artifact-trust-history.md) for the contract.

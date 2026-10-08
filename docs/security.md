# Security Design

Reporting process: see [../SECURITY.md](../SECURITY.md).

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Malicious or malformed upload | Extension and magic-byte validation, size limits, generated filenames, secure temp dirs |
| Path traversal | Never join user input into paths; resolve and verify under the storage root |
| SQL injection via column names or values | Quote identifiers; parameterize values |
| Stored XSS in reports | HTML-escape every data-derived string; no inline event handlers; offline bundled assets |
| CSV formula injection in exports | Prefix-neutralize cells starting with `=`, `+`, `-`, `@` |
| Arbitrary code execution on model load | Document joblib/pickle risk; manifest hashes; optional `skops` export; verify before load |
| Resource exhaustion | `ResourceBudget`, watchdog, per-job timeouts, upload limits |
| Runaway or hostile jobs | Subprocess isolation, rlimits (Unix), no network by default |
| Secret leakage | Env vars/Secrets Manager; `.env` git-ignored; no secrets in logs or artifacts |
| Unauthorized access (service layer) | Authentication, per-user ownership, signed URLs |

## Principles

Least privilege, validate at boundaries, fail closed, log security-relevant events without sensitive data.

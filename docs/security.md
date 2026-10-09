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

CLI text passes through a single sanitizer: control characters, newlines and
ANSI escapes in data-derived names, values and messages are escaped, and
non-UTF-8 terminals use replacement encoding. JSON output is complete and uses
ASCII escapes. CSV paths and option values are passed as DuckDB parameters;
identifiers are quoted. No data-derived string is emitted into generated
Python source or interpolated into SQL.
## Security boundaries

Generated artifact Python is rendered only from packaged templates and trusted
project source fragments. Data-derived values, including feature names, targets,
categories, paths and dataset names, are serialized into `config.json`; they are
never interpolated into Python source. Generated-source AST checks reject
`glassbox` imports and imports outside the runtime allowlist.

Artifact prediction loads `model.joblib`, which uses pickle semantics and may
execute code. Load only packages from trusted sources. The process runner has a
portable process-tree RSS watchdog and timeout, but network isolation and OS
resource limits are not enforced yet.

`glassbox derive --where` uses a restricted parser. It accepts only documented
comparison operators and quoted strings/numeric literals; the compiler quotes
the column identifier and binds every value separately. Glob patterns are
matched against actual schema names in Python and cannot change SQL syntax.

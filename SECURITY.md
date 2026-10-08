# Security Policy

## Reporting a vulnerability

Do not open a public issue for security problems. Report privately through GitHub's "Report a vulnerability" feature on the Glassbox repository, or by contacting the maintainer listed in the repository profile. Include steps to reproduce, affected versions and impact. You can expect an acknowledgement within a few days.

## Supported versions

Pre-1.0: only the latest `main` is supported.

## Security design notes

| Area | Practice |
|---|---|
| Uploads | Extension and magic-byte validation, size limits, generated filenames, no path joins with user input, secure temp directories |
| SQL | Column names are always quoted identifiers; values are parameterized |
| Reports | All data-derived strings (column names, categories, sample values) are HTML-escaped; CSV exports neutralize formula prefixes |
| Artifacts | `manifest.json` holds SHA-256 of every file. `joblib`/pickle files execute code on load: only load artifacts you trust. Optional `skops` export for safer sharing |
| Execution | Jobs run in subprocesses with memory and time limits and no network by default |
| Secrets | Environment variables locally, Secrets Manager in cloud; `.env` is git-ignored |
| Service layer | Authentication, per-user dataset ownership, signed download URLs (M6) |

See [docs/security.md](docs/security.md) for the threat model.

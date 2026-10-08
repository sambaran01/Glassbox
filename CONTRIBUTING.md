# Contributing to Glassbox

Thanks for contributing. Read [AGENTS.md](AGENTS.md) first; its rules apply to humans and AI agents alike.

## Setup

```bash
git clone https://github.com/<your-username>/Glassbox.git
cd Glassbox
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pip install -e .
pre-commit install                 # once .pre-commit-config.yaml exists
```

## Branches and commits

- Branch from `main`: `feat/<topic>`, `fix/<topic>`, `docs/<topic>`, `bench/<topic>`.
- Use Conventional Commits: `feat: add duckdb profiler`, `fix: quote identifiers`, `docs: update roadmap`.
- Keep PRs small and focused on one change.

## Pull request checklist

- [ ] Tests added or updated, all passing
- [ ] `ruff check`, `ruff format --check`, and `mypy` clean
- [ ] Ledger entries for any automatic decision
- [ ] Benchmark result included if engine, profiler or trainers changed
- [ ] Docs, `CHANGELOG.md` and `STATE.md` updated
- [ ] ADR added for architectural changes

## Adding an analyzer, trainer or storage provider

Implement the matching protocol (see [docs/architecture.md](docs/architecture.md)), register it, add unit tests and a ledger-entry test, and document it in the relevant design doc.

## Reporting bugs and security issues

Use the issue templates for bugs and features. For security problems follow [SECURITY.md](SECURITY.md) and do not open a public issue.

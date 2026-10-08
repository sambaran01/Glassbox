# Decision Ledger

The ledger is the transparency core of Glassbox. Every automatic decision becomes an entry; user overrides are entries too.

## Entry schema

```yaml
id: D-0042
stage: column_classification
subject: customer_id
decision: role=IDENTIFIER, exclude_from_training=true
reasons:
  - unique_ratio=1.0
  - name matches identifier pattern
  - weak relation to target (MI=0.001)
evidence: {unique_ratio: 1.0, mutual_information: 0.001}
confidence: 0.97
alternatives: [NUMERICAL]
overridable: true
overridden_by: null
timestamp: 2026-10-08T10:00:00Z
```

## Stages that write entries

ingestion (type fallbacks), classification, analysis planning (mode choices and caps), leakage, cleaning, feature engineering, split strategy, preprocessing profile, model eligibility, training mode, successive-halving rungs, model selection, artifact packaging.

## Rules

- No silent decisions. If code chooses between alternatives, it logs.
- Reasons are human-readable; evidence is machine-readable.
- Overrides come from `plan.yaml` and are stored with who/when/why.
- The ledger is stored in SQLite (`ledger_entries`), exported as `ledger.json`, rendered in reports and shipped in every artifact.

## Interface (sketch)

```python
ledger.record(stage, subject, decision, reasons, evidence, confidence, alternatives)
ledger.override(entry_id, new_decision, reason)
ledger.query(stage=None, subject=None)
```

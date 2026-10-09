import json, sqlite3
from pathlib import Path
home=Path('.audit_tmp/real-home')
con=sqlite3.connect(home/'glassbox.db')
rows=con.execute("select run_id, subject, decision, evidence_json from ledger_entries where stage='column_classification' order by id desc limit 151").fetchall()
for run, subject, decision, raw in rows:
    evidence=json.loads(raw)
    if evidence.get('datetime_format') or evidence.get('date_format') or evidence.get('date_parse_format'):
        print(json.dumps({'run_id':run,'name':subject,'decision':decision,'evidence':evidence},ensure_ascii=True))

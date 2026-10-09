import json, sqlite3
from pathlib import Path
con=sqlite3.connect('.audit_tmp/real-home-v4/glassbox.db')
rows=con.execute("select subject,decision,evidence_json from ledger_entries where run_id='207e7d5caf0f4b69aab8b81f86d9690e' and stage='column_classification'").fetchall()
for name,decision,raw in rows:
    e=json.loads(raw)
    if e.get('datetime_format'):
        print(name, decision, e['datetime_format'],e.get('date_parse_sample_size'),e.get('date_parse_ratio'),e.get('date_format_ambiguous'))

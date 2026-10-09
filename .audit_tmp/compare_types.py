import json, sqlite3
from pathlib import Path
import pyarrow.parquet as pq
root=Path('.audit_tmp/real-home')
hash='2f89496a5865a80909d4e429b70566ae72c33271eae7f561e80c7265aff791ef'
report=json.loads((Path('.audit_tmp/real_ingest_result.json')).read_text(encoding='utf-8'))
# Full-file DuckDB DESCRIBE output was captured by the harness.
measure=json.loads(Path('.audit_tmp/duckdb_types_measure.json').read_text(encoding='utf-8'))
raw=measure['stdout_tail']
start=raw.find('{')
end=raw.rfind('}')+1
duck=json.loads(raw[start:end])
arrow={field.name: str(field.type).upper() for field in pq.read_schema(root/'datasets'/hash/'data.parquet')}
normal=lambda x: {'STRING':'VARCHAR','LARGE_STRING':'VARCHAR','INT64':'BIGINT','INT32':'INTEGER','DOUBLE':'DOUBLE','FLOAT':'FLOAT','BOOL':'BOOLEAN'}.get(x.upper(),x.upper())
diffs=[(name, dtype, duck.get(name)) for name,dtype in arrow.items() if normal(dtype)!=normal(duck.get(name,''))]
print('DIFFS',json.dumps(diffs,ensure_ascii=True))
print('SCHEMA_TYPES',json.dumps({k:arrow[k] for k in arrow},ensure_ascii=True))
con=sqlite3.connect(root/'glassbox.db')
print('INGEST_LEDGER',con.execute("select decision,count(*) from ledger_entries where run_id='833398f8e7bb46579cbd73fb0ba24fcb' group by decision").fetchall())
print('FREE_RAM_MB', round(__import__('psutil').virtual_memory().available/1048576,1))

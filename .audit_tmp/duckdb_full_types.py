import json
import sys
import duckdb
conn=duckdb.connect()
conn.execute('SET enable_progress_bar=false')
rows=conn.execute('DESCRIBE SELECT * FROM read_csv_auto(?, sample_size=-1)', [sys.argv[1]]).fetchall()
print(json.dumps({row[0]: row[1] for row in rows}, ensure_ascii=True))

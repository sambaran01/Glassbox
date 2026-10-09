import duckdb
from pathlib import Path
source=Path('data/accepted_2007_to_2018Q4.csv').resolve()
connection=duckdb.connect()
connection.execute('SET enable_progress_bar=false')
try:
    connection.execute('SELECT count(*) FROM read_csv(?, auto_detect=true, header=true, delim=\',\', sample_size=100000)', [str(source)]).fetchone()
except duckdb.Error as exc:
    message=str(exc)
    Path('.audit_tmp/duckdb_exact_error.txt').write_text(message,encoding='utf-8')
    print('\n'.join(message.splitlines()[:18]))

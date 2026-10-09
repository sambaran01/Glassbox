import duckdb
from pathlib import Path
source=Path('data/accepted_2007_to_2018Q4.csv').resolve()
c=duckdb.connect(); c.execute('SET enable_progress_bar=false')
try:
    cursor=c.execute('SELECT id FROM read_csv(?, auto_detect=true, header=true, delim=\',\', sample_size=4096)',[str(source)])
    while cursor.fetchmany(10000): pass
except duckdb.Error as exc:
    message=str(exc)
    Path('.audit_tmp/duckdb_exact_error.txt').write_text(message,encoding='utf-8')
    print('\n'.join(message.splitlines()[:20]))
else:
    print('NO ERROR')

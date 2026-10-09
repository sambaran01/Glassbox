import duckdb
from pathlib import Path
p=Path('.audit_tmp/duckfoo.csv')
p.write_text('a,b\n1,x\n2,y\n',encoding='utf-8')
c=duckdb.connect()
for q in ['select * from read_csv(?, file_row_number=true)','select file_row_number from read_csv(?, auto_detect=true)']:
    try:
        cur=c.execute(q,[str(p)])
        print(q,cur.fetchall(),[x[0] for x in cur.description])
    except Exception as e:
        print(type(e).__name__,str(e)[:300])

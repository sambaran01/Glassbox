import json
from pathlib import Path
schema=json.loads(Path('.audit_tmp/real-home-v4/datasets/2f89496a5865a80909d4e429b70566ae72c33271eae7f561e80c7265aff791ef/schema.json').read_text(encoding='utf-8'))['columns']
strings=[x['name'] for x in schema if x['logical_type'].lower() in {'string','large_string'}]
print(len(strings)); print(json.dumps(strings,ensure_ascii=True))

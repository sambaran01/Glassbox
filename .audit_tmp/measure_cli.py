import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from benchmarks.harness import measure_subprocess
result = measure_subprocess(sys.argv[1:], cwd=Path.cwd(), sample_interval=0.05)
payload = result.as_dict()
Path('.audit_tmp/real_ingest_result.json').write_text(json.dumps(payload, ensure_ascii=True), encoding='utf-8')
print(json.dumps({key: payload[key] for key in ('wall_seconds','peak_rss_mb','peak_rss_mb_os','exit_code')}))
print('STDOUT_TAIL', payload['stdout_tail'][-4000:])
print('STDERR_TAIL', payload['stderr_tail'][-2000:])

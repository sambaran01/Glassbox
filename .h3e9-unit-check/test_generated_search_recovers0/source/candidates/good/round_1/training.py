import json
import sys
from pathlib import Path
out = Path(sys.argv[sys.argv.index('--out') + 1])
out.mkdir(parents=True, exist_ok=True)
(out / 'metrics.json').write_text(json.dumps({
    'validation': {'average_precision': 0.5},
}))
(out / 'run_info.json').write_text(json.dumps({
    'rows_used': 10,
    'hash_check': 'verified',
}))

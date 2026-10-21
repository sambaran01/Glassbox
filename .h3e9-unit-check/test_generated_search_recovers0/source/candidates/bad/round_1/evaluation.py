import json
import sys
from pathlib import Path
out = Path(sys.argv[sys.argv.index('--out') + 1])
metrics = {'validation': {'average_precision': 0.5}, 'test': {'average_precision': 0.5}}
(out / 'metrics.json').write_text(json.dumps(metrics))

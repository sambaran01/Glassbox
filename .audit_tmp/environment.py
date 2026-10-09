import importlib.metadata as m, json, platform, psutil, shutil, sys
from pathlib import Path
print(json.dumps({'python':sys.version.split()[0], 'platform':platform.platform(), 'packages':{p:m.version(p) for p in ['duckdb','pyarrow','numpy','pandas','scikit-learn','psutil']}, 'ram_total_gib':psutil.virtual_memory().total/1024**3, 'ram_available_gib':psutil.virtual_memory().available/1024**3, 'disk_free_gib':shutil.disk_usage(Path.cwd()).free/1024**3},indent=2))

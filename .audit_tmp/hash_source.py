import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from glassbox.ingest.hashing import source_sha256
print(source_sha256(Path(sys.argv[1])))

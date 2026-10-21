import os, time
from pathlib import Path
from scipy import sparse
_save = sparse.save_npz
def _blocked_save(*args, **kwargs):
    Path(os.environ['GLASSBOX_EXPORT_BARRIER']).write_text('ready')
    while True: time.sleep(0.01)
sparse.save_npz = _blocked_save

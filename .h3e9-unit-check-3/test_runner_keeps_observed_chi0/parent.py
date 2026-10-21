from pathlib import Path
import os
import subprocess
import sys
import time
subprocess.Popen([sys.executable, 'C:\\Users\\Lenovo\\Desktop\\Glassbox\\.h3e9-unit-check-3\\test_runner_keeps_observed_chi0\\child.py'])
while not Path('C:\\Users\\Lenovo\\Desktop\\Glassbox\\.h3e9-unit-check-3\\test_runner_keeps_observed_chi0\\child-ready').exists():
    time.sleep(0.01)
time.sleep(0.2)
Path('C:\\Users\\Lenovo\\Desktop\\Glassbox\\.h3e9-unit-check-3\\test_runner_keeps_observed_chi0\\allocate-now').touch()
os._exit(0)

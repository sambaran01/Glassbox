from pathlib import Path
import time
Path('C:\\Users\\Lenovo\\Desktop\\Glassbox\\.h3e9-unit-check-3\\test_runner_keeps_observed_chi0\\child-ready').write_text('ready')
while not Path('C:\\Users\\Lenovo\\Desktop\\Glassbox\\.h3e9-unit-check-3\\test_runner_keeps_observed_chi0\\allocate-now').exists():
    time.sleep(0.01)
data = bytearray(150 * 1024 * 1024)
for offset in range(0, len(data), 4096):
    data[offset] = 1
time.sleep(1)

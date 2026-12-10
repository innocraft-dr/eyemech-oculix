#!/bin/bash
set -euo pipefail
cd /home/oculix/oculix-robot
.venv/bin/python deploy/verify_service.py
sudo -n systemctl restart oculix.service
.venv/bin/python - <<'PY'
import json
import time
import urllib.request
deadline = time.monotonic() + 20
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen('http://127.0.0.1:5000/api/status', timeout=3) as response:
            state = json.load(response)
        if state['camera']['online']:
            break
    except OSError:
        pass
    time.sleep(0.25)
else:
    raise RuntimeError('Kamera nie uruchomiła się w ciągu 20 sekund')
assert state['camera']['online'], state
assert state['mode'] == 'preview' and state['hardware_active'] is False
print('PASS: restart usługi, kamera online, tryb podglądu, symulacja')
print(json.dumps(state['camera'], ensure_ascii=False))
PY
sudo -n systemctl is-enabled oculix.service
sudo -n systemctl is-active oculix.service
sudo -n journalctl -u oculix.service -n 16 --no-pager
sudo -n sshd -T | grep -E '^(pubkeyauthentication|passwordauthentication|kbdinteractiveauthentication|authenticationmethods) '
v4l2-ctl -d /dev/video0 --list-ctrls
vcgencmd get_throttled

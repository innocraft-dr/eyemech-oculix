#!/bin/bash
set -euo pipefail
cd /home/oculix/oculix-robot
mkdir -p build backups
stage="$(mktemp -d build/live-check.XXXXXX)"
tar -xzf oculix-live.tar.gz -C "$stage"
(
  cd "$stage"
  /home/oculix/oculix-robot/.venv/bin/python -m unittest discover -s tests -v
)
# End an old browser calibration session; no position commands are sent.
.venv/bin/python - <<'PY'
import json, re, urllib.request
base = 'http://127.0.0.1:5000'
html = urllib.request.urlopen(base, timeout=5).read().decode()
token = re.search(r'name="oculix-token" content="([^"]+)"', html).group(1)
request = urllib.request.Request(base + '/api/advanced', data=b'{"action":"stop"}',
    headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
with urllib.request.urlopen(request, timeout=5) as response:
    state = json.load(response)['state']
assert not state['armed'] and state['output'] == 'off'
print('Old calibration session stopped; PWM off.')
PY
backup="backups/before-live-$(date +%Y%m%d-%H%M%S).tar.gz"
items=(oculix_robot tests deploy README.md KALIBRACJA.md config.json config.example.json)
[ ! -f data/servo_profile.json ] || items+=(data/servo_profile.json)
tar -czf "$backup" "${items[@]}"
echo "Backup: $backup"
tar -xzf oculix-live.tar.gz
echo 'Live control installed. Activate with: sudo systemctl restart oculix'

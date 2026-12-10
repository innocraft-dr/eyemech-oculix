#!/bin/bash
set -euo pipefail
cd /home/oculix/oculix-robot
mkdir -p build backups
stage="$(mktemp -d build/voice-release.XXXXXX)"
tar -xzf oculix-voice.tar.gz -C "$stage"
(
  cd "$stage"
  /home/oculix/oculix-robot/.venv/bin/python -m unittest discover -s tests -q
)
backup="backups/before-voice-$(date +%Y%m%d-%H%M%S).tar.gz"
tar -czf "$backup" oculix_robot tests deploy README.md config.json config.example.json data/servo_profile.json
echo "Backup: $backup"
# End both kinds of motion session before changing a running release.
.venv/bin/python - <<'PY'
import json, re, urllib.request
base = 'http://127.0.0.1:5000'
with urllib.request.urlopen(base, timeout=5) as response:
    token = re.search(r'name="oculix-token" content="([^"]+)"', response.read().decode())[1]
for endpoint, data in (('/api/command', {'action': 'mode', 'mode': 'preview'}),
                       ('/api/advanced', {'action': 'stop'})):
    request = urllib.request.Request(base + endpoint, data=json.dumps(data).encode(),
              headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
    urllib.request.urlopen(request, timeout=5).close()
with urllib.request.urlopen(base + '/api/status', timeout=5) as response:
    state = json.load(response)
assert not state['hardware_active'] and not state['hardware_uncertain']
assert not state['power']['pending']
print('PWM is off; no position commands sent.')
PY
tar -xzf oculix-voice.tar.gz
.venv/bin/python - <<'PY'
import json
from pathlib import Path
from oculix_robot.settings import validate
path = Path('config.json')
config = json.loads(path.read_text())
defaults = json.loads(Path('config.example.json').read_text())['voice']
config['voice'] = {**defaults, **config.get('voice', {}), 'enabled': True}
validate(config)
temporary = path.with_suffix('.voice.tmp')
temporary.write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n')
temporary.replace(path)
PY
echo 'Voice installed. Restart oculix.service to activate.'

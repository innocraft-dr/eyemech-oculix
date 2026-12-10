#!/bin/bash
set -euo pipefail
cd /home/oculix/oculix-robot
mkdir -p build backups
stage="$(mktemp -d build/tracking-release.XXXXXX)"
tar -xzf oculix-tracking.tar.gz -C "$stage"
(
  cd "$stage"
  /home/oculix/oculix-robot/.venv/bin/python -m unittest discover -s tests -q
)
# Validate the merged configuration with the staged release before touching live code.
PYTHONPATH="$stage" .venv/bin/python - "$stage" <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from oculix_robot.settings import validate
config = json.loads(Path('config.json').read_text())
defaults = json.loads((Path(sys.argv[1]) / 'config.example.json').read_text())
for name in ('gain', 'deadzone', 'max_speed', 'prediction_seconds', 'prediction_degrees',
             'lookahead', 'horizontal_fov', 'vertical_fov', 'acquire_frames',
             'velocity_window', 'return_seconds', 'return_speed', 'blink_hold_seconds'):
    config['tracking'][name] = defaults['tracking'][name]
config['camera']['fixed_fps'] = True
config['vision']['fps'] = defaults['vision']['fps']
validate(config)
(Path(sys.argv[1]) / 'config.merged.json').write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n')
PY
backup="backups/before-tracking-$(date +%Y%m%d-%H%M%S).tar.gz"
tar -czf "$backup" oculix_robot tests deploy README.md config.json config.example.json data/servo_profile.json
echo "Backup: $backup"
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
tar -xzf oculix-tracking.tar.gz
mv "$stage/config.merged.json" config.json
.venv/bin/python - "$backup" <<'PY'
import json, sys, tarfile
from pathlib import Path
with tarfile.open(sys.argv[1]) as backup:
    assert backup.extractfile('data/servo_profile.json').read() == Path('data/servo_profile.json').read_bytes()
    previous = json.load(backup.extractfile('config.json'))
current = json.loads(Path('config.json').read_text())
for section in ('voice', 'servos', 'web'):
    assert current.get(section) == previous.get(section), section
for name in ('direction_x', 'direction_y', 'auto_blink', 'face_timeout'):
    assert current['tracking'][name] == previous['tracking'][name], name
print('Servo profile, voice, mapping, directions and web configuration preserved.')
PY
.venv/bin/python -m deploy.restart_owned_service
.venv/bin/python -m deploy.verify_robot
echo 'Tracking installed. The robot starts in preview mode.'

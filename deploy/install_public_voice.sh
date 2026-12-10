#!/bin/bash
set -euo pipefail
cd /home/oculix/oculix-robot
mkdir -p build backups
stage="$(mktemp -d build/public-voice-release.XXXXXX)"
tar -xzf oculix-public-voice.tar.gz -C "$stage"
(
  cd "$stage"
  /home/oculix/oculix-robot/.venv/bin/python -m unittest discover -s tests -q
)
backup="backups/before-public-voice-$(date +%Y%m%d-%H%M%S).tar.gz"
items=(oculix_robot tests deploy README.md config.json config.example.json data/servo_profile.json)
[[ -f data/voice/location.json ]] && items+=(data/voice/location.json)
[[ -f data/voice/volume.json ]] && items+=(data/voice/volume.json)
tar -czf "$backup" "${items[@]}"
echo "Backup: $backup"
.venv/bin/python - <<'PY'
import json, re, time, urllib.request
base = 'http://127.0.0.1:5000'
with urllib.request.urlopen(base, timeout=5) as response:
    token = re.search(r'name="oculix-token" content="([^"]+)"', response.read().decode())[1]
for endpoint, data in (('/api/voice', {'action': 'stop'}),
                       ('/api/command', {'action': 'mode', 'mode': 'preview'}),
                       ('/api/advanced', {'action': 'stop'})):
    request = urllib.request.Request(base + endpoint, data=json.dumps(data).encode(),
              headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
    urllib.request.urlopen(request, timeout=5).close()
for _ in range(20):
    with urllib.request.urlopen(base + '/api/voice', timeout=5) as response:
        if not json.load(response)['busy']:
            break
    time.sleep(0.2)
else:
    raise RuntimeError('Voice did not stop')
with urllib.request.urlopen(base + '/api/status', timeout=5) as response:
    state = json.load(response)
assert not state['hardware_active'] and not state['hardware_uncertain'] and not state['power']['pending']
PY
tar -xzf oculix-public-voice.tar.gz
.venv/bin/python - "$backup" <<'PY'
import json, sys, tarfile
from pathlib import Path
from oculix_robot.settings import validate
path = Path('config.json')
config = json.loads(path.read_text())
defaults = json.loads(Path('config.example.json').read_text())['voice']
for key in ('public_mode', 'greetings_enabled', 'auto_listen', 'system_volume', 'status_sounds', 'status_volume',
            'thinking_voice', 'thinking_voice_chance', 'thinking_motion', 'thinking_delay_ms', 'thinking_motion_percent',
            'utterance_merge_ms',
            'greeting_dwell', 'greeting_absence',
            'greeting_cooldown', 'greeting_quiet', 'history_idle_seconds', 'max_tokens',
            'online_enabled', 'online_label', 'online_url', 'online_model',
            'online_api_key_env', 'online_api_key_file', 'online_fallback_local',
            'internet_enabled', 'weather_enabled', 'knowledge_search_enabled', 'internet_timeout'):
    config['voice'][key] = defaults[key]
config['voice']['provider'] = 'local'
previous_model = config['voice'].get('model')
if previous_model == 'bielik-4.5b-v3-istruct-ungated-i1':
    config['voice']['model'] = defaults['model']
validate(config)
temporary = path.with_suffix('.public.tmp')
temporary.write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n')
temporary.replace(path)
with tarfile.open(sys.argv[1]) as backup:
    assert backup.extractfile('data/servo_profile.json').read() == Path('data/servo_profile.json').read_bytes()
    previous = json.load(backup.extractfile('config.json'))
for key in ('camera', 'tracking', 'vision', 'servos', 'web'):
    assert config[key] == previous[key], key
for key in ('llm_url', 'input_device', 'output_device', 'vosk_model', 'piper_model'):
    assert config['voice'][key] == previous['voice'][key], key
if previous['voice'].get('model') == 'bielik-4.5b-v3-istruct-ungated-i1':
    assert config['voice']['model'] == defaults['model']
else:
    assert config['voice']['model'] == previous['voice']['model']
print('Calibration, tracking, camera and audio device settings preserved; legacy local model migrated when applicable.')
PY
.venv/bin/python -m deploy.restart_owned_service
.venv/bin/python -m deploy.verify_robot
echo 'Public voice installed. Automatic listening starts with the service; Stop voice pauses it.'

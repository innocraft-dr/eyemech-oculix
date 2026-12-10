"""Play the three status cues on the real output, without moving any servos."""
import atexit
import json
from pathlib import Path
import re
import time
import urllib.request

from oculix_robot.voice import VoiceIO, voice_config


BASE = 'http://127.0.0.1:5000'


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return json.load(response)


with urllib.request.urlopen(BASE, timeout=5) as response:
    token = re.search(r'name="oculix-token" content="([^"]+)"', response.read().decode())[1]


def post(action):
    request = urllib.request.Request(BASE + '/api/voice', data=json.dumps({'action': action}).encode(),
        headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
    urllib.request.urlopen(request, timeout=5).close()


initial = get('/api/voice')
resume = initial['continuous']
if initial['busy']:
    post('stop')
    deadline = time.monotonic() + 6
    while get('/api/voice')['busy'] and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not get('/api/voice')['busy']
if resume:
    atexit.register(lambda: post('start'))

config = voice_config(json.loads(Path('config.json').read_text(encoding='utf-8')))
io = VoiceIO()
try:
    io.play_status(config, 'ready')
    time.sleep(0.35)
    io.play_status(config, 'heard')
    time.sleep(0.35)
    io.start_wait_status(config)
    time.sleep(3.2)
    io.stop_status()
finally:
    io.close()

status = get('/api/status')
assert not status['hardware_active'] and not status['hardware_uncertain']
print(json.dumps({'ready': 'played', 'heard': 'played', 'waiting_seconds': 3.2,
                  'status_volume': config['status_volume'],
                  'hardware_active': status['hardware_active']}), flush=True)

"""Live volume API and persistence check; does not play audio or control servos."""
import json
from pathlib import Path
import re
import time
import urllib.request

from oculix_robot import __version__


BASE = 'http://127.0.0.1:5000'


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return response.read().decode('utf-8')


html = get('/')
token = re.search(r'name="oculix-token" content="([^"]+)"', html)[1]
assert 'id="voice-volume"' in html and 'id="voice-volume-value"' in html


def state():
    return json.loads(get('/api/voice'))


def set_volume(value):
    request = urllib.request.Request(BASE + '/api/voice',
        data=json.dumps({'action': 'volume', 'volume': value}).encode(),
        headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
    with urllib.request.urlopen(request, timeout=5) as response:
        result = json.load(response)
    assert result['state']['volume'] == value


original = state()['volume']
probe = 40 if original != 40 else 45
try:
    set_volume(probe)
    saved = json.loads(Path('data/voice/volume.json').read_text())
    assert saved == {'volume': probe}
    assert state()['volume'] == probe
finally:
    set_volume(original)

deadline = time.monotonic() + 20
while True:
    status = json.loads(get('/api/status'))
    if status['camera']['online']:
        break
    if time.monotonic() >= deadline:
        raise AssertionError(status['camera'])
    time.sleep(0.5)
assert status['version'] == __version__
print(json.dumps({'version': status['version'], 'volume': state()['volume'],
                  'saved': json.loads(Path('data/voice/volume.json').read_text()),
                  'camera': status['camera']}, ensure_ascii=False), flush=True)

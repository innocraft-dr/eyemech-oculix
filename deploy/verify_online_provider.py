"""Read-only live check of the provider selector; never contacts an online model."""
import atexit
import json
import re
import time
import urllib.error
import urllib.request
from oculix_robot import __version__


BASE = 'http://127.0.0.1:5000'


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return response.read().decode('utf-8'), response.status


html, _ = get('/')
token = re.search(r'name="oculix-token" content="([^"]+)"', html)[1]
assert 'id="voice-provider"' in html
assert 'id="voice-location"' in html and 'id="voice-location-save"' in html
assert 'klucz API nie jest dostępny w panelu' in html

voice = json.loads(get('/api/voice')[0])
if voice['busy']:
    def post(action):
        request = urllib.request.Request(BASE + '/api/voice', data=json.dumps({'action': action}).encode(),
            headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
        urllib.request.urlopen(request, timeout=5).close()

    post('stop')
    deadline = time.monotonic() + 8
    while json.loads(get('/api/voice')[0])['busy']:
        if time.monotonic() >= deadline:
            raise AssertionError('Automatic listener did not stop')
        time.sleep(0.1)
    atexit.register(lambda: post('start'))
    voice = json.loads(get('/api/voice')[0])
providers = {item['id']: item for item in voice['providers']}
assert voice['provider'] == 'local'
assert providers['local']['configured'] is True
assert providers['online']['model'] == 'gpt-6-luna'
assert providers['online']['configured'] is False

request = urllib.request.Request(BASE + '/api/voice',
    data=json.dumps({'action': 'provider', 'provider': 'online'}).encode(),
    headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
try:
    urllib.request.urlopen(request, timeout=5)
    raise AssertionError('Online provider was accepted without a key')
except urllib.error.HTTPError as error:
    assert error.code == 400
    assert 'klucza API' in error.read().decode('utf-8')

deadline = time.monotonic() + 30
while True:
    status = json.loads(get('/api/status')[0])
    if status['camera']['online']:
        break
    if time.monotonic() >= deadline:
        raise AssertionError('Camera did not recover after restart')
    time.sleep(0.5)

assert status['version'] == __version__
assert status['hardware_active'] is False
assert status['hardware_uncertain'] is False
print(json.dumps({'version': status['version'], 'camera': status['camera'],
                  'provider': voice['provider'], 'online': providers['online'],
                  'hardware_active': status['hardware_active']}, ensure_ascii=False))

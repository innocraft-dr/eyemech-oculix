"""Verify that a known personal question bypasses the model and thinking performance."""
import atexit
import json
import re
import time
import urllib.request

from oculix_robot import __version__


BASE = 'http://127.0.0.1:5000'


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return json.load(response)


with urllib.request.urlopen(BASE, timeout=5) as response:
    token = re.search(r'name="oculix-token" content="([^"]+)"', response.read().decode())[1]


def post(**data):
    request = urllib.request.Request(BASE + '/api/voice', data=json.dumps(data).encode(),
        headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
    urllib.request.urlopen(request, timeout=5).close()


def wait_done(seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        state = get('/api/voice')
        if not state['busy']:
            return state
        time.sleep(0.05)
    raise AssertionError('Timeout')


initial = get('/api/voice')
resume = initial['continuous']
if initial['busy']:
    post(action='stop')
    wait_done(8)
    if resume:
        atexit.register(lambda: post(action='start'))

started = time.monotonic()
post(action='ask', text='Jak masz na imię?', speak=False)
result = wait_done()
elapsed = time.monotonic() - started
assert result['answer'] == 'Nazywam się Oculix.', result
assert not result['filtered'] and not result['error'], result
assert 'review_seconds' not in result['timings'], result['timings']
assert result['timings']['model_seconds'] < 1, result['timings']
assert elapsed < 2, elapsed
status = get('/api/status')
assert status['version'] == __version__ and status['camera']['online'], status
print(json.dumps({'version': __version__, 'answer': result['answer'],
                  'elapsed_seconds': round(elapsed, 2), 'timings': result['timings'],
                  'camera': status['camera']}, ensure_ascii=False), flush=True)

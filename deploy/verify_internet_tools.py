"""Live weather and Wikipedia check through the robot API; no audio or servo commands."""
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


def wait_done(seconds=120):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        current = get('/api/voice')
        if not current['busy']:
            assert not current['error'], current
            return current
        time.sleep(0.1)
    raise AssertionError('Timeout')


def ask(text):
    post(action='ask', text=text, speak=False)
    return wait_done()


initial = get('/api/voice')
resume = bool(initial.get('continuous'))
if initial['busy']:
    post(action='stop')
    wait_done(10)

try:
    post(action='clear')
    weather = ask('Jaka jest teraz pogoda w Opolu?')
    assert 'Opol' in weather['answer'], weather
    assert any(item.get('provider') == 'Open-Meteo' for item in weather['sources']), weather
    knowledge = ask('Poszukaj informacji o robotyce.')
    assert knowledge['answer'] and not knowledge['filtered'], knowledge
    assert any(item.get('provider') == 'Wikipedia' for item in knowledge['sources']), knowledge
    status = get('/api/status')
    assert status['version'] == __version__ and status['camera']['online'], status
    print(json.dumps({'version': __version__, 'weather': weather['answer'],
                      'weather_sources': weather['sources'], 'knowledge': knowledge['answer'],
                      'knowledge_sources': knowledge['sources'], 'camera': status['camera']},
                     ensure_ascii=False), flush=True)
finally:
    if not get('/api/voice')['busy']:
        post(action='clear')
    if resume:
        post(action='start')

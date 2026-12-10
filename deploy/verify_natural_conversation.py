"""Live natural-dialogue check through the robot API; no audio or servo commands."""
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


def wait_done(seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        current = get('/api/voice')
        if not current['busy']:
            assert not current['error'], current
            return current
        time.sleep(0.1)
    raise AssertionError('Timeout')


def ask(question):
    post(action='ask', text=question, speak=False)
    result = wait_done()
    assert not result['filtered'] and result['answer'], result
    assert 'Oczywiście' not in result['answer'] and '\n-' not in result['answer'], result['answer']
    print(json.dumps({'question': question, 'answer': result['answer'],
                      'timings': result['timings']}, ensure_ascii=False), flush=True)
    return result


initial = get('/api/voice')
if initial['busy']:
    post(action='stop')
    wait_done(8)
    atexit.register(lambda: post(action='start'))

post(action='clear')
try:
    assert ask('Test')['answer'] == 'Jasne, wszystko działa. O czym chcesz pogadać?'
    weather = ask('Jak dziś pogoda?')
    assert weather['sources'] and weather['sources'][0]['provider'] == 'Open-Meteo', weather
    assert ask('Jak się masz?')['answer'] == 'W porządku, dzięki. A jak u ciebie?'
    post(action='clear')
    first = ask('Mam jutro trudne kolokwium i trochę się stresuję.')
    second = ask('Masz jakiś pomysł, jak się za to zabrać?')
    assert len(first['history']) == 2 and len(second['history']) == 4
    assert second['model'] == 'google/gemma-2-9b'
finally:
    post(action='clear')

status = get('/api/status')
assert status['version'] == __version__ and status['camera']['online']
print(json.dumps({'version': status['version'], 'model': second['model'],
                  'camera': status['camera'], 'history_cleared': not get('/api/voice')['history']},
                 ensure_ascii=False), flush=True)

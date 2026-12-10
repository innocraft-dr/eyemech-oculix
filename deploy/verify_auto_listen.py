"""Verify automatic, warm continuous listening without moving servos or playing audio."""
import json
from pathlib import Path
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


def post(action):
    request = urllib.request.Request(BASE + '/api/voice', data=json.dumps({'action': action}).encode(),
        headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
    urllib.request.urlopen(request, timeout=5).close()


def wait_for(predicate, seconds=45):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        state = get('/api/voice')
        if predicate(state):
            return state
        if state['error']:
            raise AssertionError(state['error'])
        time.sleep(0.1)
    raise AssertionError(get('/api/voice'))


def recognizer_pids():
    found = []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            command = (entry / 'cmdline').read_bytes().replace(b'\0', b' ')
        except OSError:
            continue
        if b'oculix_robot.voice_io recognition_server' in command:
            found.append(int(entry.name))
    return found


def recorder_pids():
    found = []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            command = (entry / 'cmdline').read_bytes().replace(b'\0', b' ')
        except OSError:
            continue
        if command.startswith(b'arecord -q -D '):
            found.append(int(entry.name))
    return found


state = wait_for(lambda item: item['continuous'] and item['busy'] and item['state'] == 'listening')
first = recognizer_pids()
assert len(first) == 1, first
first_recorder = recorder_pids()
assert len(first_recorder) == 1, first_recorder
time.sleep(4)
state = wait_for(lambda item: item['state'] == 'listening')
assert recognizer_pids() == first, (first, recognizer_pids())
assert recorder_pids() == first_recorder, (first_recorder, recorder_pids())
assert state['input_level'] is None or 0 <= state['input_level'] <= 100

started = time.monotonic()
post('stop')
stopped = wait_for(lambda item: not item['busy'], 5)
assert stopped['state'] == 'idle' and not stopped['continuous']
stop_seconds = round(time.monotonic() - started, 2)

post('start')
resumed = wait_for(lambda item: item['continuous'] and item['state'] == 'listening')
status = get('/api/status')
assert status['version'] == __version__ and status['camera']['online']
assert not status['hardware_active'] and not status['hardware_uncertain']
print(json.dumps({'version': __version__, 'recognizer_pid_reused': first[0],
                  'recorder_pid_reused': first_recorder[0],
                  'input_level': state['input_level'], 'speech_detected': state['speech_detected'],
                  'stop_seconds': stop_seconds, 'resumed': resumed['state'],
                  'camera': status['camera'], 'hardware_active': status['hardware_active']},
                 ensure_ascii=False), flush=True)

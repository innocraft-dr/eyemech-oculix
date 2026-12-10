"""Audible live check of a waiting phrase and calibrated thinking eye gesture."""
import json
import re
import time
import urllib.request

from oculix_robot import __version__


BASE = 'http://127.0.0.1:5000'


with urllib.request.urlopen(BASE, timeout=5) as response:
    token = re.search(r'name="oculix-token" content="([^"]+)"', response.read().decode())[1]


def request(path, data=None, operator=''):
    headers = {'X-Oculix-Token': token}
    body = None
    if data is not None:
        headers['Content-Type'] = 'application/json'
        body = json.dumps(data).encode()
    if operator:
        headers['X-Oculix-Robot'] = operator
    with urllib.request.urlopen(urllib.request.Request(BASE + path, data=body, headers=headers), timeout=5) as response:
        return json.load(response)


def wait_voice(predicate, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        state = request('/api/voice')
        if predicate(state):
            return state
        time.sleep(0.05)
    raise AssertionError(request('/api/voice'))


initial = request('/api/voice')
resume = initial['continuous']
operator = ''
try:
    if initial['busy']:
        request('/api/voice', {'action': 'stop'})
        wait_voice(lambda state: not state['busy'])
    operator = request('/api/command', {'action': 'arm'})['operator']
    request('/api/command', {'action': 'mode', 'mode': 'tracking'}, operator)
    origin_status = request('/api/status', operator=operator)
    origin = {axis: origin_status['servos'][axis]['angle'] for axis in ('x', 'y')}
    request('/api/voice', {'action': 'ask', 'text':
            'Dlaczego niebo jest niebieskie? Odpowiedz w dwóch krótkich zdaniach.', 'speak': True})

    phrases, gestures, percentages, positions, active_during_gesture = [], [], [], [], False
    deadline, heartbeat = time.monotonic() + 90, 0
    result = None
    while time.monotonic() < deadline:
        now = time.monotonic()
        if now >= heartbeat:
            request('/api/command', {'action': 'heartbeat'}, operator)
            heartbeat = now + 0.35
        voice = request('/api/voice')
        status = request('/api/status', operator=operator)
        if voice.get('thinking_phrase') and voice['thinking_phrase'] not in phrases:
            phrases.append(voice['thinking_phrase'])
        if status.get('thinking_gesture') is not None:
            gestures.append(status['thinking_gesture'])
            percentages.append(status.get('thinking_gesture_percent'))
            active_during_gesture |= bool(status.get('hardware_active'))
            positions.append((status['servos']['x']['angle'], status['servos']['y']['angle']))
        if not voice['busy']:
            result = voice
            break
        time.sleep(0.05)
    assert result is not None and not result['error'], result
    assert gestures and active_during_gesture, (gestures, active_during_gesture)
    assert percentages and set(percentages) == {65}, percentages
    assert positions, 'Nie zarejestrowano pozycji gestu'
    max_vertical = max(abs(y - origin['y']) for x, y in positions)
    horizontal_span = max(x for x, y in positions) - min(x for x, y in positions)
    vertical_span = max(y for x, y in positions) - min(y for x, y in positions)
    expected_x = 0.65 * (origin_status['servos']['x']['max'] - origin_status['servos']['x']['min'])
    expected_y = 0.65 * (origin_status['servos']['y']['max'] - origin_status['servos']['y']['min'])
    # Allow a few degrees for 50 ms API sampling and integer PWM output while still
    # proving that the real mechanism traverses essentially the configured window.
    assert horizontal_span >= expected_x - 5, (expected_x, origin, positions)
    assert vertical_span >= expected_y - 5, (expected_y, origin, positions)
    status = request('/api/status', operator=operator)
    assert status['version'] == __version__ and status['camera']['online']
    print(json.dumps({'version': __version__, 'phrase': phrases[0] if phrases else '',
                      'gesture': gestures[0], 'origin': origin,
                      'configured_percent': percentages[0],
                      'expected_horizontal_span': round(expected_x, 1),
                      'expected_vertical_span': round(expected_y, 1),
                      'horizontal_span': round(horizontal_span, 1),
                      'vertical_span': round(vertical_span, 1),
                      'maximum_vertical_move': round(max_vertical, 1), 'answer': result['answer'],
                      'timings': result['timings'], 'camera': status['camera']},
                     ensure_ascii=False), flush=True)
finally:
    try:
        current = request('/api/voice')
        if current['busy']:
            request('/api/voice', {'action': 'stop'})
            wait_voice(lambda state: not state['busy'], 8)
        request('/api/voice', {'action': 'clear'})
    finally:
        if operator:
            request('/api/command', {'action': 'mode', 'mode': 'preview'}, operator)
        if resume:
            request('/api/voice', {'action': 'start'})

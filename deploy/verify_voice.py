"""Live conversation smoke test. --speak also plays a short answer on the robot."""
import argparse
import json
import re
import time
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--speak', action='store_true')
    parser.add_argument('--stop-check', action='store_true')
    args = parser.parse_args()
    base = 'http://127.0.0.1:5000'
    camera_samples = []

    def get(endpoint):
        with urllib.request.urlopen(base + endpoint, timeout=5) as response:
            return json.load(response)

    with urllib.request.urlopen(base, timeout=5) as response:
        token = re.search(r'name="oculix-token" content="([^"]+)"', response.read().decode())[1]

    def post(data):
        request = urllib.request.Request(base + '/api/voice', data=json.dumps(data).encode(),
                  headers={'Content-Type': 'application/json', 'X-Oculix-Token': token})
        urllib.request.urlopen(request, timeout=5).close()

    def finish(timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = get('/api/voice')
            camera_samples.append(get('/api/status')['camera'])
            if not state['busy']:
                assert not state['error'], state['error']
                return state
            time.sleep(0.3)
        post({'action': 'stop'})
        raise RuntimeError('Voice smoke test timed out')

    before = get('/api/status')
    assert not before['hardware_active']
    assert before['camera']['online'], before['camera']
    post({'action': 'check'})
    checked = finish(15)
    assert checked['model_online']
    started = time.monotonic()
    post({'action': 'ask', 'text': 'Odpowiedz jednym zdaniem: jaka jest stolica Polski?', 'speak': args.speak})
    answered = finish(150)
    assert 'warszaw' in answered['answer'].lower(), answered['answer']
    after = get('/api/status')
    report = {'model': answered['model'], 'question': answered['question'], 'answer': answered['answer'],
                      'seconds': round(time.monotonic() - started, 2), 'playback_completed': args.speak,
                      'microphones': checked['devices']['inputs'], 'camera_online': after['camera']['online'],
                      'servos_active': after['hardware_active'],
                      'camera_offline_samples': sum(not item['online'] for item in camera_samples),
                      'max_frame_age': max(item['age'] or 0 for item in camera_samples)}
    print(json.dumps(report, ensure_ascii=False), flush=True)
    assert after['camera']['online'] and not after['hardware_active'], report
    assert not report['camera_offline_samples'], report
    if args.stop_check:
        post({'action': 'test'})
        time.sleep(0.3)
        stop_started = time.monotonic()
        post({'action': 'stop'})
        stopped = finish(5)
        assert stopped['state'] == 'idle'
        print(json.dumps({'stop_seconds': round(time.monotonic() - stop_started, 2),
                          'state': stopped['state']}), flush=True)


if __name__ == '__main__':
    main()

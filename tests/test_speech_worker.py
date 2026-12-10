import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch
from oculix_robot.voice import Cancelled, VoiceIO
from oculix_robot.voice_io import status_pattern

SERVER = '''import json, os, sys, time
json.loads(sys.stdin.buffer.readline())
print(json.dumps({'ready': True}), flush=True)
for line in sys.stdin.buffer:
    job = json.loads(line)
    if job.get('text') == 'block':
        time.sleep(10)
    if job.get('job') == 'listen':
        print(json.dumps({'event': 'level', 'input_level': 17, 'speech_detected': True}), flush=True)
    if job.get('text') == 'recoverable':
        print(json.dumps({'error': 'arecord: audio open error: Device or resource busy'}), flush=True)
        continue
    print(json.dumps({'ok': True, 'pid': os.getpid()}), flush=True)
'''


class SpeechWorkerTests(unittest.TestCase):
    def setUp(self):
        self.io = VoiceIO()
        self.addCleanup(self.io.close)
        real_spawn = subprocess.Popen
        def spawn(command, **kwargs):
            return real_spawn([sys.executable, '-u', '-c', SERVER], **kwargs)
        self.launch = patch('oculix_robot.voice.subprocess.Popen', side_effect=spawn)
        self.launch.start()
        self.addCleanup(self.launch.stop)
        self.payload = {'config': {}, 'text': 'hello'}

    def test_preloaded_worker_reused_for_multiple_requests(self):
        self.io.preload({})
        first = self.io.run('speak', self.payload, threading.Event(), 5)
        second = self.io.run('synthesize', self.payload, threading.Event(), 5)
        self.assertEqual(first['pid'], second['pid'])
        self.assertTrue(self.io.speech_ready)

    def test_preloaded_recognizer_reused_for_multiple_utterances(self):
        levels = []
        self.io.level_callback = lambda level, speech: levels.append((level, speech))
        self.io.preload_recognition({})
        first = self.io.run('listen', {'config': {}}, threading.Event(), 5)
        second = self.io.run('listen', {'config': {}}, threading.Event(), 5)
        self.assertEqual(first['pid'], second['pid'])
        self.assertTrue(self.io.recognition_ready)
        self.assertEqual(levels, [(17, True), (17, True)])

    def test_status_patterns_are_valid_mono_pcm(self):
        for kind in ('ready', 'heard', 'waiting', 'stopped'):
            audio = status_pattern(kind, 18)
            self.assertGreater(len(audio), 1000)
            self.assertEqual(len(audio) % 2, 0)
        self.assertGreater(len(status_pattern('waiting', 18)), len(status_pattern('ready', 18)))
        with self.assertRaises(ValueError):
            status_pattern('unknown', 18)

    def test_stop_kills_blocked_worker_and_new_request_gets_fresh_process(self):
        first = self.io.run('speak', self.payload, threading.Event(), 5)
        cancel, errors = threading.Event(), []
        def blocked():
            try:
                self.io.run('speak', {**self.payload, 'text': 'block'}, cancel, 12)
            except Cancelled:
                errors.append('cancelled')
        thread = threading.Thread(target=blocked)
        thread.start()
        time.sleep(0.2)
        cancel.set()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, ['cancelled'])
        self.assertIsNone(self.io.speech_process)
        second = self.io.run('speak', self.payload, threading.Event(), 5)
        self.assertNotEqual(first['pid'], second['pid'])

    def test_stop_kills_blocked_recognizer_and_it_can_restart(self):
        first = self.io.run('listen', {'config': {}}, threading.Event(), 5)
        cancel, errors = threading.Event(), []

        def blocked():
            try:
                self.io.run('listen', {'config': {}, 'text': 'block'}, cancel, 12)
            except Cancelled:
                errors.append('cancelled')

        thread = threading.Thread(target=blocked)
        thread.start()
        time.sleep(0.2)
        cancel.set()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, ['cancelled'])
        self.assertIsNone(self.io.recognition_process)
        second = self.io.run('listen', {'config': {}}, threading.Event(), 5)
        self.assertNotEqual(first['pid'], second['pid'])

    def test_temporary_device_error_keeps_warm_recognizer_for_retry(self):
        with self.assertRaisesRegex(OSError, 'Device or resource busy'):
            self.io.run('listen', {'config': {}, 'text': 'recoverable'}, threading.Event(), 5)
        process = self.io.recognition_process
        self.assertIsNotNone(process)
        result = self.io.run('listen', {'config': {}}, threading.Event(), 5)
        self.assertEqual(result['pid'], process.pid)

    def test_close_rejects_restarting_the_worker(self):
        self.io.run('speak', self.payload, threading.Event(), 5)
        self.io.run('listen', {'config': {}}, threading.Event(), 5)
        self.io.close()
        with self.assertRaises(Cancelled):
            self.io.run('speak', self.payload, threading.Event(), 5)
        with self.assertRaises(Cancelled):
            self.io.run('listen', {'config': {}}, threading.Event(), 5)
        self.assertIsNone(self.io.speech_process)
        self.assertIsNone(self.io.recognition_process)


if __name__ == '__main__':
    unittest.main()

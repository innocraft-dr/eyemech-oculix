import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from oculix_robot.voice import VoiceControl, voice_config
from oculix_robot.voice_io import api_key, llm
from test_voice import FakeIO


class ApiHandler(BaseHTTPRequestHandler):
    requests = []

    def do_GET(self):
        self.requests.append((self.path, self.headers, None))
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps({'data': [{'id': 'gpt-test'}]}).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.requests.append((self.path, self.headers, body))
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps({'choices': [{'message': {'content': 'Warszawa.'},
                                                   'finish_reason': 'stop'}],
                                     'usage': {'prompt_tokens': 12, 'completion_tokens': 3}}).encode())

    def log_message(self, *args):
        pass


class OnlineApiTests(unittest.TestCase):
    def setUp(self):
        ApiHandler.requests = []
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), ApiHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.config = {'llm_url': f'http://127.0.0.1:{self.server.server_port}/v1', 'model': 'gpt-test',
                       'system_prompt': 'system', 'max_tokens': 120, 'llm_timeout': 5,
                       'api_key_env': 'OCULIX_TEST_API_KEY', 'api_key_file': '',
                       'requires_api_key': True, 'openai_official': True}

    def test_official_compatible_request_keeps_key_in_header_and_uses_current_limits(self):
        with patch.dict(os.environ, {'OCULIX_TEST_API_KEY': 'secret-test-key'}, clear=False):
            result = llm(self.config, [{'role': 'user', 'content': 'Stolica?'}])
        path, headers, body = ApiHandler.requests[-1]
        self.assertEqual(path, '/v1/chat/completions')
        self.assertEqual(headers['Authorization'], 'Bearer secret-test-key')
        self.assertNotIn('secret-test-key', json.dumps(body))
        self.assertEqual(body['max_completion_tokens'], 120)
        self.assertEqual(body['reasoning_effort'], 'none')
        self.assertFalse(body['store'])
        self.assertNotIn('temperature', body)
        self.assertEqual(result['usage']['completion_tokens'], 3)

    def test_models_endpoint_and_missing_key(self):
        with patch.dict(os.environ, {'OCULIX_TEST_API_KEY': 'secret-test-key'}, clear=False):
            self.assertEqual(llm(self.config)['models'], ['gpt-test'])
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, 'Brak klucza'):
                llm(self.config, [{'role': 'user', 'content': 'test'}])

    def test_local_model_uses_low_temperature_for_stable_answers(self):
        local = {**self.config, 'requires_api_key': False, 'openai_official': False}
        llm(local, [{'role': 'user', 'content': 'test'}])
        self.assertEqual(ApiHandler.requests[-1][2]['temperature'], 0.2)

    @unittest.skipUnless(os.name == 'posix', 'permission check is enforced on the robot')
    def test_secret_file_must_not_be_group_readable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'key'
            path.write_text('secret-test-key')
            path.chmod(0o644)
            with self.assertRaisesRegex(RuntimeError, '600'):
                api_key({**self.config, 'api_key_file': str(path), 'api_key_env': 'MISSING'})


class ProviderSelectionTests(unittest.TestCase):
    def create(self, io=None, key=True, **voice):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        if key:
            Path(directory.name, 'online-key').write_text('secret-test-key')
        control = VoiceControl({'voice': {'enabled': True, 'online_api_key_file': 'online-key',
                                          'online_api_key_env': 'OCULIX_TEST_NEVER_SET', **voice}},
                               directory.name, io or FakeIO())
        self.addCleanup(control.close)
        return control

    def test_selection_clears_history_and_uses_online_for_answer_and_review(self):
        control = self.create()
        control.history = [{'role': 'user', 'content': 'old'}]
        control.command('provider', provider='online')
        self.assertEqual(control.state()['history'], [])
        self.assertEqual(control.state()['provider'], 'online')
        control.command('ask', 'Jaka jest stolica Polski?', False)
        control.worker.join(2)
        calls = [(job, payload['config']['provider_id']) for job, payload in control.io.calls
                 if job in ('ask', 'review')]
        self.assertEqual(calls, [('ask', 'online'), ('review', 'online')])
        self.assertEqual(control.state()['provider_used'], 'online')

    def test_missing_key_disables_and_rejects_online_option(self):
        control = self.create(key=False)
        self.assertFalse(next(item for item in control.state()['providers'] if item['id'] == 'online')['configured'])
        with self.assertRaisesRegex(ValueError, 'klucza API'):
            control.command('provider', provider='online')

    def test_stale_online_selection_starts_locally_when_online_is_disabled(self):
        control = self.create(provider='online', online_enabled=False)
        self.assertEqual(control.state()['provider'], 'local')
        self.assertFalse(next(item for item in control.state()['providers'] if item['id'] == 'online')['configured'])

    def test_online_failure_falls_back_to_local_and_reports_it(self):
        io = FakeIO()
        original = io.run
        def fail_online(job, payload, cancel, timeout):
            if job == 'ask' and payload['config']['provider_id'] == 'online':
                raise OSError('offline')
            return original(job, payload, cancel, timeout)
        with patch.object(io, 'run', side_effect=fail_online):
            control = self.create(io=io)
            control.command('provider', provider='online')
            control.command('ask', 'Jaka jest stolica Polski?', False)
            control.worker.join(2)
            state = control.state()
            self.assertEqual(state['answer'], 'Stolicą Polski jest Warszawa.')
            self.assertEqual(state['provider'], 'online')
            self.assertEqual(state['provider_used'], 'local')
            self.assertTrue(state['provider_fallback'])

    def test_provider_configuration_validation(self):
        for values in ({'provider': 'cloud'}, {'online_url': 'http://api.example.com/v1'},
                       {'online_api_key_env': 'bad-name'}, {'online_api_key_file': '../key'},
                       {'online_enabled': 'yes'}):
            with self.assertRaises(ValueError):
                voice_config({'voice': values})


if __name__ == '__main__':
    unittest.main()

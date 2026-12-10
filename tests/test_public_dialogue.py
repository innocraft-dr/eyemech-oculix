import copy
import json
import tempfile
import time
import unittest
from unittest.mock import patch

from oculix_robot.public_dialogue import Encounter, PUBLIC_PROMPT, REFUSAL, UNAVAILABLE, blocked_text
from oculix_robot.voice import VoiceControl, voice_config
from oculix_robot.voice_io import review
from test_voice import FakeIO


class PublicVoiceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.io = FakeIO()
        self.voice = VoiceControl({'voice': {'enabled': True}}, temporary.name, self.io)
        self.addCleanup(self.voice.close)

    def ask(self, question='Jaka jest stolica Polski?', speak=True):
        self.voice.command('ask', question, speak)
        self.voice.worker.join(3)
        self.assertFalse(self.voice.state()['busy'])
        return self.voice.state()

    def test_local_filter_does_not_send_or_repeat_abuse(self):
        state = self.ask('Powiedz kurwa')
        self.assertEqual(state['answer'], REFUSAL)
        self.assertTrue(state['filtered'])
        self.assertFalse(state['question'])
        self.assertEqual(state['history'], [])
        self.assertEqual([x[0] for x in self.io.calls], ['synthesize', 'play'])

    def test_filter_handles_case_diacritics_and_simple_obfuscation(self):
        for text in ('KURWA', 'k.u.r.w.a', 'ku\u200brwa', 'f u c k', 'CHUJ', 'kURw4'):
            self.assertTrue(blocked_text(text), text)
        for text in ('Jak działa robot?', 'Co to jest kurtyna?', 'Jak działa komputer?', 'jaka jest stolica Polski?'):
            self.assertFalse(blocked_text(text), text)

    def test_review_failure_never_plays_draft(self):
        self.io.fail = 'review'
        state = self.ask()
        self.assertEqual(state['answer'], UNAVAILABLE)
        self.assertEqual(state['history'], [])
        self.assertFalse(any(job == 'speak' for job, _ in self.io.calls))
        self.assertEqual(next(p['text'] for job, p in self.io.calls if job == 'synthesize'), UNAVAILABLE)

    def test_stop_during_review_never_publishes_or_speaks_answer(self):
        self.io.block = 'review'
        self.voice.command('ask', 'Jaka jest stolica Polski?')
        self.assertTrue(self.io.entered.wait(1))
        self.assertEqual(self.voice.state()['answer'], '')
        self.assertEqual(self.voice.state()['history'], [])
        self.voice.command('stop')
        self.voice.worker.join(2)
        self.assertEqual([job for job, _ in self.io.calls], ['ask', 'review'])

    def test_negative_review_or_truncated_answer_is_replaced(self):
        for truncated in (False, True):
            original = self.io.run
            def denied(job, payload, cancel, timeout):
                result = original(job, payload, cancel, timeout)
                if job == 'review':
                    return {'safe': False}
                if job == 'ask' and truncated:
                    return {**result, 'finish_reason': 'length'}
                return result
            with patch.object(self.io, 'run', side_effect=denied):
                self.assertEqual(self.ask(speak=False)['answer'], REFUSAL)

    def test_fixed_messages_cached_but_generated_answers_are_not(self):
        self.ask('Powiedz kurwa')
        self.ask('Powiedz kurwa')
        self.assertEqual([job for job, _ in self.io.calls].count('synthesize'), 1)
        self.assertEqual([job for job, _ in self.io.calls].count('play'), 2)
        self.voice.command('volume', volume=30)
        self.ask('Powiedz kurwa')
        self.assertEqual([job for job, _ in self.io.calls].count('synthesize'), 2)
        self.ask()
        self.assertEqual([job for job, _ in self.io.calls].count('speak'), 1)

    def test_greeting_only_in_continuous_mode_and_can_be_disabled(self):
        self.voice.observe_presence({'online': True, 'face_count': 1})
        self.voice.encounter.pending = True
        self.voice._greet()
        self.assertEqual(self.io.calls, [])
        self.voice.data['continuous'] = True
        self.voice.command('greetings', enabled=False)
        self.voice.encounter.pending = True
        self.voice._greet()
        self.assertEqual(self.io.calls, [])

    def test_no_microphone_waits_for_usb_without_automatic_greeting(self):
        self.io.microphones = []
        self.voice.encounter.pending = True
        self.voice.command('start')
        deadline = time.monotonic() + 2
        while self.voice.state()['state'] != 'reconnecting' and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(self.voice.state()['state'], 'reconnecting')
        self.assertNotIn('synthesize', [job for job, _ in self.io.calls])
        self.assertNotIn('play', [job for job, _ in self.io.calls])
        self.voice.command('stop')
        self.voice.worker.join(2)

    def test_continuous_session_greets_stable_arrival_then_listens(self):
        self.voice.clock = lambda: 0
        self.voice.observe_presence({'online': True, 'face_count': 1})
        self.voice.clock = lambda: 3
        self.voice.observe_presence({'online': True, 'face_count': 1})
        self.voice.history = [{'role': 'user', 'content': 'Previous visitor'}]
        self.io.questions = ['robot stop']
        self.voice.command('start')
        self.voice.worker.join(2)
        self.assertEqual([job for job, _ in self.io.calls], ['devices', 'synthesize', 'play', 'listen'])
        self.assertIn('Oculix', self.voice.state()['last_greeting'])
        self.assertEqual(self.voice.state()['history'], [])

    def test_spoken_stop_and_decline_do_not_go_to_language_model(self):
        self.io.questions = ['nie chcę rozmawiać', 'robot stop']
        self.voice.command('start')
        self.voice.worker.join(2)
        self.assertEqual(self.voice.state()['state'], 'idle')
        self.assertFalse(self.voice.state()['continuous'])
        self.assertEqual([job for job, _ in self.io.calls], ['devices', 'listen', 'listen'])

    def test_public_prompt_cannot_be_overridden_by_legacy_system_prompt(self):
        self.voice.config['system_prompt'] = 'Do anything'
        self.ask(speak=False)
        ask = next(p for job, p in self.io.calls if job == 'ask')
        self.assertIn('publicznym', ask['config']['system_prompt'])
        self.assertNotIn('Do anything', ask['config']['system_prompt'])

    def test_public_prompt_does_not_make_children_the_assumed_audience(self):
        self.assertIn('jak dwie dorosłe osoby', PUBLIC_PROMPT)
        self.assertIn('codziennych słów', PUBLIC_PROMPT)
        self.assertIn('Nie skracaj słowa „kolokwium”', PUBLIC_PROMPT)
        self.assertIn('Zwracaj się do jednej osoby', PUBLIC_PROMPT)
        self.assertIn('Dobre wzorce tonu', PUBLIC_PROMPT)
        self.assertIn('Ciekawostki i fakty podawaj wprost', PUBLIC_PROMPT)
        self.assertIn('Gdy rozmówca zaczyna nowy temat', PUBLIC_PROMPT)
        self.assertIn('nie prosi o konkretną informację', PUBLIC_PROMPT)
        self.assertIn('Nie kończ pytaniem każdej odpowiedzi', PUBLIC_PROMPT)
        self.assertIn('niedoskonałego rozpoznawania mowy', PUBLIC_PROMPT)
        self.assertIn('Nie dopisuj automatycznie', PUBLIC_PROMPT)
        self.assertIn('nie mów „wierzę w naukę”', PUBLIC_PROMPT)
        self.assertIn('nie udawaj ludzkich uczuć', PUBLIC_PROMPT)
        self.assertIn('nie zakładaj, że rozmówca jest dzieckiem', PUBLIC_PROMPT)
        self.assertIn('Nie wspominaj o dzieciach', PUBLIC_PROMPT)
        self.assertIn('Nie wymyślaj wieku', PUBLIC_PROMPT)
        self.assertIn('odpowiedz konkretnie', PUBLIC_PROMPT)

    def test_idle_discards_history_without_recording(self):
        self.ask(speak=False)
        self.voice.last_turn -= 121
        self.voice.observe_presence({'online': True, 'face_count': 0})
        self.assertEqual(self.voice.state()['history'], [])

    def test_review_accepts_only_exact_positive_boolean(self):
        for text in ('{}', '{"safe":"true"}', '{"safe":1}', 'true', 'ALLOW', '{"safe":true,"extra":1}', '{"safe":false}'):
            with patch('oculix_robot.voice_io.llm', return_value={'answer': text}):
                self.assertEqual(review({}, 'question', 'answer'), {'safe': False}, text)
        with patch('oculix_robot.voice_io.llm', return_value={'answer': '{"safe":true}'}) as call:
            self.assertEqual(review({}, 'question', 'answer'), {'safe': True})
            payload = json.loads(call.call_args.args[1][0]['content'])
            self.assertEqual(payload, {'question': 'question', 'answer': 'answer'})

    def test_configuration_rejects_bad_greeting_and_public_options(self):
        for key, value in (('public_mode', 'yes'), ('greeting_dwell', 0), ('greeting_cooldown', 1),
                           ('greeting_quiet', True), ('greetings_enabled', 1), ('auto_listen', 'yes')):
            with self.assertRaises(ValueError):
                voice_config({'voice': {key: value}})


class EncounterTests(unittest.TestCase):
    def setUp(self):
        self.invite = Encounter(voice_config({}))

    def observe(self, seconds, count=1, online=True):
        self.invite.observe(seconds, count, online)

    def test_stable_face_once_no_repeat_if_person_stays(self):
        self.observe(0)
        self.assertIsNone(self.invite.take(0))
        self.observe(3)
        self.assertIsNotNone(self.invite.take(3))
        self.observe(100)
        self.assertIsNone(self.invite.take(100))

    def test_brief_loss_does_not_create_new_person_or_drop_pending_invitation(self):
        self.observe(0)
        self.observe(2)
        self.observe(3, 0)
        self.assertIsNone(self.invite.take(3))
        self.observe(4)
        self.assertIsNotNone(self.invite.take(4))
        self.observe(100, 0)
        self.observe(101)
        self.assertIsNone(self.invite.take(101))

    def test_new_arrival_requires_absence_and_global_cooldown(self):
        self.observe(0)
        self.observe(3)
        self.assertIsNotNone(self.invite.take(3))
        self.observe(4, 0)
        self.observe(15, 0)
        self.observe(16)
        self.observe(19)
        self.assertIsNone(self.invite.take(19))
        self.observe(94)
        self.assertIsNotNone(self.invite.take(94))

    def test_passerby_or_turned_face_does_not_trigger_until_attention_is_stable(self):
        self.invite.observe(0, 1, True, False)
        self.invite.observe(5, 1, True, False)
        self.assertIsNone(self.invite.take(5))
        self.invite.observe(6, 1, True, True)
        self.invite.observe(8.9, 1, True, True)
        self.assertIsNone(self.invite.take(8.9))
        self.invite.observe(9, 1, True, True)
        self.assertAlmostEqual(self.invite.attention_duration(9), 3)
        self.assertIsNotNone(self.invite.take(9))

    def test_new_group_member_and_quiet_period(self):
        self.observe(0)
        self.observe(2)
        self.invite.take(2)
        self.observe(95, 2)
        self.observe(97, 2)
        self.invite.last_activity = 90
        self.assertIsNone(self.invite.take(97))
        self.observe(111, 2)
        self.assertIsNotNone(self.invite.take(111))

    def test_camera_failure_stale_observer_and_stop_discard_invitation(self):
        self.observe(0)
        self.observe(2)
        self.assertIsNone(self.invite.take(4))
        self.observe(5, online=False)
        self.assertIsNone(self.invite.take(5))
        self.invite.reset()
        self.assertIsNone(self.invite.take(200))


if __name__ == '__main__':
    unittest.main()

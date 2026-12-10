import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from oculix_robot.voice import (Cancelled, VoiceControl, VoiceIO, configure_output_mixer,
                                expand_roman_centuries, knowledge_request, repair_transcript,
                                roman_integer, speech_text, stop_voice_command, tts_text,
                                voice_config, weather_request)
from oculix_robot.voice_io import llm, devices, knowledge, recoverable_capture_error, weather


class FakeIO:
    def __init__(self):
        self.calls = []
        self.questions = ["Jaka jest stolica Polski?"]
        self.fail = None
        self.block = None
        self.listen_failures = 0
        self.entered = threading.Event()
        self.microphones = [{"id": "plughw:CARD=USB,DEV=0", "label": "USB"}]

    def run(self, job, payload, cancel, timeout):
        self.calls.append((job, payload))
        if job == self.block:
            self.entered.set()
            cancel.wait(3)
            raise Cancelled()
        if job == self.fail:
            raise OSError("Testowa awaria " + job)
        if job == "devices":
            return {"inputs": self.microphones, "outputs": []}
        if job == "listen":
            if self.listen_failures:
                self.listen_failures -= 1
                raise OSError('arecord: audio open error: Device or resource busy')
            return {"text": self.questions.pop(0), 'input_level': 18, 'speech_detected': True}
        if job == "ask":
            return {"answer": "Stolicą Polski jest Warszawa."}
        if job == 'weather':
            return {'answer': f"W miejscowości {payload['location']} jest teraz 12 stopni, odczuwalnie 11. Jest pochmurno.",
                    'sources': [{'title': 'Open-Meteo — pogoda', 'url': 'https://open-meteo.com/',
                                 'provider': 'Open-Meteo'}]}
        if job == 'knowledge':
            return {'context': 'Robotyka: dziedzina nauki zajmująca się robotami.',
                    'sources': [{'title': 'Robotyka', 'url': 'https://pl.wikipedia.org/wiki/Robotyka',
                                 'provider': 'Wikipedia'}]}
        if job == 'review':
            return {'safe': True}
        if job == 'synthesize':
            Path(payload['filename']).write_bytes(b'fake wave')
        return {"ok": True}


class CueIO(FakeIO):
    def __init__(self):
        super().__init__()
        self.cues = []

    def play_status(self, config, kind):
        self.cues.append(('play', kind))

    def start_wait_status(self, config):
        self.cues.append(('wait', 'start'))

    def stop_status(self):
        self.cues.append(('wait', 'stop'))


class ThinkingIO(FakeIO):
    def __init__(self):
        super().__init__()
        self.ask_started = threading.Event()
        self.ask_release = threading.Event()
        self.phrase_started = threading.Event()
        self.phrases = []
        self.wait_tones = 0
        self.finished = 0

    def run(self, job, payload, cancel, timeout):
        if job == 'ask':
            self.calls.append((job, payload))
            self.ask_started.set()
            while not self.ask_release.wait(0.02):
                if cancel.is_set():
                    raise Cancelled()
            return {'answer': 'Stolicą Polski jest Warszawa.'}
        return super().run(job, payload, cancel, timeout)

    def start_thinking_voice(self, config, text):
        self.phrases.append(text)
        self.phrase_started.set()

    def start_wait_status(self, config):
        self.wait_tones += 1
        self.phrase_started.set()

    def finish_wait_status(self):
        self.finished += 1

    def stop_status(self):
        pass


class ThinkingMotion:
    def __init__(self):
        self.started = []
        self.stopped = 0

    def start_thinking(self, variant, percent):
        self.started.append((variant, percent))
        return True

    def stop_thinking(self):
        self.stopped += 1
        return True


class FirstChoice:
    @staticmethod
    def choice(values):
        return values[0]


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.io = FakeIO()
        self.voice = VoiceControl({"voice": {"enabled": True}}, self.directory.name, self.io)
        self.addCleanup(self.voice.close)

    def finish(self):
        self.voice.worker.join(3)
        self.assertFalse(self.voice.state()["busy"])
        return self.voice.state()

    def test_startup_does_not_record_or_contact_model(self):
        self.assertEqual(self.io.calls, [])
        self.assertEqual(self.voice.state()["state"], "idle")

    def test_text_question_without_microphone_or_audio(self):
        self.io.microphones = []
        self.voice.command("ask", "  Jaka jest stolica Polski?  ", speak=False)
        state = self.finish()
        self.assertEqual([job for job, _ in self.io.calls], ["ask", 'review'])
        self.assertEqual(state["answer"], "Stolicą Polski jest Warszawa.")
        self.assertEqual(len(state["history"]), 2)

    def test_failed_model_does_not_poison_history(self):
        self.io.fail = "ask"
        self.voice.command("ask", "Pytanie", False)
        state = self.finish()
        self.assertEqual(state["history"], [])
        self.assertEqual(state["state"], "error")

    def test_audio_failure_keeps_answer_and_history(self):
        self.io.fail = "speak"
        self.voice.command("ask", "Pytanie")
        state = self.finish()
        self.assertTrue(state["answer"])
        self.assertEqual(len(state["history"]), 2)
        self.assertIn("speak", state["error"])

    def test_missing_microphone_is_reported_without_opening_capture(self):
        self.io.microphones = []
        self.voice.command("listen")
        state = self.finish()
        self.assertIn("mikrofon", state["error"])
        self.assertEqual([job for job, _ in self.io.calls], ["devices"])

    def test_capture_finishes_before_model_and_speaker_start(self):
        self.voice.command("listen")
        state = self.finish()
        self.assertEqual([job for job, _ in self.io.calls], ["devices", "listen", "ask", 'review', 'speak'])
        self.assertEqual(state['input_level'], 18)
        self.assertTrue(state['speech_detected'])

    def test_stop_cancels_pending_answer_and_prevents_playback(self):
        self.io.block = "ask"
        self.voice.command("ask", "Pytanie")
        self.assertTrue(self.io.entered.wait(1))
        with self.assertRaises(BlockingIOError):
            self.voice.command("ask", "Drugie pytanie")
        self.voice.command("stop")
        state = self.finish()
        self.assertEqual(state["state"], "idle")
        self.assertEqual(state["history"], [])
        self.assertNotIn("speak", [job for job, _ in self.io.calls])

    def test_continuous_conversation_does_not_require_a_wake_word(self):
        self.io.questions = ["jaka jest stolica Polski"]
        self.io.block = "speak"
        self.voice.command("start")
        self.assertTrue(self.io.entered.wait(2))
        self.assertEqual(self.voice.state()["question"], "jaka jest stolica Polski")
        self.assertEqual(len([job for job, _ in self.io.calls if job == "ask"]), 1)
        self.voice.command("stop")
        self.finish()

    def test_continuous_audio_cues_confirm_capture_and_waiting(self):
        io = CueIO()
        io.block = 'ask'
        voice = VoiceControl({'voice': {'enabled': True, 'thinking_voice': False,
                                        'thinking_delay_ms': 300}}, self.directory.name, io)
        self.addCleanup(voice.close)
        voice.command('start')
        self.assertTrue(io.entered.wait(1))
        time.sleep(0.4)
        self.assertEqual(io.cues[:2], [('play', 'ready'), ('play', 'heard')])
        self.assertIn(('wait', 'start'), io.cues)
        state = voice.state()
        self.assertTrue(state['utterance_received'])
        listen = next(payload for job, payload in io.calls if job == 'listen')
        self.assertEqual(listen['idle_seconds'], 4)
        voice.command('stop')
        voice.worker.join(2)

    def test_slow_answers_use_different_phrases_and_eye_gestures(self):
        io, motion = ThinkingIO(), ThinkingMotion()
        voice = VoiceControl({'voice': {'enabled': True, 'thinking_delay_ms': 300,
                                        'thinking_motion_percent': 65}},
                             self.directory.name, io, motion=motion, random_source=FirstChoice())
        self.addCleanup(voice.close)
        for question in ('Pierwsze pytanie', 'Drugie pytanie', 'Trzecie pytanie'):
            io.ask_started.clear()
            io.ask_release.clear()
            io.phrase_started.clear()
            voice.command('ask', question)
            self.assertTrue(io.ask_started.wait(1))
            self.assertTrue(io.phrase_started.wait(1))
            self.assertTrue(voice.state()['thinking_motion'])
            io.ask_release.set()
            voice.worker.join(2)
            self.assertFalse(voice.state()['busy'])
        self.assertEqual(len(io.phrases), 2)
        self.assertNotEqual(io.phrases[0], io.phrases[1])
        self.assertEqual(io.wait_tones, 1)
        self.assertEqual(motion.started, [(0, 65), (1, 65), (0, 65)])
        self.assertGreaterEqual(io.finished, 3)
        self.assertFalse(voice.state()['thinking_motion'])

    def test_stop_before_thinking_delay_prevents_late_voice_and_motion(self):
        io, motion = ThinkingIO(), ThinkingMotion()
        voice = VoiceControl({'voice': {'enabled': True, 'thinking_delay_ms': 300}},
                             self.directory.name, io, motion=motion, random_source=FirstChoice())
        self.addCleanup(voice.close)
        voice.command('ask', 'Pytanie')
        self.assertTrue(io.ask_started.wait(1))
        voice.command('stop')
        voice.worker.join(2)
        time.sleep(0.35)
        self.assertEqual(io.phrases, [])
        self.assertEqual(motion.started, [])

    def test_known_identity_answer_skips_model_review_and_thinking_performance(self):
        io, motion = ThinkingIO(), ThinkingMotion()
        voice = VoiceControl({'voice': {'enabled': True, 'thinking_delay_ms': 300}},
                             self.directory.name, io, motion=motion, random_source=FirstChoice())
        self.addCleanup(voice.close)
        voice.command('ask', 'Jak masz na imię?')
        voice.worker.join(2)
        time.sleep(0.35)
        self.assertEqual(voice.state()['answer'], 'Nazywam się Oculix.')
        self.assertEqual([job for job, _ in io.calls], ['speak'])
        self.assertEqual(io.phrases, [])
        self.assertEqual(motion.started, [])

    def test_continuous_listener_recovers_from_temporary_usb_audio_error(self):
        self.io.listen_failures = 1
        self.io.block = 'speak'
        self.voice.command('start')
        self.assertTrue(self.io.entered.wait(2))
        state = self.voice.state()
        self.assertEqual(state['state'], 'speaking')
        self.assertEqual(state['error'], '')
        self.assertEqual([job for job, _ in self.io.calls].count('listen'), 2)
        self.voice.command('stop')
        self.finish()

    def test_spoken_stop_ends_continuous_listening_without_model(self):
        for phrase in ('stop głosu', 'stop głos', 'stop głosów', 'zatrzymaj nasłuchiwanie',
                       'wyłącz nasłuch', 'proszę przestań słuchać', 'koniec rozmowy'):
            io = CueIO()
            io.questions = [phrase]
            voice = VoiceControl({'voice': {'enabled': True}}, self.directory.name, io)
            self.addCleanup(voice.close)
            voice.command('start')
            voice.worker.join(2)
            state = voice.state()
            self.assertFalse(state['continuous'], phrase)
            self.assertEqual([job for job, _ in io.calls], ['devices', 'listen'])
            self.assertIn(('play', 'stopped'), io.cues)

    def test_configured_autostart_begins_listening_without_panel(self):
        io = FakeIO()
        io.block = 'listen'
        voice = VoiceControl({'voice': {'enabled': True, 'auto_listen': True}}, self.directory.name, io)
        self.addCleanup(voice.close)
        self.assertTrue(io.entered.wait(1))
        self.assertTrue(voice.state()['continuous'])
        voice.command('stop')
        voice.worker.join(2)

    def test_history_bounded_and_clear_removes_text(self):
        for _ in range(8):
            self.voice.command("ask", "Pytanie", False)
            self.finish()
        self.assertEqual(len(self.voice.state()["history"]), 12)
        self.voice.command("clear")
        self.assertEqual(self.voice.state()["history"], [])
        self.assertEqual(self.voice.state()["answer"], "")

    def test_bad_commands_and_shutdown_rejected(self):
        for text in (None, "", " ", 123, "x" * 1001):
            with self.assertRaises(ValueError):
                self.voice.command("ask", text)
        with self.assertRaises(ValueError):
            self.voice.command("ask", "Pytanie", "yes")
        self.voice.close()
        with self.assertRaises(ValueError):
            self.voice.command("start")

    def test_legacy_configuration_remains_valid_and_disabled(self):
        defaults = voice_config({})
        self.assertFalse(defaults["enabled"])
        self.assertEqual(defaults['thinking_motion_percent'], 65)
        for entry in ({"enabled": "true"}, {"max_tokens": True}, {"llm_timeout": 999},
                      {"volume": -1}, {"volume": 101}, {"volume": True},
                      {"system_volume": -1}, {"system_volume": 101}, {"system_volume": True},
                      {"status_sounds": "true"}, {"status_volume": -1}, {"status_volume": 101},
                      {"thinking_voice": "true"}, {"thinking_motion": 1},
                      {"thinking_voice_chance": -1}, {"thinking_voice_chance": 101},
                      {"thinking_voice_chance": True},
                      {"thinking_delay_ms": 299}, {"thinking_motion_percent": 81},
                      {"utterance_merge_ms": 199}, {"utterance_merge_ms": 1501},
                      {"model": ""}, {"llm_url": "file:///etc/passwd"}):
            with self.assertRaises(ValueError):
                voice_config({"voice": entry})

    def test_system_output_volume_uses_safe_alsa_arguments(self):
        config = voice_config({'voice': {'output_device': 'plughw:CARD=Headphones,DEV=0',
                                         'system_volume': 100}})
        completed = type('Completed', (), {'returncode': 0, 'stderr': b''})()
        with patch('oculix_robot.voice.os.name', 'posix'), \
                patch('oculix_robot.voice.subprocess.run', return_value=completed) as run:
            self.assertTrue(configure_output_mixer(config))
        self.assertEqual(run.call_args.args[0],
                         ['amixer', '-q', '-c', 'Headphones', 'sset', 'PCM', '100%', 'unmute'])
        with patch('oculix_robot.voice.os.name', 'posix'), patch('oculix_robot.voice.subprocess.run') as run:
            self.assertIsNone(configure_output_mixer(
                {**config, 'output_device': 'default; unwanted command'}))
            run.assert_not_called()

    def test_speech_drops_internal_reasoning_and_formatting(self):
        self.assertEqual(speech_text("<think>secret</think>**Warszawa**"), "Warszawa")
        self.assertEqual(speech_text("<think>unfinished"), "")
        self.assertEqual(speech_text("Cześć 😊 🌞! :-)"), "Cześć!")
        self.assertEqual(speech_text("Rodzina 👨‍👩‍👧‍👦 i serce <3"), "Rodzina i serce")
        self.assertEqual(speech_text("&#x4A;ak się masz?"), "Jak się masz?")
        self.assertEqual(speech_text("Punkty 8) oraz adres http://robot.local"),
                         "Punkty 8) oraz adres http://robot.local")
        self.assertEqual(speech_text('Odpowiedź brzmi: 42.\n\nCo dalej?'), 'Odpowiedź brzmi: 42.')

    def test_high_confidence_name_question_transcript_is_repaired(self):
        for text in ('anonimie', 'a na imię', 'Jak masz na imie'):
            self.assertEqual(repair_transcript(text), 'Jak masz na imię?')
        self.assertEqual(repair_transcript('Co to znaczy anonim?'), 'Co to znaczy anonim?')

    def test_stop_command_tolerates_common_recognition_variants(self):
        for text in ('Stop głosu', 'stop głos', 'stop głosów', 'Oculix, zatrzymaj nasłuchiwanie',
                     'Robot wyłącz nasłuch', 'proszę przestań słuchać', 'koniec rozmowy'):
            self.assertTrue(stop_voice_command(text), text)
        for text in ('Jaki jest głos robota?', 'Jak zatrzymać samochód?', 'Porozmawiajmy dalej'):
            self.assertFalse(stop_voice_command(text), text)

    def test_tts_expands_digits_into_natural_polish_words(self):
        spoken = tts_text('8 × 13 = 104. Ziemia ma 4,5 miliarda lat, a poziom wynosi 25%.')
        self.assertEqual(spoken, ('osiem razy trzynaście równa się sto cztery. Ziemia ma cztery przecinek pięć '
                                  'miliarda lat, a poziom wynosi dwadzieścia pięć procent.'))

    def test_tts_inflects_roman_centuries_in_polish(self):
        self.assertEqual(tts_text('W XIX wieku powstała kolej.'),
                         'W dziewiętnastym wieku powstała kolej.')
        self.assertEqual(tts_text('To zabytek z XIX wieku.'),
                         'To zabytek z dziewiętnastego wieku.')
        self.assertEqual(tts_text('Od XIX wieku wiele się zmieniło.'),
                         'Od dziewiętnastego wieku wiele się zmieniło.')
        self.assertEqual(tts_text('XXI wiek przyniósł wiele zmian.'),
                         'dwudziesty pierwszy wiek przyniósł wiele zmian.')
        self.assertEqual(expand_roman_centuries('XIX wieku'), 'dziewiętnastym wieku')
        self.assertEqual(roman_integer('XIX'), 19)
        self.assertIsNone(roman_integer('IIV'))

    def test_previous_question_is_recalled_without_model_guessing(self):
        self.voice.command('ask', 'Ja w miarę ok. Co powiesz ciekawego?', speak=False)
        self.finish()
        self.voice.command('ask', 'O co pytałem wcześniej?', speak=False)
        state = self.finish()
        self.assertEqual(state['answer'],
                         'Wcześniej powiedziałeś: „Ja w miarę ok. Co powiesz ciekawego?”.')
        self.assertEqual([job for job, _ in self.io.calls].count('ask'), 1)
        self.assertEqual([job for job, _ in self.io.calls].count('review'), 1)

    def test_location_is_persistent_and_added_to_model_context(self):
        self.voice.command('location', location='  Opole, Polska  ')
        self.assertEqual(self.voice.state()['location'], 'Opole, Polska')
        self.voice.command('ask', 'Opowiedz krótko o robotach.', speak=False)
        self.finish()
        ask = next(payload for job, payload in self.io.calls if job == 'ask')
        prompt = ask['config']['system_prompt']
        self.assertIn('"Opole, Polska"', prompt)
        self.assertIn('Aplikacja może przekazać aktualną pogodę', prompt)
        restored = VoiceControl({'voice': {'enabled': True}}, self.directory.name, FakeIO())
        self.addCleanup(restored.close)
        self.assertEqual(restored.state()['location'], 'Opole, Polska')

    def test_location_and_live_weather_use_controlled_source_without_model_guessing(self):
        self.voice.command('location', location='Opole, Polska')
        self.voice.command('ask', 'A gdzie jesteśmy?', speak=False)
        where = self.finish()
        self.assertEqual(where['answer'], 'Jesteśmy tutaj: Opole, Polska.')
        self.voice.command('ask', 'Jaka dziś pogoda?', speak=False)
        weather = self.finish()
        self.assertEqual(weather['answer'],
                         'W miejscowości Opole, Polska jest teraz 12 stopni, odczuwalnie 11. Jest pochmurno.')
        self.assertEqual(weather['sources'][0]['provider'], 'Open-Meteo')
        lookup = next(payload for job, payload in self.io.calls if job == 'weather')
        self.assertEqual((lookup['location'], lookup['day']), ('Opole, Polska', 'today'))
        self.assertNotIn('ask', [job for job, _ in self.io.calls])

    def test_weather_can_use_place_from_question_and_asks_when_place_is_missing(self):
        self.voice.command('ask', 'Jaka będzie pogoda jutro w Warszawie?', speak=False)
        state = self.finish()
        lookup = next(payload for job, payload in self.io.calls if job == 'weather')
        self.assertEqual((lookup['location'], lookup['day']), ('Warszawa', 'tomorrow'))
        self.assertEqual(state['sources'][0]['provider'], 'Open-Meteo')
        other = VoiceControl({'voice': {'enabled': True}}, self.directory.name + '-empty', FakeIO())
        self.addCleanup(other.close)
        other.command('ask', 'Jaka dziś pogoda?', speak=False)
        other.worker.join(2)
        self.assertIn('Dla jakiego miasta', other.state()['answer'])

    def test_explicit_web_search_passes_bounded_source_context_and_keeps_clean_history(self):
        self.voice.command('ask', 'Poszukaj informacji o robotyce.', speak=False)
        state = self.finish()
        self.assertEqual([job for job, _ in self.io.calls], ['knowledge', 'ask', 'review'])
        ask = next(payload for job, payload in self.io.calls if job == 'ask')
        self.assertIn('DANE ZE ŹRÓDEŁ INTERNETOWYCH', ask['messages'][-1]['content'])
        self.assertIn('Robotyka: dziedzina nauki', ask['messages'][-1]['content'])
        self.assertEqual(state['history'][-2]['content'], 'Poszukaj informacji o robotyce.')
        self.assertEqual(state['sources'][0]['provider'], 'Wikipedia')

    def test_internet_intent_classifiers_are_narrow_and_handle_polish_place_forms(self):
        self.assertEqual(weather_request('Czy jutro będzie padać w Krakowie?'),
                         {'location': 'Kraków', 'day': 'tomorrow'})
        self.assertEqual(weather_request('Jaka pogoda?', 'Opole'), {'location': 'Opole', 'day': 'today'})
        self.assertIsNone(weather_request('Opowiedz mi o klimacie.'))
        self.assertIsNone(weather_request('Jaka jest temperatura Słońca?', 'Opole'))
        self.assertIsNone(weather_request('Skąd bierze się deszcz?', 'Opole'))
        self.assertEqual(knowledge_request('Wyszukaj informacje o łazikach marsjańskich'),
                         'łazikach marsjańskich')
        self.assertIsNone(knowledge_request('Co wiesz o robotyce?'))

    def test_short_public_phrases_and_space_question_do_not_make_the_model_guess(self):
        expected = (
            ('Test', 'Jasne, wszystko działa. O czym chcesz pogadać?'),
            ('Jak się masz?', 'W porządku, dzięki. A jak u ciebie?'),
            ('Jakim dzieciom?', 'Żadnym konkretnym. Rozmawiam teraz z tobą.'),
            ('Jak polecieć w kosmos',
             'W kosmos leci się statkiem wynoszonym przez rakietę. Astronauci przygotowują się '
             'do takich lotów przez lata, a obecnie istnieją też bardzo drogie loty komercyjne.'),
        )
        for question, answer in expected:
            self.voice.command('ask', question, speak=False)
            state = self.finish()
            self.assertEqual(state['answer'], answer)
        self.assertNotIn('ask', [job for job, _ in self.io.calls])
        self.assertEqual([job for job, _ in self.io.calls].count('review'), 0)

    def test_math_robot_facts_quote_and_initiative_do_not_depend_on_model_guessing(self):
        expected = (
            ('Ile to jest osiem razy trzynaście?', 'Osiem razy trzynaście to 104.'),
            ('Ile stopni swobody ma robot er kartę?',
             'Steruję sześcioma serwami: dwoma dla ruchu oczu i czterema dla powiek. '
             'Jeśli liczyć niezależnie sterowane osie, mam sześć stopni swobody.'),
            ('Dokończ zdanie: miałeś chamie złoty róg',
             'Miałeś, chamie, złoty róg, miałeś, chamie, czapkę z piór; '
             'czapkę wicher niesie, róg huka po lesie, ostał ci się ino sznur.'),
            ('Nie mam, myślałem że ty coś wymyślisz',
             'To mam coś ciekawego: ośmiornice mają trzy serca, a ich niebieski kolor krwi '
             'wynika z obecności hemocyjaniny zamiast hemoglobiny.'),
            ('Wciel się w rolę człowieka i dokonaj wyboru',
             'Nawet w takiej zabawie nie mam własnych przekonań. Gdybym miał doradzić człowiekowi, '
             'opierałbym wiedzę o świecie na dowodach naukowych, a kwestie wiary zostawił jego osobistej decyzji.'),
        )
        for question, answer in expected:
            self.voice.command('ask', question, speak=False)
            self.assertEqual(self.finish()['answer'], answer)
        self.assertNotIn('ask', [job for job, _ in self.io.calls])

    def test_spoken_math_uses_words_while_panel_keeps_digits(self):
        self.voice.command('ask', 'Ile to jest 8 razy 13?')
        state = self.finish()
        self.assertEqual(state['answer'], 'Osiem razy trzynaście to 104.')
        speech = next(payload['text'] for job, payload in self.io.calls if job == 'speak')
        self.assertEqual(speech, 'Osiem razy trzynaście to sto cztery.')

    def test_location_validation_and_clear(self):
        for location in (None, 123, 'x' * 121, 'Opole\nPolska'):
            with self.assertRaises(ValueError):
                self.voice.command('location', location=location)
        self.voice.command('location', location='Opole')
        self.voice.command('location', location='')
        self.assertEqual(self.voice.state()['location'], '')

    def test_volume_is_validated_persistent_and_used_for_all_speech(self):
        self.assertEqual(self.voice.state()['volume'], 65)
        for value in (None, True, -1, 101, 50.5, '50'):
            with self.assertRaises(ValueError):
                self.voice.command('volume', volume=value)
        self.voice.command('volume', volume=35)
        self.assertEqual(self.voice.state()['volume'], 35)
        self.voice.command('test')
        self.finish()
        synthesis = next(payload for job, payload in self.io.calls if job == 'synthesize')
        self.assertEqual(synthesis['config']['volume'], 35)
        restored = VoiceControl({'voice': {'enabled': True}}, self.directory.name, FakeIO())
        self.addCleanup(restored.close)
        self.assertEqual(restored.state()['volume'], 35)

    def test_volume_can_change_during_continuous_listening(self):
        self.io.block = 'listen'
        self.voice.command('start')
        self.assertTrue(self.io.entered.wait(1))
        self.voice.command('volume', volume=25)
        self.assertEqual(self.voice.state()['volume'], 25)
        self.voice.command('stop')
        self.finish()

    def test_already_cancelled_io_does_not_spawn(self):
        cancelled = threading.Event()
        cancelled.set()
        with patch("subprocess.Popen") as spawn:
            with self.assertRaises(Cancelled):
                VoiceIO().run("ask", {}, cancelled, 1)
            spawn.assert_not_called()

    def test_audio_ids_use_card_name_instead_of_unstable_number(self):
        class Result:
            stdout = "card 3: USB [USB Microphone], device 0: USB Audio [USB Audio]\n"
        with patch("subprocess.run", return_value=Result()):
            self.assertEqual(devices()["inputs"][0]["id"], "plughw:CARD=USB,DEV=0")

    def test_temporary_usb_capture_errors_are_classified_for_recovery(self):
        for message in ('Device or resource busy', 'Cannot get card index for R750D',
                        'audio open error: No such device', 'Nie wykryto mikrofonu USB'):
            self.assertTrue(recoverable_capture_error(OSError(message)))
        self.assertFalse(recoverable_capture_error(OSError('Niepoprawna odpowiedź rozpoznawania mowy')))


class InternetIOTests(unittest.TestCase):
    def test_weather_formats_current_conditions_and_source(self):
        replies = [
            {'results': [{'name': 'Opole', 'admin1': 'opolskie', 'country': 'Polska',
                          'latitude': 50.67, 'longitude': 17.93}]},
            {'current': {'temperature_2m': 12, 'apparent_temperature': 10.5, 'relative_humidity_2m': 70,
                         'precipitation': 0, 'weather_code': 3, 'wind_speed_10m': 8},
             'daily': {'weather_code': [3, 61, 2], 'temperature_2m_max': [14, 13, 15],
                       'temperature_2m_min': [6, 5, 7], 'precipitation_probability_max': [10, 60, 20]}}]
        with patch('oculix_robot.voice_io.fetch_json', side_effect=replies) as fetch:
            result = weather({'internet_timeout': 7}, 'Opole', 'today')
        self.assertIn('W miejscowości Opole jest teraz 12 stopni', result['answer'])
        self.assertIn('pochmurno', result['answer'])
        self.assertEqual(result['sources'][0]['provider'], 'Open-Meteo')
        self.assertEqual(fetch.call_count, 2)

    def test_wikipedia_search_returns_bounded_plain_context_and_https_sources(self):
        response = {'query': {'pages': [
            {'index': 1, 'title': 'Robotyka', 'extract': 'Robotyka łączy wiele dziedzin.\n  Buduje roboty.',
             'fullurl': 'https://pl.wikipedia.org/wiki/Robotyka'},
            {'index': 2, 'title': 'Niebezpieczny link', 'extract': 'Treść', 'fullurl': 'http://example.test/'},
        ]}}
        with patch('oculix_robot.voice_io.fetch_json', return_value=response):
            result = knowledge({'internet_timeout': 7}, 'robotyka')
        self.assertIn('Robotyka: Robotyka łączy wiele dziedzin. Buduje roboty.', result['context'])
        self.assertEqual(result['sources'], [{'title': 'Robotyka',
                                              'url': 'https://pl.wikipedia.org/wiki/Robotyka',
                                              'provider': 'Wikipedia'}])


class VoiceWebTests(unittest.TestCase):
    def setUp(self):
        from test_web import FakeVision
        from oculix_robot.control import EyeController
        from oculix_robot.web import create_app
        import re
        config = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        config["voice"] = {"enabled": True}
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.io = FakeIO()
        self.voice = VoiceControl(config, self.directory.name, self.io)
        self.addCleanup(self.voice.close)
        self.stop = threading.Event()
        self.client = create_app(config, EyeController(config), FakeVision(), self.stop, voice=self.voice).test_client()
        self.token = re.search(r'name="oculix-token" content="([^"]+)"', self.client.get("/").text)[1]

    def post(self, data):
        return self.client.post("/api/voice", json=data, headers={"X-Oculix-Token": self.token})

    def test_voice_requires_token_and_json_and_get_does_not_record(self):
        self.assertEqual(self.client.post("/api/voice", json={"action": "listen"}).status_code, 403)
        self.assertEqual(self.post([]).status_code, 400)
        self.assertEqual(self.post({"action": "invalid"}).status_code, 400)
        self.assertEqual(self.client.get("/api/voice").status_code, 200)
        self.assertEqual(self.io.calls, [])

    def test_provider_selection_is_validated_by_voice_controller(self):
        self.assertEqual(self.post({'action': 'provider', 'provider': 'local'}).status_code, 202)
        self.assertEqual(self.post({'action': 'provider', 'provider': 'online'}).status_code, 400)

    def test_location_is_saved_and_validated_by_voice_controller(self):
        response = self.post({'action': 'location', 'location': 'Opole, Polska', 'speak': False})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json['state']['location'], 'Opole, Polska')
        self.assertEqual(self.post({'action': 'location', 'location': 'x' * 121}).status_code, 400)

    def test_volume_is_saved_and_validated_by_voice_controller(self):
        response = self.post({'action': 'volume', 'volume': 40})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json['state']['volume'], 40)
        for value in (-1, 101, True, '40'):
            self.assertEqual(self.post({'action': 'volume', 'volume': value}).status_code, 400)

    def test_long_question_is_rejected_and_concurrent_job_is_conflict(self):
        self.assertEqual(self.post({"action": "ask", "text": "x" * 1001}).status_code, 400)
        self.io.block = "ask"
        self.assertEqual(self.post({"action": "ask", "text": "Pytanie"}).status_code, 202)
        self.assertTrue(self.io.entered.wait(1))
        self.assertEqual(self.post({"action": "listen"}).status_code, 409)
        self.assertEqual(self.post({"action": "stop"}).status_code, 202)

    def test_shutdown_rejects_voice_actions(self):
        self.stop.set()
        self.assertEqual(self.post({"action": "start"}).status_code, 409)


if __name__ == "__main__":
    unittest.main()

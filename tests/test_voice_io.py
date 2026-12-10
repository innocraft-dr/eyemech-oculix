import json
import types
import unittest
from unittest.mock import patch

from oculix_robot.voice_io import listen


class _Stream:
    @staticmethod
    def fileno():
        return 7


class _Recorder:
    stdout = _Stream()


class _Recognizer:
    def __init__(self, model, rate):
        self.chunk = 0
        self.results = iter(('jak masz', 'na imię'))

    def AcceptWaveform(self, chunk):
        self.chunk += 1
        return self.chunk in (1, 3)

    def Result(self):
        return json.dumps({'text': next(self.results)})

    def PartialResult(self):
        return json.dumps({'partial': 'na' if self.chunk == 2 else ''})

    @staticmethod
    def FinalResult():
        return json.dumps({'text': ''})


class VoiceIOTests(unittest.TestCase):
    def test_short_pause_joins_vosk_segments_into_one_turn(self):
        moment = [0.0]

        def monotonic():
            moment[0] += 0.1
            return moment[0]

        fake_vosk = types.SimpleNamespace(KaldiRecognizer=_Recognizer)
        with patch.dict('sys.modules', {'vosk': fake_vosk}), \
                patch('oculix_robot.voice_io.drain_recorder'), \
                patch('oculix_robot.voice_io.select.select', return_value=([_Stream()], [], [])), \
                patch('oculix_robot.voice_io.os.read', return_value=b'\0\0' * 100), \
                patch('oculix_robot.voice_io.time.monotonic', side_effect=monotonic):
            result = listen({'listen_seconds': 15, 'utterance_merge_ms': 700},
                            model=object(), recorder=_Recorder())
        self.assertEqual(result['text'], 'jak masz na imię')
        self.assertTrue(result['speech_detected'])


if __name__ == '__main__':
    unittest.main()

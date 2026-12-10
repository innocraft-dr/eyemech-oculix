from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from oculix_robot.voice_io import speak


class SpeechStreamTests(unittest.TestCase):
    def test_first_sentence_goes_to_player_before_next_is_generated(self):
        events = []
        chunk = SimpleNamespace(sample_rate=22050, sample_channels=1, sample_width=2, audio_int16_bytes=b'\0\0' * 10)
        def chunks(*args, **kwargs):
            events.append('first_generated')
            yield chunk
            events.append('second_generated')
            yield chunk
        voice = Mock()
        voice.synthesize.side_effect = chunks
        player = Mock(returncode=0)
        player.stdin.write.side_effect = lambda data: events.append('write')
        player.communicate.return_value = (None, b'')
        player.poll.return_value = 0
        with patch.dict('sys.modules', {'piper': SimpleNamespace(SynthesisConfig=lambda **kwargs: kwargs)}), \
             patch('oculix_robot.voice_io.load_piper', return_value=voice), \
             patch('oculix_robot.voice_io.subprocess.Popen', return_value=player) as spawn:
            result = speak({'piper_model': 'voice', 'output_device': 'Headphones', 'volume': 35}, 'One. Two.')
        self.assertEqual(events, ['first_generated', 'write', 'second_generated', 'write'])
        self.assertIn('Headphones', spawn.call_args.args[0])
        self.assertEqual(voice.synthesize.call_args.kwargs['syn_config']['volume'], 0.35)
        self.assertTrue(result['ok'])
        self.assertLessEqual(result['first_audio_seconds'], result['elapsed_seconds'])

    def test_empty_synthesis_does_not_start_player(self):
        voice = Mock()
        voice.synthesize.return_value = iter(())
        with patch.dict('sys.modules', {'piper': SimpleNamespace(SynthesisConfig=lambda **kwargs: kwargs)}), \
             patch('oculix_robot.voice_io.load_piper', return_value=voice), \
             patch('oculix_robot.voice_io.subprocess.Popen') as spawn:
            with self.assertRaises(RuntimeError):
                speak({'piper_model': 'voice', 'output_device': 'Headphones'}, 'Empty')
            spawn.assert_not_called()


if __name__ == '__main__':
    unittest.main()

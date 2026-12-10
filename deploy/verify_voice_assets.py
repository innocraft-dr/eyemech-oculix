"""Test real Polish TTS/STT models using synthetic audio, without a microphone."""
from pathlib import Path
import tempfile
import time
import wave

import numpy as np
from piper import SynthesisConfig
from oculix_robot.voice_io import load_piper
from vosk import Model, KaldiRecognizer, SetLogLevel
import json


def main():
    root = Path('/home/oculix/oculix-robot/data/voice')
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as directory:
        filename = str(Path(directory) / 'test.wav')
        voice = load_piper(str(root / 'pl_PL-gosia-medium.onnx'))
        with wave.open(filename, 'wb') as output:
            voice.synthesize_wav('Jaka jest stolica Polski?', output, syn_config=SynthesisConfig(volume=0.65))
        with wave.open(filename, 'rb') as source:
            assert source.getnchannels() == 1 and source.getsampwidth() == 2
            rate = source.getframerate()
            samples = np.frombuffer(source.readframes(source.getnframes()), dtype='<i2')
        assert len(samples) > rate and abs(samples.astype(float)).max() > 100
        pcm = np.interp(np.arange(int(len(samples) * 16000 / rate)) * rate / 16000,
                        np.arange(len(samples)), samples).astype('<i2').tobytes()
        SetLogLevel(-1)
        recognizer = KaldiRecognizer(Model(str(root / 'vosk-model-small-pl-0.22')), 16000)
        recognizer.AcceptWaveform(pcm)
        recognized = json.loads(recognizer.FinalResult())['text']
        assert 'polski' in recognized, recognized
        print(json.dumps({'synthetic_audio_recognized': recognized,
                          'seconds': round(time.monotonic() - start, 2),
                          'note': 'Synthetic file only; physical microphone and speaker not tested.'}, ensure_ascii=False))


if __name__ == '__main__':
    main()

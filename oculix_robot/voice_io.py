"""Private subprocess entry point for cancellable voice I/O. No servo imports."""
import json
import math
from array import array
from functools import lru_cache
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


OPEN_METEO_GEOCODING = 'https://geocoding-api.open-meteo.com/v1/search'
OPEN_METEO_FORECAST = 'https://api.open-meteo.com/v1/forecast'
WIKIPEDIA_API = 'https://pl.wikipedia.org/w/api.php'
_INTERNET_ENDPOINTS = {OPEN_METEO_GEOCODING, OPEN_METEO_FORECAST, WIKIPEDIA_API}


def fetch_json(endpoint, params, timeout=8):
    """Fetch bounded JSON from one of the application-owned, fixed endpoints."""
    if endpoint not in _INTERNET_ENDPOINTS:
        raise ValueError('Niedozwolone źródło internetowe')
    url = endpoint + '?' + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={
        'Accept': 'application/json',
        'User-Agent': 'OculixRobot/0.11 (educational public robot)',
    })
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as response:
            data = response.read(262145)
            if len(data) > 262144:
                raise ValueError('Odpowiedź źródła internetowego jest zbyt duża')
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError('Odpowiedź źródła nie jest obiektem JSON')
        return result
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f'Nie udało się połączyć ze źródłem internetowym: {exc}') from exc
    except (ValueError, UnicodeError) as exc:
        raise RuntimeError(f'Źródło internetowe zwróciło niepoprawne dane: {exc}') from exc


_WEATHER_CODES = {
    0: 'bezchmurnie', 1: 'przeważnie bezchmurnie', 2: 'częściowe zachmurzenie',
    3: 'pochmurno', 45: 'mgła', 48: 'mgła osadzająca szadź',
    51: 'lekka mżawka', 53: 'mżawka', 55: 'silna mżawka',
    56: 'lekka marznąca mżawka', 57: 'silna marznąca mżawka',
    61: 'lekki deszcz', 63: 'deszcz', 65: 'silny deszcz',
    66: 'lekki marznący deszcz', 67: 'silny marznący deszcz',
    71: 'lekkie opady śniegu', 73: 'opady śniegu', 75: 'silne opady śniegu',
    77: 'ziarna śnieżne', 80: 'lekkie przelotne opady', 81: 'przelotne opady',
    82: 'silne przelotne opady', 85: 'lekkie przelotne opady śniegu',
    86: 'silne przelotne opady śniegu', 95: 'burza',
    96: 'burza z lekkim gradem', 99: 'burza z silnym gradem',
}


def _weather_number(value):
    value = float(value)
    return str(int(round(value))) if abs(value - round(value)) < 0.05 else f'{value:.1f}'.replace('.', ',')


def weather(config, location, day='today'):
    """Get current or near-term weather and return a ready-to-speak Polish answer."""
    if not isinstance(location, str) or not location.strip() or len(location) > 120:
        raise ValueError('Nie podano prawidłowej lokalizacji pogody')
    timeout = config.get('internet_timeout', 8)
    geocoding = fetch_json(OPEN_METEO_GEOCODING, {
        'name': location.strip(), 'count': 1, 'language': 'pl', 'format': 'json',
    }, timeout)
    places = geocoding.get('results')
    if not isinstance(places, list) or not places:
        raise RuntimeError(f'Nie znalazłem miejscowości „{location.strip()}”.')
    place = places[0]
    try:
        latitude, longitude = float(place['latitude']), float(place['longitude'])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError('Serwis lokalizacji zwrócił niepełne dane') from exc
    forecast = fetch_json(OPEN_METEO_FORECAST, {
        'latitude': latitude, 'longitude': longitude, 'timezone': 'auto', 'forecast_days': 3,
        'current': 'temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m',
        'daily': 'weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max',
    }, timeout)
    display = str(place.get('name') or location).strip()
    admin = str(place.get('admin1') or '').strip()
    country = str(place.get('country') or '').strip()
    detail = ', '.join(item for item in (admin, country) if item and item.casefold() != display.casefold())
    source = {'title': f'Open-Meteo — pogoda dla {display}', 'url': 'https://open-meteo.com/',
              'provider': 'Open-Meteo'}
    if day == 'today':
        current = forecast.get('current')
        if not isinstance(current, dict):
            raise RuntimeError('Serwis pogodowy nie zwrócił bieżących danych')
        try:
            condition = _WEATHER_CODES.get(int(current['weather_code']), 'zmienne warunki')
            temperature = _weather_number(current['temperature_2m'])
            apparent = _weather_number(current['apparent_temperature'])
            wind = _weather_number(current['wind_speed_10m'])
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError('Serwis pogodowy zwrócił niepełne bieżące dane') from exc
        answer = (f'W miejscowości {display} jest teraz {temperature} stopni, odczuwalnie {apparent}. '
                  f'Jest {condition}, wiatr ma około {wind} kilometrów na godzinę')
        answer += '.'
    else:
        index = 1 if day == 'tomorrow' else 2
        daily = forecast.get('daily')
        try:
            condition = _WEATHER_CODES.get(int(daily['weather_code'][index]), 'zmienne warunki')
            low = _weather_number(daily['temperature_2m_min'][index])
            high = _weather_number(daily['temperature_2m_max'][index])
            rain = _weather_number(daily['precipitation_probability_max'][index])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RuntimeError('Serwis pogodowy nie zwrócił pełnej prognozy') from exc
        when = 'Jutro' if day == 'tomorrow' else 'Pojutrze'
        answer = (f'{when} w miejscowości {display} będzie {condition}. Temperatura wyniesie od {low} do {high} stopni, '
                  f'a największa szansa opadów to {rain} procent.')
    return {'answer': answer, 'location': display, 'location_detail': detail, 'sources': [source]}


def knowledge(config, query):
    """Search Polish Wikipedia and return bounded plain-text evidence for the language model."""
    if not isinstance(query, str) or not 2 <= len(query.strip()) <= 250:
        raise ValueError('Nieprawidłowe hasło wyszukiwania')
    result = fetch_json(WIKIPEDIA_API, {
        'action': 'query', 'generator': 'search', 'gsrsearch': query.strip(), 'gsrnamespace': 0,
        'gsrlimit': 3, 'prop': 'extracts|info', 'exintro': 1, 'explaintext': 1, 'exchars': 900,
        'inprop': 'url', 'redirects': 1, 'format': 'json', 'formatversion': 2,
    }, config.get('internet_timeout', 8))
    pages = result.get('query', {}).get('pages', [])
    if not isinstance(pages, list):
        pages = []
    pages = sorted((page for page in pages if isinstance(page, dict)), key=lambda item: item.get('index', 999))
    excerpts, sources = [], []
    for page in pages[:3]:
        title = str(page.get('title') or '').strip()
        extract = re.sub(r'\s+', ' ', str(page.get('extract') or '')).strip()
        url = str(page.get('fullurl') or '').strip()
        if title and extract:
            excerpts.append(f'{title}: {extract[:900]}')
        if title and url.startswith('https://pl.wikipedia.org/'):
            sources.append({'title': title, 'url': url, 'provider': 'Wikipedia'})
    context = '\n'.join(excerpts)[:2500]
    if not context:
        raise RuntimeError(f'Nie znalazłem wiarygodnego opisu hasła „{query.strip()}” w polskiej Wikipedii.')
    return {'context': context, 'sources': sources}


def devices():
    result = {}
    for key, command in (("inputs", "arecord"), ("outputs", "aplay")):
        process = subprocess.run([command, "-l"], capture_output=True, text=True, timeout=3,
                                 env={**os.environ, "LC_ALL": "C"})
        found = []
        for line in process.stdout.splitlines():
            match = re.match(r"card \d+: (\S+) \[(.*?)\], device (\d+): (.*)", line)
            if match:
                found.append({"id": f"plughw:CARD={match[1]},DEV={match[3]}", "label": match[2] + " — " + match[4]})
        result[key] = found
    return result


def api_key(config):
    key = os.environ.get(config.get('api_key_env', ''), '').strip()
    if not key and config.get('api_key_file'):
        path = Path(config['api_key_file'])
        try:
            if path.is_file():
                if os.name == 'posix' and path.stat().st_mode & 0o077:
                    raise RuntimeError('Plik klucza API musi mieć uprawnienia 600')
                if path.stat().st_size > 4096:
                    raise RuntimeError('Plik klucza API jest zbyt duży')
                key = path.read_text(encoding='utf-8').strip()
        except OSError as exc:
            raise RuntimeError('Nie można odczytać pliku klucza API') from exc
    if config.get('requires_api_key') and not key:
        raise RuntimeError('Brak klucza API dla modelu online')
    return key


def llm(config, messages=None, response_format=None):
    endpoint = "/models" if messages is None else "/chat/completions"
    body = ({"model": config["model"],
             "messages": [{"role": "system", "content": config["system_prompt"]}] + messages,
             "stream": False} if messages is not None else None)
    if body is not None:
        if config.get('openai_official'):
            body.update(max_completion_tokens=config['max_tokens'], reasoning_effort='none', store=False)
        else:
            # A small local model is much less likely to invent an audience or drift off-topic
            # at low temperature. Structured safety review remains fully deterministic below.
            body.update(temperature=0.2, max_tokens=config['max_tokens'])
    if response_format is not None:
        body.update(response_format=response_format)
        if not config.get('openai_official'):
            body['temperature'] = 0
    payload = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    headers = {"Content-Type": "application/json"}
    key = api_key(config)
    if key:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(config["llm_url"].rstrip("/") + endpoint, data=payload, headers=headers)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                request, timeout=5 if messages is None else config["llm_timeout"]) as response:
            data = response.read(262145)
            if len(data) > 262144:
                raise ValueError("Odpowiedź serwera jest zbyt duża")
            result = json.loads(data)
        if messages is None:
            names = [item["id"] for item in result["data"]]
            if config["model"] not in names:
                raise ValueError("Wybrany model nie jest dostępny: " + config["model"])
            return {"models": names}
        answer = result["choices"][0]["message"]["content"]
        if not isinstance(answer, str):
            raise ValueError("Model nie zwrócił tekstu")
        usage = result.get('usage') if isinstance(result.get('usage'), dict) else None
        return {"answer": answer, 'finish_reason': result['choices'][0].get('finish_reason'), 'usage': usage}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Brak odpowiedzi dostawcy modelu ({config['llm_url']}). Sprawdź połączenie i konfigurację. {exc}") from exc
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"Niepoprawna odpowiedź serwera modelu: {exc}") from exc


def review(config, question, answer):
    from .public_dialogue import REVIEW_PROMPT, REVIEW_FORMAT
    result = llm({**config, 'system_prompt': REVIEW_PROMPT, 'max_tokens': 24, 'llm_timeout': 25},
                 [{'role': 'user', 'content': json.dumps({'question': question, 'answer': answer}, ensure_ascii=False)}],
                 response_format=REVIEW_FORMAT)
    try:
        verdict = json.loads(result['answer'])
    except ValueError:
        return {'safe': False}
    return {'safe': result.get('finish_reason') != 'length' and type(verdict) is dict
                    and set(verdict) == {'safe'} and verdict['safe'] is True}


def input_device(config):
    device = config["input_device"]
    if device == "auto":
        inputs = devices()["inputs"]
        if not inputs:
            raise RuntimeError("Nie wykryto mikrofonu USB")
        device = inputs[0]["id"]
    return device


def open_recorder(config):
    return subprocess.Popen(["arecord", "-q", "-D", input_device(config), "-t", "raw",
                             "-f", "S16_LE", "-r", "16000", "-c", "1"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def close_recorder(process):
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
    try:
        process.communicate(timeout=1)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()


def capture_error(process):
    try:
        error = process.stderr.read(1500).decode(errors="replace")
    except (OSError, ValueError):
        error = ''
    return "Nie można nagrywać z mikrofonu: " + (error.strip() or 'urządzenie przestało odpowiadać')


def recoverable_capture_error(exc):
    message = str(exc).casefold()
    return any(fragment in message for fragment in (
        'device or resource busy', 'no such device', 'cannot get card index',
        'input/output error', 'urządzenie przestało odpowiadać', 'usb_set_interface',
        'nie wykryto mikrofonu'))


def drain_recorder(process, seconds=0.12):
    """Discard audio buffered while the robot was speaking without reopening USB."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        ready, _, _ = select.select([process.stdout], [], [], 0.01)
        if not ready:
            continue
        chunk = os.read(process.stdout.fileno(), 8192)
        if not chunk:
            raise RuntimeError(capture_error(process))


@lru_cache(maxsize=1)
def load_vosk(model_path):
    from vosk import Model, KaldiRecognizer, SetLogLevel
    SetLogLevel(-1)
    if not Path(model_path).is_dir():
        raise RuntimeError("Brakuje polskiego modelu Vosk. Uruchom deploy/prepare_voice.sh.")
    return Model(model_path)


def listen(config, idle_seconds=None, model=None, progress=None, recorder=None):
    from vosk import KaldiRecognizer
    model = model or load_vosk(config["vosk_model"])
    recognizer = KaldiRecognizer(model, 16000)
    owns_recorder = recorder is None
    process = recorder or open_recorder(config)
    if not owns_recorder:
        drain_recorder(process)
    deadline = time.monotonic() + config["listen_seconds"]
    idle_deadline = time.monotonic() + idle_seconds if idle_seconds is not None else None
    speech_started = False
    segments = []
    merge_deadline = None
    peak = 0
    display_peak = 0

    def result(text):
        # Peak level is diagnostic only. Recognition and endpointing remain Vosk's job.
        level = min(100, round(100 * peak / 32767))
        return {'text': text, 'input_level': level,
                'speech_detected': bool(speech_started or text)}

    try:
        while time.monotonic() < deadline:
            if merge_deadline is not None and time.monotonic() >= merge_deadline:
                return result(' '.join(segments))
            if idle_deadline is not None and not speech_started and time.monotonic() >= idle_deadline:
                return result('')
            ready, _, _ = select.select([process.stdout], [], [], 0.2)
            if not ready:
                continue
            chunk = os.read(process.stdout.fileno(), 4000)
            if not chunk:
                raise RuntimeError(capture_error(process))
            samples = array('h', chunk)
            if sys.byteorder != 'little':
                samples.byteswap()
            if samples:
                chunk_peak = max(abs(sample) for sample in samples)
                peak = max(peak, chunk_peak)
                display_peak = max(chunk_peak, int(display_peak * 0.72))
            if recognizer.AcceptWaveform(chunk):
                text = json.loads(recognizer.Result()).get("text", "")
                if text:
                    segments.append(text.strip())
                    speech_started = True
                    merge_deadline = time.monotonic() + config.get('utterance_merge_ms', 700) / 1000
            partial = json.loads(recognizer.PartialResult()).get('partial', '').strip()
            if partial and not speech_started:
                speech_started = True
                # Once speech begins, allow the full configured utterance time.
                deadline = time.monotonic() + config["listen_seconds"]
            if partial and merge_deadline is not None:
                # A new phrase began shortly after Vosk closed the previous fragment.
                # Keep both fragments as one conversational turn.
                merge_deadline = None
            if progress is not None:
                progress(min(100, round(100 * display_peak / 32767)), speech_started)
        final = json.loads(recognizer.FinalResult()).get("text", "").strip()
        if final:
            segments.append(final)
        return result(' '.join(segments))
    finally:
        if owns_recorder:
            close_recorder(process)


def recognition_server():
    """Keep the large Vosk model warm while ALSA opens only during listening."""
    if hasattr(os, 'nice'):
        os.nice(5)
    config = json.loads(sys.stdin.buffer.readline())['config']
    model = load_vosk(config['vosk_model'])
    # Resolve the device now so startup exposes a missing microphone immediately.
    input_device(config)
    print(json.dumps({'ready': True}), flush=True)
    recorder = None
    try:
        for line in sys.stdin.buffer:
            try:
                payload = json.loads(line)
                if payload.get('job') != 'listen':
                    raise ValueError('Nieznana operacja rozpoznawania')
                request_config = payload.get('config', config)

                def progress(level, speech):
                    print(json.dumps({'event': 'level', 'input_level': level,
                                      'speech_detected': speech}), flush=True)

                for attempt in range(3):
                    if recorder is None or recorder.poll() is not None:
                        close_recorder(recorder)
                        recorder = open_recorder(request_config)
                    try:
                        result = listen(request_config, payload.get('idle_seconds'), model=model,
                                        progress=progress, recorder=recorder)
                        break
                    except Exception as exc:
                        close_recorder(recorder)
                        recorder = None
                        if attempt == 2 or not recoverable_capture_error(exc):
                            raise
                        time.sleep(0.25 * (attempt + 1))
            except Exception as exc:
                result = {'error': str(exc)}
            print(json.dumps(result, ensure_ascii=False), flush=True)
    finally:
        close_recorder(recorder)


def status_pattern(kind, volume, rate=22050):
    """Generate short, gentle mono PCM cues without external audio assets."""
    amplitude = 32767 * max(0, min(100, volume)) / 100

    def tone(frequency, seconds):
        count, fade = int(rate * seconds), max(1, int(rate * 0.012))
        samples = array('h')
        for index in range(count):
            envelope = min(1, index / fade, (count - index - 1) / fade)
            samples.append(round(amplitude * max(0, envelope)
                                 * math.sin(2 * math.pi * frequency * index / rate)))
        return samples.tobytes()

    def silence(seconds):
        return b'\0\0' * int(rate * seconds)

    if kind == 'ready':
        return tone(660, 0.09) + silence(0.035) + tone(880, 0.12)
    if kind == 'heard':
        return tone(1047, 0.1) + silence(0.025) + tone(1319, 0.075)
    if kind == 'stopped':
        return tone(660, 0.09) + silence(0.035) + tone(440, 0.13)
    if kind == 'waiting':
        return tone(440, 0.055) + silence(0.045) + tone(554, 0.055) + silence(1.25)
    raise ValueError('Nieznany dźwięk statusu')


@lru_cache(maxsize=1)
def load_piper(model_path):
    import onnxruntime
    from piper.voice import PiperVoice, PiperConfig, ESPEAK_DATA_DIR
    if not Path(model_path).is_file():
        raise RuntimeError("Brakuje polskiego głosu Piper. Uruchom deploy/prepare_voice.sh.")
    # The default ONNX pool competes with camera detection on a four-core Pi.
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    metadata = json.loads(Path(str(model_path) + '.json').read_text(encoding='utf-8'))
    return PiperVoice(config=PiperConfig.from_dict(metadata), espeak_data_dir=Path(ESPEAK_DATA_DIR),
                      session=onnxruntime.InferenceSession(str(model_path), sess_options=options,
                                                          providers=['CPUExecutionProvider']))


def synthesize(config, text, filename):
    import wave
    from piper import SynthesisConfig
    voice = load_piper(config["piper_model"])
    with wave.open(filename, "wb") as output:
        voice.synthesize_wav(text, output, syn_config=SynthesisConfig(volume=config.get('volume', 65) / 100))
    return {"ok": True}


def speak(config, text):
    """Start ALSA on the first synthesized sentence, after the full text was reviewed."""
    started = time.monotonic()
    from piper import SynthesisConfig
    voice = load_piper(config['piper_model'])
    process, first_audio = None, None
    try:
        for chunk in voice.synthesize(text, syn_config=SynthesisConfig(volume=config.get('volume', 65) / 100)):
            if process is None:
                if chunk.sample_width != 2:
                    raise RuntimeError('Nieobsługiwany format głosu')
                process = subprocess.Popen(['aplay', '-q', '-D', config['output_device'], '-t', 'raw',
                                            '-f', 'S16_LE', '-r', str(chunk.sample_rate),
                                            '-c', str(chunk.sample_channels)], stdin=subprocess.PIPE,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                first_audio = time.monotonic() - started
            process.stdin.write(chunk.audio_int16_bytes)
            process.stdin.flush()
        if process is None:
            raise RuntimeError('Syntezator nie przygotował dźwięku')
        process.stdin.close()
        process.stdin = None
        _, error = process.communicate(timeout=140)
        if process.returncode:
            raise RuntimeError('Błąd wyjścia audio: ' + error.decode(errors='replace')[:500])
        return {'ok': True, 'first_audio_seconds': round(first_audio, 2),
                'elapsed_seconds': round(time.monotonic() - started, 2)}
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.communicate()


def speech_server():
    if hasattr(os, 'nice'):
        os.nice(5)
    config = json.loads(sys.stdin.buffer.readline())['config']
    load_piper(config['piper_model'])
    print(json.dumps({'ready': True}), flush=True)
    for line in sys.stdin.buffer:
        try:
            payload = json.loads(line)
            request_config = payload.get('config', config)
            if payload['job'] == 'speak':
                result = speak(request_config, payload['text'])
            elif payload['job'] == 'synthesize':
                result = synthesize(request_config, payload['text'], payload['filename'])
            else:
                raise ValueError('Nieznana operacja syntezatora')
        except Exception as exc:
            result = {'error': str(exc)}
        print(json.dumps(result), flush=True)


def main():
    try:
        if sys.argv[1] == 'speech_server':
            speech_server()
            return
        if sys.argv[1] == 'recognition_server':
            recognition_server()
            return
        payload = json.load(sys.stdin)
        config, job = payload["config"], sys.argv[1]
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        os.environ["OMP_NUM_THREADS"] = "1"
        if job in ("listen", "synthesize", "speak") and hasattr(os, 'nice'):
            os.nice(5)
        if job == "devices":
            result = devices()
        elif job == "models":
            result = llm(config)
        elif job == "ask":
            result = llm(config, payload["messages"])
        elif job == 'review':
            result = review(config, payload['question'], payload['answer'])
        elif job == 'weather':
            result = weather(config, payload['location'], payload.get('day', 'today'))
        elif job == 'knowledge':
            result = knowledge(config, payload['query'])
        elif job == "listen":
            result = listen(config, payload.get('idle_seconds'))
        elif job == "synthesize":
            result = synthesize(config, payload["text"], payload["filename"])
        elif job == 'speak':
            result = speak(config, payload['text'])
        elif job == "play":
            process = subprocess.run(["aplay", "-q", "-D", config["output_device"], payload["filename"]],
                                     capture_output=True, timeout=140)
            if process.returncode:
                raise RuntimeError("Błąd wyjścia audio: " + process.stderr.decode(errors="replace")[:500])
            result = {"ok": True}
        else:
            raise ValueError("Nieznana operacja głosowa")
        print(json.dumps(result, ensure_ascii=False))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

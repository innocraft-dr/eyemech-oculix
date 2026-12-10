import speech_recognition as sr
import requests
import subprocess
import re
import time
import os
import stan
import serwa
import led
import logging

log = logging.getLogger("mowa")


recognizer = sr.Recognizer()
LM_STUDIO_URL = os.environ.get("LM_STUDIO_URL", "http://127.0.0.1:1234/v1/chat/completions")
API_KEY=os.environ.get("ELEVENLABS_API_KEY", "")
VOICE_ID="JBFqnCBsd6RMkjVDRZzb"
TTS_TIMEOUT = (5, 30)    # (połączenie, odczyt)
TTS_RETRIES = 2
SPEECH_FILE = "speech.mp3"
LLM_TIMEOUT = (3, 120)

_history = []
MAX_HISTORY = 10
KEYWORD = "robot"
FOLLOWUP_WINDOW = 5
SYSTEM_PROMPT = """Jesteś pomocnym asystentem wbudowanym w robota.
		Masz dostęp do oświetlenia LED którego kolor ma mieć związek z kontekstem rozmowy.
		Aby zmienić kolor, dodaj na końcu wiadomości "[LED:R,G,B]" gdzie R,G,B to wartości od 0 do 50."""


def ask_ai(prompt):
 _history.append({"role": "user", "content": prompt})
 if len(_history) > MAX_HISTORY * 2:
  del _history[:-MAX_HISTORY * 2]

 payload = {
  "model": "bielik-11b-v3.0-instruct",
  "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + _history,
  "temperature": 0.7
 }

 try:
  r = requests.post(LM_STUDIO_URL, json=payload, timeout=LLM_TIMEOUT)
  r.raise_for_status()
  reply = r.json()["choices"][0]["message"]["content"]
 except (requests.exceptions.RequestException, ValueError, KeyError, IndexError) as e:
  log.error("LLM: %s: %s:", type(e).__name__, e)
  _history.pop()    # nie zostawiaj pytania bez odpowiedzi
  return "Przepraszam, w tej chwili nie mogę odpowiedzieć."

 _history.append({"role": "assistant", "content": reply})
 return reply

def process_response(text):
 match = re.search(r'\[LED:(\d+),(\d+),(\d+)\]', text)
 if match:
  r, g, b = min(50, int(match.group(1))), min(50, int(match.group(2))), min(50, int(match.group(3)))
  led.set_color(r, g, b)
  text = re.sub(r'\[LED:\d+,\d+,\d+\]', '', text).strip()
 return text

def _tts_fetch(text):
 url = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}"
 headers = {
  "xi-api-key": API_KEY,
  "Content-Type": "application/json",
  "Accept": "audio/mpeg"
 }
 data = {"text": text, "model_id": "eleven_multilingual_v2"}

 for attempt in range(TTS_RETRIES + 1):
  try:
   r = requests.post(url, headers=headers, json=data, timeout=TTS_TIMEOUT)
  except requests.exceptions.Timeout:
   log.error("TTS: przekroczono limit czasu")
   return None
  except requests.exceptions.RequestException as e:
   log.error("TTS: błąd połączenia: %s", e)
   return None

  if r.status_code == 429 or r.status_code >= 500:
   wait = float(r.headers.get("Retry-After", 2 ** attempt))
   log.warning("TTS: HTTP %s, ponawiam za %.1fs", r.status_code, wait)
   time.sleep(wait)
   continue

  try:
   r.raise_for_status()
  except requests.exceptions.HTTPError as e:
   log.error("TTS: %s", e)
   return None

  ctype = r.headers.get("Content-Type", "")
  if not ctype.startswith("audio/"):
   log.error("TTS: nieoczekiwany typ (%s): %s", ctype, r.text[:200])
   return None
  if len(r.content) < 1024:
   log.error("TTS: odpowiedź zbyt krótka (%d B)", len(r.content))
   return None

  return r.content

 log.error("TTS: nieudane po wszystkich próbach")
 return None

def speak(text):
 audio = _tts_fetch(text)
 if audio is None:
  return False

 tmp = SPEECH_FILE + ".part"
 try:
  with open(tmp, "wb") as f:
   f.write(audio)
  os.replace(tmp, SPEECH_FILE)
  subprocess.run(["mpg123", "-q", "-a", "hw:1,0", SPEECH_FILE], timeout=60, check=True)
 except (OSError, subprocess.SubprocessError) as e:
  log.error("Odtwarzanie nieudane: %s", e)
  return False
 return True

def _listen_for_command(timeout, phrase_time_limit):
 try:
  with sr.Microphone() as source:
   recognizer.adjust_for_ambient_noise(source, duration=0.3)
   audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
  return recognizer.recognize_google(audio, language="pl-PL")

 except (sr.WaitTimeoutError, sr.UnknownValueError):
  return None

def _one_turn(command):
 log.info("Komenda: %s", command)
 stan.set(stan.THINKING)
 response = process_response(ask_ai(command))
 log.info("AI: %s", response)
 stan.set(stan.SPEAKING)
 if not speak(response):
  log.warning("Pomijam odtwarzanie, przechodzę do nasłuchu")
 log.info("Okno follow-up %ds...", FOLLOWUP_WINDOW)
 stan.set(stan.LISTENING)
 followup = _listen_for_command(timeout=FOLLOWUP_WINDOW, phrase_time_limit=8)
 if followup is None:
  log.info("Brak follow-up, przechodzę w stan IDLE")
  return None
 return followup.lower().replace(KEYWORD, "").strip() or followup

def voice_loop():
 log.info("Nasłuchuję...")
 error_count = 0
 while True:
  eyes_open = False
  try:
   with sr.Microphone() as source:
    error_count = 0
    recognizer.adjust_for_ambient_noise(source, duration=0.3)
    audio = recognizer.listen(source, timeout=7, phrase_time_limit=12)
   text = recognizer.recognize_google(audio, language="pl-PL").lower()
   log.info("Usłyszano: %s", text)

   if KEYWORD not in text:
    continue

   log.info("Słowo wyzwalające wykryte!")
   stan.set(stan.LISTENING)
   log.debug("Otwieram oczy...")
   serwa.default()
   log.debug("Oczy otwarte")
   eyes_open = True

   log.info("Słucham komendy...")
   command = _listen_for_command(timeout=7, phrase_time_limit=8)
   if command is None:
    log.info("Nie usłyszano komendy")
    continue

   while command is not None:
    command = _one_turn(command)

  except sr.WaitTimeoutError:
   pass
  except sr.UnknownValueError:
   pass
  except Exception:
   error_count += 1
   delay = min(30, 2 ** min(error_count, 5))
   log.exception("Nieoczekiwany błąd (%d z rzędu), pauza %ds", error_count, delay)
   time.sleep(delay)

  finally:
    stan.set(stan.IDLE)
    if eyes_open:
     serwa.calibration()

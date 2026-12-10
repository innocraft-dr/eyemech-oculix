import threading
import signal
import sys
import time
import logging
from logging.handlers import RotatingFileHandler
import kamera
import analiza
import led
import serwa
import mowa
import gesty

logging.basicConfig(
 level=logging.INFO,
 format="%(asctime)s.%(msecs)03d [%(name)s] %(levelname)s: %(message)s",
 datefmt="%H:%M:%S",
 handlers=[logging.StreamHandler(sys.stdout),
           RotatingFileHandler("robot.log", maxBytes=1_000_000, backupCount=3)]
)
log = logging.getLogger("main")
logging.getLogger("werkzeug").setLevel(logging.WARNING)
#logging.getLogger("analiza").setLevel(logging.DEBUG)

WORKERS = {
 "kamera": kamera.camera_loop,
 "detekcja": analiza.detection_loop,
 "serwo": analiza.servo_loop,
 "flask": kamera.run_flask,
 "led": led.led_loop,
 "mruganie": serwa.blink_loop,
 "mowa": mowa.voice_loop,
 "gesty": gesty.gesture_loop
}

RESTART_LIMIT = 3
RESTART_WINDOW = 300
_threads = {}
_restarts = {name: 0 for name in WORKERS}
_started_at = {}

def _start(name):
 t = threading.Thread(target=WORKERS[name], name=name, daemon=True)
 t.start()
 _threads[name] = t
 _started_at[name] = time.monotonic()

def cleanup(sig, frame):
 log.info("Otrzymano sygnał przerwania - zamykanie")
 led.turn_off()
 serwa.calibration()
 sys.exit(0)

signal.signal(signal.SIGINT, cleanup)

serwa.calibration()
for name in WORKERS:
 _start(name)
log.info("Uruchomiono %d wątków", len(_threads))

while True:
 time.sleep(1)
 now = time.monotonic()
 for name, t in list(_threads.items()):
  if t.is_alive():
   continue
  if now - _started_at[name] > RESTART_WINDOW:
   _restarts[name] = 0
  if _restarts[name] >= RESTART_LIMIT:
   log.error("Wątek %s zakończył się ponownie — rezygnuję z restartu", name)
   del _threads[name]
   continue
  _restarts[name] += 1
  log.warning("Wątek %s nie żyje — restart %d/%d", name, _restarts[name], RESTART_LIMIT)
  _start(name)

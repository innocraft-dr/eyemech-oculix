import cv2
from flask import Flask, Response
import threading
import time
import logging

log = logging.getLogger("kamera")

app = Flask(__name__)

camera = None
camera_ok = False

_frame_lock = threading.Lock()
frame_global = None
_frame_counter = 0
_read_errors = 0
_reopen_failures = 0

TARGET_FPS = 30
_frame_interval = 1.0 / TARGET_FPS

REOPEN_AFTER = 30
REOPEN_LIMIT = 3
REOPEN_DELAY = 30.0

def _open_camera():
 global camera, camera_ok
 if camera is not None:
  camera.release()
 camera = cv2.VideoCapture(0)
 camera_ok = camera.isOpened()
 if camera_ok:
  log.info("Kamera otwarta poprawnie")
 else:
  log.warning("Nie udało się otworzyć kamery")
 return camera_ok

_open_camera()

def camera_loop():
 global frame_global, _frame_counter, _read_errors, _reopen_failures
 while True:
  t0 = time.monotonic()

  if not camera_ok or _read_errors >= REOPEN_AFTER:
   _reopen_failures += 1
   if _reopen_failures == REOPEN_LIMIT:
    log.error("Trwała awaria kamery — system pracuje bez obrazu")
   if _reopen_failures >= REOPEN_LIMIT:
    time.sleep(REOPEN_DELAY)
   log.warning("Ponowne otwieranie kamery (próba %d)", _reopen_failures)
   _open_camera()
   _read_errors = 0
   continue

  success, frame = camera.read()
  if success:
   with _frame_lock:
    frame_global = frame
    _frame_counter += 1
   _read_errors = 0
   _reopen_failures = 0
  else:
   _read_errors += 1
   if _read_errors % 30 == 1:
    log.warning("Nieudany odczyt klatki (%d z rzędu)", _read_errors)

  elapsed = time.monotonic() - t0
  sleep_time = _frame_interval - elapsed
  if sleep_time > 0:
   time.sleep(sleep_time)

def get_frame():
 with _frame_lock:
  return frame_global, _frame_counter

def generate_frames():
 while True:
  t0 = time.monotonic()
  frame, _ = get_frame()
  if frame is None:
   time.sleep(0.01)
   continue
  ret, buffer = cv2.imencode('.jpg', frame)
  yield (b'--frame\r\n'
         b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
  elapsed = time.monotonic() - t0
  sleep_time = _frame_interval - elapsed
  if sleep_time > 0:
   time.sleep(sleep_time)

@app.route('/video')
def video():
 return Response(generate_frames(),
                 mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/')
def index():
 return '<img src="/video">'

def run_flask():
 app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)

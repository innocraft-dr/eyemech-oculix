import cv2
import time
import threading
import kamera
import led
import serwa
import stan
import logging

log = logging.getLogger("analiza")

face = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

angle_x = 90
angle_y = 90
Kp = 0.25
deadzone = 20

smooth_cx = 160
smooth_cy = 120
FACE_SMOOTH = 0.3

target_angle_x = 90
target_angle_y = 90
_lock = threading.Lock()

SCALE_W = 320
SCALE_H = 240

_last_counter = -1
_face_lost = False

def detection_loop():
 global target_angle_x, target_angle_y, smooth_cx, smooth_cy
 global _last_counter, _face_lost

 log.info("Detection_loop start")

 while True:
  if stan.get() == stan.IDLE:
   time.sleep(0.1)
   continue
  frame, counter = kamera.get_frame()
  if frame is None or counter == _last_counter:
   time.sleep(0.01)
   continue
  _last_counter = counter

  small = cv2.resize(frame, (SCALE_W, SCALE_H))
  gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
  faces = face.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=3, minSize=(40,40))

  if len(faces) > 0:
   _face_lost = False
   faces = sorted(faces, key=lambda f: f[2]*f[3], reverse=True)
   x, y, w, h = faces[0]

   raw_cx = x + w // 2
   raw_cy = y + h // 2

   smooth_cx += (raw_cx - smooth_cx) * FACE_SMOOTH
   smooth_cy += (raw_cy - smooth_cy) * FACE_SMOOTH

   center_x = SCALE_W // 2
   center_y = SCALE_H // 2

   error_x = smooth_cx - center_x
   error_y = smooth_cy - center_y

   if abs(error_x) < deadzone:
    error_x = 0
   if abs(error_y) < deadzone:
    error_y = 0

   tx = max(30, min(150, 90 - error_x * Kp))
   ty = max(50, min(130, 90 - error_y * Kp))

   log.debug("raw=%.0f, smooth=%.0f, error_x=%.0f, tx=%.1f, ty=%.1f",
             raw_cx, smooth_cx, error_x, tx, ty)

   with _lock:
    target_angle_x = tx
    target_angle_y = ty

  else:
   if not _face_lost:
    _face_lost = True
    with _lock:
     target_angle_x = 90
     target_angle_y = 90

def servo_loop():
 global angle_x, angle_y
 while True:
  if stan.get() == stan.IDLE:
   time.sleep(0.1)
   continue

  with _lock:
   tx = target_angle_x
   ty = target_angle_y

  angle_x += (tx - angle_x) * 0.3
  angle_y += (ty - angle_y) * 0.3

  serwa.move(15, int(angle_x))
  serwa.move(12, int(angle_y))

  time.sleep(0.02)

def analysis_loop():
 threading.Thread(target=detection_loop, daemon=True).start()
 servo_loop()

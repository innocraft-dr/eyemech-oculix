import cv2
import numpy as np
import time
import kamera
import stan
import led
import random
import logging

log = logging.getLogger("gesty")


# Parametry — do dostrojenia
MOTION_THRESHOLD = 25      # próg zmiany piksela (0-255)
MIN_MOTION_AREA = 3000     # minimalny obszar ruchu w pikselach
SWIPE_SPEED = 80           # minimalne przesunięcie środka masy między klatkami
COOLDOWN = 1               # czas ignorowania po wykryciu gestu (sekundy)
VERTICAL_RATIO = 1.5       # ruch poziomy musi byc tyle razy wiekszy niż pionowy

_last_gesture_time = 0
_prev_frame = None
_prev_cx = None
_prev_cy = None
_last_counter = -1


def _random_color():
 return random.randint(10, 50), random.randint(10, 50), random.randint(10, 50)

def _get_motion_center(frame1, frame2):
    diff = cv2.absdiff(frame1, frame2)
    gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, MOTION_THRESHOLD, 255, cv2.THRESH_BINARY)
    kernel = np.ones((5, 5), np.uint8)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)

    area = cv2.countNonZero(thresh)
    if area < MIN_MOTION_AREA:
        return None, None

    # środek masy ruchu
    M = cv2.moments(thresh)
    if M["m00"] == 0:
        return None, None
    cx = int(M["m10"] / M["m00"])
    cy = int(M["m01"] / M["m00"])
    return cx, cy

def gesture_loop():
    global _last_gesture_time, _prev_frame, _prev_cx, _prev_cy, _last_counter
    while True:
        if stan.get() == stan.IDLE:
            _prev_frame = None
            _prev_cx = None
            _prev_cy = None
            time.sleep(0.1)
            continue

        frame, counter = kamera.get_frame()
        if frame is None or counter == _last_counter:
            time.sleep(0.01)
            continue
        _last_counter = counter

        small = cv2.resize(frame, (320, 240))

        if _prev_frame is None:
            _prev_frame = small
            continue

        now = time.time()
        if now - _last_gesture_time < COOLDOWN:
            _prev_frame = small
            _prev_cx = None
            _prev_cy = None
            continue

        cx, cy = _get_motion_center(_prev_frame, small)
        if cx is not None:
            if _prev_cx is not None:
                dx = cx - _prev_cx
                dy = cy - _prev_cy
                if abs(dx) > SWIPE_SPEED and abs(dx) > abs(dy) * VERTICAL_RATIO:
                    if dx < 0:
                        log.info("Machnięcie w prawo — gaszę LEDy")
                        led.set_color(0, 0, 0)
                    else:
                        r, g, b = _random_color()
                        log.info("Machnięcie w lewo — kolor (%d,%d,%d)", r, g, b)
                        led.set_color(r, g, b)
                    _last_gesture_time = now
                    _prev_cx = None
                    _prev_cy = None
                    _prev_frame = small
                    continue
            _prev_cx = cx
            _prev_cy = cy
        else:
            _prev_cx = None
            _prev_cy = None

        _prev_frame = small

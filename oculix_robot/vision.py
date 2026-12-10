import logging
from pathlib import Path
import threading
import time
import subprocess

import cv2

log = logging.getLogger(__name__)


def attention_score(box, width, height, eye_count=0):
    """Estimate engagement from a frontal face, its position/size and visible eyes."""
    if box is None or width <= 0 or height <= 0:
        return 0.0
    x, y, w, h = box
    if w <= 0 or h <= 0:
        return 0.0
    center_x, center_y = x + w / 2, y + h / 2
    offset_x = min(1, abs(center_x - width / 2) / (width / 2))
    offset_y = min(1, abs(center_y - height / 2) / (height / 2))
    centrality = max(0, 1 - 0.65 * offset_x - 0.35 * offset_y)
    size = min(1, w / (width * 0.22))
    eyes = min(1, max(0, eye_count) / 2)
    return round(min(1, 0.42 + 0.25 * centrality + 0.20 * eyes + 0.13 * size), 3)


class Vision:
    def __init__(self, config, controller, stop_event):
        self.options = config["camera"].copy()
        self.processing = config["vision"]
        self.controller = controller
        self.stop_event = stop_event
        self.lock = threading.Condition()
        self.frame = None
        self.counter = 0
        self.frame_at = 0.0
        self.jpeg = None
        self.jpeg_counter = 0
        self.processed_at = 0.0
        self.capture_fps = 0.0
        self.processing_fps = 0.0
        self.size = (0, 0)
        self.face_count = 0
        self.eye_count = 0
        self.attention = False
        self.attention_score = 0.0
        self.error = "Oczekiwanie na pierwszą klatkę"
        self.rotation = self.options["rotation"]
        self.mirror = self.options["mirror"]
        self.orientation_version = 0
        cascade = self.processing.get("cascade", "")
        candidates = [Path(cascade)] if cascade else []
        if hasattr(cv2, "data"):
            candidates.append(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
        candidates.append(Path("/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml"))
        cascade_path = next((path for path in candidates if path.is_file()), None)
        if cascade_path is None:
            raise RuntimeError("Brak klasyfikatora twarzy. Zainstaluj pakiet opencv-data.")
        self.detector = cv2.CascadeClassifier(str(cascade_path))
        if self.detector.empty():
            raise RuntimeError(f"Nie można wczytać klasyfikatora {cascade_path}")
        eye_candidates = []
        if hasattr(cv2, 'data'):
            eye_candidates.append(Path(cv2.data.haarcascades) / 'haarcascade_eye_tree_eyeglasses.xml')
        eye_candidates.append(Path('/usr/share/opencv4/haarcascades/haarcascade_eye_tree_eyeglasses.xml'))
        eye_path = next((path for path in eye_candidates if path.is_file()), None)
        self.eye_detector = cv2.CascadeClassifier(str(eye_path)) if eye_path is not None else None
        if self.eye_detector is not None and self.eye_detector.empty():
            self.eye_detector = None
        cv2.setNumThreads(2)

    def orientation(self, rotation, mirror):
        if type(rotation) is not int or rotation not in (0, 90, 180, 270) or type(mirror) is not bool:
            raise ValueError("Niepoprawny obrót lub odbicie obrazu")
        with self.lock:
            self.rotation, self.mirror = rotation, mirror
            self.orientation_version += 1
            self.jpeg = None
        self.controller.invalidate_face()
        self.controller.command("mode", {"mode": "preview"})

    def capture_loop(self):
        while not self.stop_event.is_set():
            capture = None
            try:
                capture = cv2.VideoCapture(self.options["device"], cv2.CAP_V4L2)
                if not capture.isOpened():
                    raise RuntimeError("Nie można otworzyć kamery USB")
                capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.options["width"])
                capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.options["height"])
                capture.set(cv2.CAP_PROP_FPS, self.options["fps"])
                capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                log.info("Kamera otwarta: %s", self.options["device"])
                previous = time.monotonic()
                first_frame = True
                while not self.stop_event.is_set():
                    ok, frame = capture.read()
                    if not ok or frame is None or not frame.size:
                        raise RuntimeError("Utrata odczytu z kamery USB")
                    if first_frame:
                        first_frame = False
                        # This USB camera applies the control only after streaming starts.
                        # Reapply on each open and discard the warm-up frame.
                        if self.options.get('fixed_fps', True):
                            try:
                                result = subprocess.run(['v4l2-ctl', '-d', self.options['device'],
                                                         '--set-ctrl=exposure_dynamic_framerate=0'],
                                                        capture_output=True, timeout=2)
                                if result.returncode:
                                    log.info('Kamera nie obsługuje stałej liczby klatek; pozostają ustawienia sterownika')
                            except (OSError, subprocess.TimeoutExpired):
                                log.info('Nie można ustawić stałej liczby klatek kamery')
                            previous = time.monotonic()
                            continue
                    now = time.monotonic()
                    with self.lock:
                        self.frame = frame
                        self.frame_at = now
                        self.counter += 1
                        if now > previous:
                            fps = min(120, 1 / (now - previous))
                            self.capture_fps = fps if not self.capture_fps else 0.9 * self.capture_fps + 0.1 * fps
                        self.lock.notify_all()
                    previous = now
            except Exception as exc:
                log.warning("Kamera: %s; ponowna próba za 2 s", exc)
                with self.lock:
                    self.error = str(exc)
                    self.frame = self.jpeg = None
                    self.frame_at = self.processed_at = 0
                    self.capture_fps = 0.0
                    self.lock.notify_all()
                self.controller.invalidate_face()
            finally:
                if capture is not None:
                    capture.release()
            self.stop_event.wait(2)

    def detect_loop(self):
        last_counter = -1
        previous = time.monotonic()
        period = 1 / self.processing["fps"]
        while not self.stop_event.is_set():
            started = time.monotonic()
            with self.lock:
                self.lock.wait_for(lambda: self.stop_event.is_set() or
                                   (self.frame is not None and self.counter != last_counter), timeout=0.5)
                if self.frame is None or self.counter == last_counter:
                    continue
                frame = self.frame.copy()
                timestamp = self.frame_at
                last_counter = self.counter
                rotation, mirror, version = self.rotation, self.mirror, self.orientation_version
            try:
                if rotation:
                    code = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}[rotation]
                    frame = cv2.rotate(frame, code)
                if mirror:
                    frame = cv2.flip(frame, 1)
                height, width = frame.shape[:2]
                small_width = self.processing["width"]
                small_height = round(height * small_width / width)
                small = cv2.resize(frame, (small_width, small_height))
                gray = cv2.equalizeHist(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
                found = self.detector.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5,
                                                       minSize=(self.processing["min_face"],) * 2)
                faces = sorted(found, key=lambda box: int(box[2]) * int(box[3]), reverse=True)
                box, primary_small = None, None
                for i, candidate in enumerate(faces):
                    sx, sy, sw, sh = [int(v) for v in candidate]
                    x, y, w, h = [round(v * width / small_width) for v in (sx, sy, sw, sh)]
                    if i == 0:
                        box = (x, y, w, h)
                        primary_small = (sx, sy, sw, sh)
                    color = (180, 235, 70) if i == 0 else (150, 150, 150)
                    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
                eye_count = self.eye_count if box is not None else 0
                if primary_small is not None and self.eye_detector is not None and last_counter % 3 == 0:
                    sx, sy, sw, sh = primary_small
                    upper_face = gray[sy:sy + max(1, round(sh * 0.68)), sx:sx + sw]
                    minimum = max(6, round(sw * 0.12))
                    eyes = self.eye_detector.detectMultiScale(upper_face, scaleFactor=1.1, minNeighbors=5,
                                                              minSize=(minimum, minimum))
                    eye_count = min(2, len(eyes))
                score = attention_score(box, width, height, eye_count)
                face_ratio = box[2] / width if box is not None and width else 0
                attentive = (face_ratio >= self.processing.get('attention_min_face_ratio', 0.05)
                             and score >= self.processing.get('attention_threshold', 0.72))
                cv2.drawMarker(frame, (width // 2, height // 2), (215, 225, 235), cv2.MARKER_CROSS, 18, 1)
                ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if not ok:
                    raise RuntimeError("Nie udało się zakodować klatki JPEG")
                now = time.monotonic()
                with self.lock:
                    if version != self.orientation_version or self.frame is None:
                        continue
                    self.controller.set_face(box, width, height, timestamp)
                    self.jpeg = encoded.tobytes()
                    self.jpeg_counter += 1
                    self.processed_at = timestamp
                    self.size = (width, height)
                    self.face_count = len(faces)
                    self.eye_count = eye_count
                    self.attention_score = score
                    self.attention = attentive
                    fps = 1 / max(now - previous, 0.001)
                    self.processing_fps = fps if not self.processing_fps else 0.8 * self.processing_fps + 0.2 * fps
                    self.error = None
                    self.lock.notify_all()
                previous = now
            except Exception as exc:
                log.exception("Błąd analizy obrazu")
                with self.lock:
                    self.error = str(exc)
                    self.jpeg = None
                    self.processed_at = 0
                self.controller.invalidate_face()
                self.stop_event.wait(1)
            self.stop_event.wait(max(0, period - (time.monotonic() - started)))

    def status(self):
        with self.lock:
            age = time.monotonic() - self.processed_at if self.processed_at else None
            online = age is not None and age < 2 and self.error is None
            return {
                "online": online, "device": self.options["device"],
                "resolution": list(self.size), "capture_fps": round(self.capture_fps, 1) if online else 0,
                "processing_fps": round(self.processing_fps, 1) if online else 0,
                "age": round(age, 2) if age is not None else None,
                "error": self.error if self.error else (None if online else "Brak świeżego obrazu"),
                "face_count": self.face_count if online else 0,
                "eye_count": self.eye_count if online else 0,
                "attention": self.attention if online else False,
                "attention_score": self.attention_score if online else 0,
                "rotation": self.rotation, "mirror": self.mirror,
            }

    def stream(self):
        sequence = -1
        while not self.stop_event.is_set():
            with self.lock:
                self.lock.wait_for(lambda: self.stop_event.is_set() or
                                   (self.jpeg is not None and self.jpeg_counter != sequence), timeout=1)
                if self.jpeg is None or self.jpeg_counter == sequence:
                    continue
                jpeg, sequence = self.jpeg, self.jpeg_counter
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"

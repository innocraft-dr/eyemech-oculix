"""Test detektora na obrazie przykładowym OpenCV; wymaga internetu."""

import threading
import time
import urllib.request

import cv2
import numpy as np

from oculix_robot.control import EyeController
from oculix_robot.settings import load
from oculix_robot.vision import Vision


def main():
    url = "https://raw.githubusercontent.com/opencv/opencv/4.10.0/samples/data/lena.jpg"
    with urllib.request.urlopen(url, timeout=20) as response:
        data = response.read(2_000_000)
    frame = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert frame is not None
    config = load("config.json")
    controller = EyeController(config)
    stop = threading.Event()
    vision = Vision(config, controller, stop)
    controller.command("mode", {"mode": "tracking"})
    worker = threading.Thread(target=vision.detect_loop, daemon=True)
    try:
        with vision.lock:
            vision.frame = frame
            vision.frame_at = time.monotonic()
            vision.counter = 1
        worker.start()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not controller.status()["face_detected"]:
            time.sleep(0.01)
        assert controller.status()["face_detected"], "Detektor nie znalazł twarzy"
        controller.tick()
        assert controller.status()["servos"]["x"]["angle"] != 90
        print("PASS: rzeczywisty klasyfikator OpenCV wykrył twarz, regulator zmienił symulowane spojrzenie")
        print("Obraz testowy:", url)
    finally:
        stop.set()
        with vision.lock:
            vision.lock.notify_all()
        worker.join(timeout=3)
        assert not worker.is_alive()


if __name__ == "__main__":
    main()

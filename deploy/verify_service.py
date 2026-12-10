"""Sprawdzenie działającej usługi w trybie symulacji, bez komunikacji I²C."""

import json
from pathlib import Path
import re
import time
import urllib.request


BASE = "http://127.0.0.1:5000"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return response.read()


def status():
    return json.loads(get("/api/status"))


def wait_for(predicate):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        current = status()
        if predicate(current):
            return current
        time.sleep(0.05)
    raise AssertionError("Przekroczono czas oczekiwania na stan aplikacji")


def main():
    initial = status()
    if initial["backend"] != "simulation":
        if __package__:
            from .verify_robot import main as verify_robot
        else:
            from verify_robot import main as verify_robot
        verify_robot()
        return
    assert initial["backend"] == "simulation" and not initial["hardware_active"]
    assert initial["camera"]["online"], initial["camera"]
    get("/healthz")
    html = get("/").decode()
    token = re.search(r'name="oculix-token" content="([^"]+)"', html).group(1)
    assert len(get("/static/style.css")) > 100
    assert len(get("/static/app.js")) > 100

    def command(action, **values):
        request = urllib.request.Request(
            BASE + "/api/command", data=json.dumps({"action": action, **values}).encode(),
            headers={"Content-Type": "application/json", "X-Oculix-Token": token},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 200

    try:
        command("gaze", x=105, y=85)
        wait_for(lambda s: s["servos"]["x"]["angle"] == 105 and s["servos"]["y"]["angle"] == 85)
        command("mode", mode="preview")
        before = status()["servos"]["x"]["angle"]
        time.sleep(0.2)
        assert status()["servos"]["x"]["angle"] == before
        command("blink")
        wait_for(lambda s: s["blinking"])
        wait_for(lambda s: not s["blinking"])
        command("mode", mode="tracking")
        assert status()["mode"] == "tracking"

        with urllib.request.urlopen(BASE + "/video", timeout=5) as stream:
            data = b""
            while len(data) < 2_000_000:
                data += stream.read(4096)
                start = data.find(b"\xff\xd8")
                end = data.find(b"\xff\xd9", max(start, 0))
                if start >= 0 and end >= 0:
                    frame = data[start:end + 2]
                    break
            else:
                raise AssertionError("Brak poprawnej klatki JPEG w strumieniu")
        import cv2
        import numpy as np
        decoded = cv2.imdecode(np.frombuffer(frame, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert decoded is not None and decoded.shape[:2] == (480, 640)
        Path("/tmp/oculix-camera-check.jpg").write_bytes(frame)
        print("PASS: health, HTML/CSS/JS, ruch w symulacji, stop, mruganie, tryb śledzenia, JPEG 640x480")
        print("Kamera:", json.dumps(status()["camera"], ensure_ascii=False))
    finally:
        command("center")
        wait_for(lambda s: s["servos"]["x"]["angle"] == 90 and s["servos"]["y"]["angle"] == 90)
        command("mode", mode="preview")


if __name__ == "__main__":
    main()

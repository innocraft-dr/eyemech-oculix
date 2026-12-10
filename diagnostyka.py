"""Diagnostyka Raspberry Pi i kamery USB bez sterowania serwami.

Przykłady:
    python3 diagnostyka.py
    python3 diagnostyka.py --camera 0
    python3 diagnostyka.py --camera /dev/video0 --save-frame obraz.jpg

Nie importuje modułów robota, nie otwiera I2C ani GPIO i nie wysyła
obrazu do sieci. OpenCV jest wymagane tylko dla opcji --camera.
"""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import struct
import sys
import time


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8").strip("\x00\n ")
    except OSError:
        return None


def environment_report():
    os_release = read_text("/etc/os-release")
    distro = None
    for line in (os_release or "").splitlines():
        if line.startswith("PRETTY_NAME="):
            distro = line.partition("=")[2].strip('"')

    devices = {}
    for kind, pattern in (("i2c", "i2c-*"), ("video", "video*")):
        devices[kind] = [
            {"path": str(path), "read_write": os.access(path, os.R_OK | os.W_OK)}
            for path in sorted(Path("/dev").glob(pattern))
        ] if sys.platform.startswith("linux") else []

    return {
        "system": platform.system(),
        "distribution": distro,
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_bits": struct.calcsize("P") * 8,
        "raspberry_pi_model": read_text("/proc/device-tree/model"),
        "devices": devices,
        "modules_available": {
            name: importlib.util.find_spec(name) is not None
            for name in ("cv2", "flask", "smbus2")
        },
        "note": "Obecność pliku /dev/i2c-* nie potwierdza komunikacji z płytką.",
    }


def camera_report(source, frames, save_frame=None):
    try:
        import cv2
    except ImportError as exc:
        return {"ok": False, "error": f"Nie można zaimportować OpenCV: {exc}"}

    capture = None
    try:
        device = int(source) if source.isdecimal() else source
        # Linux: jawnie wybieramy interfejs kamery USB/UVC, bez libcamera.
        backend = cv2.CAP_V4L2 if sys.platform.startswith("linux") else cv2.CAP_ANY
        capture = cv2.VideoCapture(device, backend)
        if not capture.isOpened():
            return {"ok": False, "error": f"Nie można otworzyć kamery: {source}"}

        capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        capture.set(cv2.CAP_PROP_FPS, 15)

        last_frame = None
        received = 0
        failures = 0
        started = time.monotonic()
        for _ in range(frames * 3):
            success, frame = capture.read()
            if success and frame is not None and frame.size:
                last_frame = frame
                received += 1
                if received >= frames:
                    break
            else:
                failures += 1
                time.sleep(0.05)
            if time.monotonic() - started >= 15:
                break

        elapsed = time.monotonic() - started
        if last_frame is None:
            return {"ok": False, "error": "Kamera otwarta, ale brak poprawnych klatek."}

        report = {
            "ok": received == frames,
            "source": source,
            "opencv": cv2.__version__,
            "frames_received": received,
            "frames_requested": frames,
            "read_failures": failures,
            "width": int(last_frame.shape[1]),
            "height": int(last_frame.shape[0]),
            "driver_fps": capture.get(cv2.CAP_PROP_FPS),
            "observed_fps": round(received / max(elapsed, 0.001), 1),
        }
        if received != frames:
            report["error"] = "Test nie odebrał wymaganej liczby klatek."
        if save_frame:
            if not cv2.imwrite(str(save_frame), last_frame):
                report.update(ok=False, error="Nie udało się zapisać obrazu.")
            else:
                report["saved_frame"] = str(save_frame)
        return report
    except (cv2.error, OSError) as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        if capture is not None:
            capture.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", help="Indeks, np. 0, lub ścieżka /dev/video0.")
    parser.add_argument("--frames", type=int, default=30, help="Liczba klatek testu (1–300).")
    parser.add_argument("--save-frame", type=Path, help="Zapis ostatniej klatki do nowego JPG/PNG.")
    args = parser.parse_args()
    if not 1 <= args.frames <= 300:
        parser.error("--frames musi być z zakresu 1–300.")
    if args.save_frame is not None:
        if args.camera is None:
            parser.error("--save-frame wymaga --camera.")
        if args.save_frame.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            parser.error("--save-frame wymaga rozszerzenia .jpg, .jpeg lub .png.")
        if args.save_frame.exists():
            parser.error("Plik obrazu już istnieje; podaj nową nazwę.")
    if args.camera is not None and not (
        args.camera.isdecimal() or args.camera.startswith("/dev/video")
    ):
        parser.error("--camera przyjmuje indeks >= 0 lub lokalne /dev/video…")

    report = environment_report()
    if args.camera is not None:
        report["camera_test"] = camera_report(args.camera, args.frames, args.save_frame)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.camera is not None and not report["camera_test"]["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nPrzerwano diagnostykę.", file=sys.stderr)
        raise SystemExit(130)

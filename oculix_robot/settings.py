import json
import math
from pathlib import Path


def number(value, lower, upper, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name}: wymagana liczba")
    if not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f"{name}: dozwolony zakres {lower}–{upper}")
    return value


def validate(config):
    from .voice import voice_config
    voice_config(config)
    if config["servos"]["backend"] != "simulation":
        raise ValueError("Pozostaw servos.backend=simulation dla zgodności konfiguracji. Sterowanie sprzętem wybiera panel.")
    camera = config["camera"]
    if camera["rotation"] not in (0, 90, 180, 270):
        raise ValueError("Obrót kamery: 0, 90, 180 lub 270 stopni")
    if not isinstance(camera["mirror"], bool):
        raise ValueError("camera.mirror musi mieć wartość true albo false")
    if type(camera.get('fixed_fps', True)) is not bool:
        raise ValueError('camera.fixed_fps musi mieć wartość true albo false')
    for key, low, high in (("width", 160, 1920), ("height", 120, 1080), ("fps", 1, 60)):
        number(camera[key], low, high, f"camera.{key}")
    if not isinstance(camera["device"], str) or not camera["device"].startswith("/dev/"):
        raise ValueError("Wymagana lokalna kamera /dev/video… lub /dev/v4l/by-id/…")
    number(config["vision"]["fps"], 1, 30, "vision.fps")
    number(config["vision"]["width"], 160, 640, "vision.width")
    number(config["vision"]["min_face"], 20, 200, "vision.min_face")
    number(config["vision"].get('attention_min_face_ratio', 0.05), 0.02, 0.3,
           'vision.attention_min_face_ratio')
    number(config["vision"].get('attention_threshold', 0.72), 0.5, 0.95,
           'vision.attention_threshold')
    channels = config["servos"]["channels"]
    if set(channels) != {"x", "y", "top_right", "bottom_right", "bottom_left", "top_left"}:
        raise ValueError("Konfiguracja wymaga sześciu nazwanych serw")
    used = set()
    for name, servo in channels.items():
        channel = servo["channel"]
        if type(channel) is not int or not 0 <= channel <= 15 or channel in used:
            raise ValueError(f"{name}: niepoprawny lub powtórzony kanał")
        used.add(channel)
        number(servo["min"], 0, 180, name)
        number(servo["max"], servo["min"], 180, name)
        number(servo["neutral"], servo["min"], servo["max"], name)
        if name not in ("x", "y"):
            number(servo["closed"], servo["min"], servo["max"], name)
    track = config["tracking"]
    number(track["gain"], 0, 90, "tracking.gain")
    number(track["deadzone"], 0, 0.5, "tracking.deadzone")
    number(track["max_speed"], 1, 180, "tracking.max_speed")
    number(track["face_timeout"], 0.1, 3, "tracking.face_timeout")
    from .tracking import DEFAULTS
    for name, lower, upper in (('prediction_seconds', 0, 2), ('prediction_degrees', 0, 30),
                               ('lookahead', 0, 0.3), ('horizontal_fov', 20, 120), ('vertical_fov', 20, 100),
                               ('velocity_window', 0.15, 0.8), ('return_seconds', 0.5, 10),
                               ('return_speed', 5, 180), ('blink_hold_seconds', 0.1, 1.5)):
        number(track.get(name, DEFAULTS[name]), lower, upper, 'tracking.' + name)
    acquire_frames = track.get('acquire_frames', DEFAULTS['acquire_frames'])
    if type(acquire_frames) is not int or not 2 <= acquire_frames <= 10:
        raise ValueError('tracking.acquire_frames: dozwolony zakres 2–10')
    for axis in ("x", "y"):
        if track[f"direction_{axis}"] not in (-1, 1):
            raise ValueError("Kierunek osi musi wynosić -1 albo 1")
    if not isinstance(track["auto_blink"], bool):
        raise ValueError("tracking.auto_blink musi mieć wartość true albo false")
    return config


def load(path):
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))

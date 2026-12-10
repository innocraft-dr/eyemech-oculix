"""Weryfikacja wdrożonego panelu: zapis profilu i wyłączanie PWM, bez pozycji."""

import json
from pathlib import Path
import re
import urllib.error
import urllib.request

from oculix_robot.advanced import AdvancedControl
from oculix_robot.settings import load


BASE = "http://127.0.0.1:5000"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return response.read()


def main():
    html = get("/").decode()
    assert 'id="advanced-panel"' in html and 'id="adv-stop"' in html
    assert len(get("/static/servo-live.js")) > 100
    token = re.search(r'name="oculix-token" content="([^"]+)"', html).group(1)

    def post(data, owner=""):
        request = urllib.request.Request(BASE + "/api/advanced", data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json", "X-Oculix-Token": token, "X-Oculix-Operator": owner})
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)

    initial = json.loads(get("/api/advanced"))
    assert not initial["armed"], "Operator używa kalibracji — test nie będzie przerywał sesji"
    # Acquiring a session only switches all outputs off and sets 50 Hz.
    # Never call initialize or any valid position command on the deployed robot.
    armed = post({"action": "arm", "channel": 0, "present": True})
    owner = armed["operator"]
    try:
        assert armed["state"]["output"] == "off"
        post({"action": "heartbeat"}, owner)
        assert armed["state"]["last_commanded"] == initial["last_commanded"]
    finally:
        post({"action": "stop"}, owner)

    original = json.loads(get("/api/advanced"))["profile"]
    saved = post({"action": "save", "profile": original})["state"]["profile"]
    assert saved["revision"] == original["revision"] + 1
    assert saved["mapping"] == original["mapping"] and saved["channels"] == original["channels"]
    profile_path = Path("data/servo_profile.json")
    assert json.loads(profile_path.read_text(encoding="utf-8")) == saved
    restored = AdvancedControl(load("config.json"), profile_path)
    assert restored.profile == saved and not restored.state()["armed"]
    assert not json.loads(get("/api/status"))["hardware_active"]
    print("PASS: HTML/JS, sesja pojedynczego kanału, I²C pod usługą, wyłączenie PWM, zapis profilu, ponowne wczytanie")
    print("Nie wysłano żadnej pozycji serwa. Wszystkie testy ruchu są wykonywane na atrapach w testach jednostkowych.")
    print("Profil:", profile_path.resolve(), "revision:", saved["revision"])


if __name__ == "__main__":
    main()

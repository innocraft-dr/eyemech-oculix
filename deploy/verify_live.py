"""Inspect live-control deployment without issuing any servo positions."""

import json
import re
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5000"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return response.read()


def main():
    html = get("/").decode()
    assert 'id="adv-go-min"' in html and 'id="adv-go-max"' in html
    assert 'id="adv-present"' not in html and 'id="adv-verified"' not in html
    assert "servo-live.js" in html and "queueMotion('live_move'" in get("/static/servo-live.js").decode()
    state = json.loads(get("/api/status"))
    assert state["version"] == "0.4.1" and state["power"]["available"]
    assert 'id="adv-speed"' in html and 'id="adv-speed-value"' in html
    advanced = json.loads(get("/api/advanced"))
    assert "sweeping" in advanced and "live" in advanced
    assert all(5 <= channel["speed"] <= 360 for channel in advanced["profile"]["channels"].values())
    token = re.search(r'name="oculix-token" content="([^"]+)"', html).group(1)
    # A deliberately invalid range is rejected before acquiring a servo.
    request = urllib.request.Request(BASE + "/api/advanced",
        data=b'{"action":"live_move","angle":90,"min":100,"max":80}',
        headers={"Content-Type": "application/json", "X-Oculix-Token": token})
    try:
        urllib.request.urlopen(request, timeout=5)
    except urllib.error.HTTPError as error:
        assert error.code == 400
    else:
        raise AssertionError("Invalid range was accepted")
    print("PASS: v0.4.1 live slider, per-channel speed 5–360 deg/s, profile and Power off available.")
    print("No position or sweep command sent. Saved profile revision:", advanced["profile"]["revision"])


if __name__ == "__main__":
    main()

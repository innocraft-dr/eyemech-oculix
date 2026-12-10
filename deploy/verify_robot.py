"""Read-only checks of the main hardware controller; no arm or move requests."""

import json
import re
import urllib.error
import urllib.request
from oculix_robot import __version__

BASE = "http://127.0.0.1:5000"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return response.read()


def main():
    html = get("/").decode()
    assert 'id="main-control-note"' in html and "robot-controls.js" in html
    assert len(get("/static/robot-controls.js")) > 100
    main_state = json.loads(get("/api/status"))
    advanced = json.loads(get("/api/advanced"))
    assert main_state["version"] == __version__
    assert 'id="main-speed-eyes"' in html and 'id="main-speed-lids"' in html
    assert 'robot-speeds.js' in html and len(get('/static/robot-speeds.js')) > 100
    assert main_state["backend"] == "lu9685" and main_state["robot"]["available"]
    profile = advanced["profile"]
    assert main_state["robot"]["profile_revision"] == profile["revision"]
    for role, channel in profile["mapping"].items():
        servo, configured = main_state["servos"][role], profile["channels"][str(channel)]
        assert servo["channel"] == channel
        for key in ("min", "max", "speed", "inverted"):
            assert servo[key] == configured[key], (role, key)
        assert servo["neutral"] == configured["zero" if role in ("x", "y") else "open"]
        if role not in ("x", "y"):
            assert servo["closed"] == configured["closed"]
    token = re.search(r'name="oculix-token" content="([^"]+)"', html).group(1)
    # A request with an invalid operator cannot activate hardware.
    request = urllib.request.Request(BASE + "/api/command", data=b'{"action":"center"}',
        headers={"Content-Type": "application/json", "X-Oculix-Token": token, "X-Oculix-Robot": "invalid-verification-token"})
    try:
        urllib.request.urlopen(request, timeout=5)
    except urllib.error.HTTPError as error:
        assert error.code == 403
    else:
        raise AssertionError("A command without an operator session was accepted")
    print("PASS: main control uses the exact saved mapping, limits, speed, zero, lid points and directions.")
    print("Profile revision:", profile["revision"], "Mapping:", profile["mapping"])
    print("Lids with identical open/closed:", main_state["robot"]["unchanging_lids"])
    print("No physical movement requested by this check.")


if __name__ == "__main__":
    main()

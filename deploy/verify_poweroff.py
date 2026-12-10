"""Read-only deployment check; never submit a real shutdown request."""

import json
from pathlib import Path
import re
import subprocess
import urllib.error
import urllib.request


BASE = "http://127.0.0.1:5000"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return response.read()


def main():
    html = get("/").decode()
    assert 'id="power-off"' in html and 'id="power-dialog"' in html
    assert len(get("/static/power.js")) > 100
    state = json.loads(get("/api/status"))
    assert state["power"]["available"] and not state["power"]["pending"], state["power"]
    assert not Path("/run/oculix-power/request").exists()
    token = re.search(r'name="oculix-token" content="([^"]+)"', html).group(1)
    # Both requests must be rejected before hardware or power-off actions.
    for payload, headers, code in (({"confirmed": True}, {}, 403),
                                   ({"confirmed": False}, {"X-Oculix-Token": token}, 400)):
        request = urllib.request.Request(BASE + "/api/poweroff", data=json.dumps(payload).encode(),
                    headers={"Content-Type": "application/json", **headers})
        try:
            urllib.request.urlopen(request, timeout=5)
        except urllib.error.HTTPError as error:
            assert error.code == code, error.code
        else:
            raise AssertionError("Invalid power-off request was not rejected")
    for unit in ("oculix.service", "oculix-poweroff.path"):
        subprocess.run(["systemctl", "is-active", "--quiet", unit], check=True)
        subprocess.run(["systemctl", "is-enabled", "--quiet", unit], check=True)
    assert not Path("/run/oculix-power/request").exists()
    print("PASS: Power off button, confirmation, CSRF, active systemd handler, no shutdown scheduled.")


if __name__ == "__main__":
    main()

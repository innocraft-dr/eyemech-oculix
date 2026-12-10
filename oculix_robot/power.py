"""Request a fixed systemd power-off action without granting the web app root."""

from pathlib import Path
import subprocess
import threading


def shutdown_service_ready():
    try:
        result = subprocess.run(
            ["/usr/bin/systemctl", "is-active", "--quiet", "oculix-poweroff.path"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=3, check=False,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class PowerControl:
    def __init__(self, advanced, request_path="/run/oculix-power/request", ready=shutdown_service_ready):
        self.advanced = advanced
        self.request_path = Path(request_path)
        self.ready = ready
        self.lock = threading.Lock()
        self.pending = False
        self.available = self.request_path.parent.is_dir() and ready()

    def state(self):
        with self.lock:
            return {"available": self.available, "pending": self.pending}

    def request(self, confirmed):
        if confirmed is not True:
            raise ValueError("Potwierdź wyłączenie Raspberry Pi.")
        with self.lock:
            if self.pending:
                return
            if not self.request_path.parent.is_dir() or not self.ready():
                self.available = False
                raise OSError("Wyłączanie systemu jest niedostępne. Wymagana instalacja usługi Power off.")
            # The servo lock covers stopping PWM, blocking new sessions, and
            # publishing the request. A concurrent arm cannot slip between them.
            self.advanced.shutdown(lambda: self.request_path.touch(exist_ok=True))
            self.available = True
            self.pending = True

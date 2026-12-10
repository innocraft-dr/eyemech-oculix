"""Profile kalibracji, sterowanie na żywo i test ruchu serw."""

import copy
import hmac
import json
from pathlib import Path
import secrets
import threading
import time

from .calibrate import LU9685


ROLES = {
    "x": "Oczy — lewo / prawo", "y": "Oczy — góra / dół",
    "top_right": "Górna prawa powieka", "bottom_right": "Dolna prawa powieka",
    "bottom_left": "Dolna lewa powieka", "top_left": "Górna lewa powieka",
}
DEFAULT_SPEED = 30
MIN_SPEED = 5
MAX_SPEED = 360


def integer(value, lo, hi, name):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{name}: wymagana liczba całkowita {lo}–{hi}")
    return value


def defaults(config):
    return {
        "revision": 0,
        "mapping": {role: servo["channel"] for role, servo in config["servos"]["channels"].items()},
        "channels": {str(channel): {"min": 45, "max": 135, "zero": 90, "open": 90, "closed": 90,
                                    "inverted": False, "verified": False, "speed": DEFAULT_SPEED} for channel in range(16)},
    }


def validate_profile(data):
    if not isinstance(data, dict) or set(data) != {"revision", "mapping", "channels"}:
        raise ValueError("Niepoprawny profil kalibracji")
    integer(data["revision"], 0, 2**31 - 1, "Wersja profilu")
    data = copy.deepcopy(data)
    mapping, channels = data["mapping"], data["channels"]
    if not isinstance(mapping, dict) or set(mapping) != set(ROLES):
        raise ValueError("Przypisz wszystkie sześć elementów robota")
    for role, channel in mapping.items():
        integer(channel, 0, 15, ROLES[role])
    if len(set(mapping.values())) != 6:
        raise ValueError("Jeden kanał nie może być przypisany do dwóch elementów")
    if not isinstance(channels, dict) or set(channels) != {str(i) for i in range(16)}:
        raise ValueError("Profil wymaga kanałów 0–15")
    for channel, value in channels.items():
        if not isinstance(value, dict):
            raise ValueError(f"CH {channel}: niepoprawny zestaw parametrów")
        # Profiles from v0.3.0 keep their exact limits/mapping and old speed.
        value.setdefault("speed", DEFAULT_SPEED)
        if set(value) != {"min", "max", "zero", "open", "closed", "inverted", "verified", "speed"}:
            raise ValueError(f"CH {channel}: niepoprawny zestaw parametrów")
        integer(value["speed"], MIN_SPEED, MAX_SPEED, f"CH {channel}, prędkość °/s")
        for key in ("min", "max", "zero", "open", "closed"):
            integer(value[key], 0, 180, f"CH {channel}, {key}")
        if not value["min"] < value["max"] or not all(value["min"] <= value[k] <= value["max"] for k in ("zero", "open", "closed")):
            raise ValueError(f"CH {channel}: zero, otwarcie i zamknięcie muszą mieścić się pomiędzy min i max")
        for key in ("inverted", "verified"):
            if type(value[key]) is not bool:
                raise ValueError(f"CH {channel}: {key} musi być true/false")
    return data


class AdvancedControl:
    LEASE_SECONDS = 20
    PULSE_SECONDS = 0.25
    LIVE_LEASE_SECONDS = 3
    HOLD_SECONDS = 1

    def __init__(self, config, path, driver_factory=None, clock=time.monotonic, timer_factory=threading.Timer):
        self.path = Path(path)
        self.driver_factory = driver_factory or (lambda: LU9685(self.path.parent / "hardware.lock"))
        self.clock, self.timer_factory = clock, timer_factory
        self.lock = threading.RLock()
        self.profile = validate_profile(json.loads(self.path.read_text(encoding="utf-8"))) if self.path.exists() else defaults(config)
        self.driver = None
        self.owner = None
        self.deadline = 0
        self.channel = None
        self.reference = None
        self.last_commanded = {i: None for i in range(16)}
        self.timer = None
        self.generation = 0
        self.output = "not_checked"
        self.error = None
        self.shutting_down = False
        self.live = False
        self.target = None
        self.sweeping = False
        self.limits = None
        self.motion_position = None
        self.last_tick = self.clock()
        self.hold_until = None
        self.turn_at = 0
        self.speed = DEFAULT_SPEED  # Command rate, not measured shaft velocity.
        self.robot_session = False
        self.robot_sent = {}

    def owned(self, token):
        return isinstance(token, str) and self.owner is not None and hmac.compare_digest(token, self.owner)

    def require_owner(self, token):
        if self.clock() >= self.deadline and self.owner:
            self._stop()
        if not self.owned(token):
            raise PermissionError("Włącz sterowanie w tej karcie. Sesja mogła wygasnąć.")

    def state(self, token=None):
        with self.lock:
            return {"armed": self.owner is not None, "owned": self.owned(token), "channel": self.channel,
                    "reference": self.reference, "last_commanded": self.last_commanded.copy(),
                    "output": self.output, "error": self.error, "shutting_down": self.shutting_down,
                    "remaining": max(0, round(self.deadline - self.clock())) if self.owner else 0,
                    "profile": copy.deepcopy(self.profile), "roles": ROLES,
                    "pulse_seconds": self.PULSE_SECONDS, "live": self.live,
                    "target": self.target, "sweeping": self.sweeping,
                    "limits": self.limits, "speed": self.speed, "robot_session": self.robot_session}

    def _stop(self):
        self.generation += 1
        if self.timer:
            self.timer.cancel()
            self.timer = None
        driver, self.driver = self.driver, None
        self.owner = None
        self.reference = None
        self.channel = None
        self.live, self.sweeping = False, False
        self.robot_session = False
        self.robot_sent = {}
        self.target = self.motion_position = self.limits = self.hold_until = None
        if driver is not None:
            try:
                driver.__exit__(None, None, None)
                self.output = "off"
            except OSError as exc:
                self.output = "unknown"
                self.error = f"Nie potwierdzono wyłączenia PWM: {exc}. Odłącz zasilanie serw."

    def stop(self):
        with self.lock:
            if self.driver is None:
                # Emergency stop is available even without an armed browser session.
                try:
                    with self.driver_factory() as driver:
                        driver.off()
                    self.output, self.error = "off", None
                except OSError as exc:
                    self.output = "unknown"
                    self.error = f"Wyłączenie PWM niepotwierdzone: {exc}. Odłącz zasilanie serw."
                self.owner = None
            else:
                self.error = None
                self._stop()
            if self.output == "unknown":
                raise OSError(self.error)

    def close(self):
        with self.lock:
            self._stop()

    def release(self, token):
        with self.lock:
            if self.owned(token):
                self.stop()

    def shutdown(self, schedule):
        with self.lock:
            if self.shutting_down:
                return
            self.stop()
            self.shutting_down = True
            try:
                schedule()
            except BaseException:
                self.shutting_down = False
                raise

    def tick(self):
        with self.lock:
            now = self.clock()
            if self.owner and now >= self.deadline:
                self._stop()
                return
            elapsed = min(0.1, max(0, now - self.last_tick))
            self.last_tick = now
            if self.live and self.target is not None:
                try:
                    self._advance(now, elapsed)
                except OSError as exc:
                    self.error = f"Błąd sterowania: {exc}. Sprawdź zasilanie i I²C."
                    self._stop()

    def arm(self, channel, present, live=False):
        integer(channel, 0, 15, "Kanał")
        if type(live) is not bool:
            raise ValueError("Niepoprawny tryb sterowania")
        if present is not True:
            raise ValueError("Potwierdź obecność przy robocie i dostęp do odłączenia zasilania")
        with self.lock:
            if self.shutting_down:
                raise ValueError("Raspberry Pi jest wyłączane. Sterowanie jest zablokowane.")
            self.tick()
            if self.owner:
                raise ValueError("Sterowanie jest już włączone w jednej z kart. Najpierw wyłącz PWM.")
            driver = self.driver_factory()
            try:
                driver.__enter__()
            except OSError as exc:
                raise OSError(f"Nie można otworzyć sterownika. Zamknij kalibrację SSH i sprawdź I²C: {exc}") from exc
            self.driver = driver
            try:
                driver.off()
                driver.frequency_50hz()
            except OSError:
                self._stop()
                raise
            self.owner = secrets.token_urlsafe(24)
            self.live = live
            self.deadline = self.clock() + (self.LIVE_LEASE_SECONDS if live else self.LEASE_SECONDS)
            self.channel, self.reference = channel, None
            self.output, self.error = "off", None
            if live:
                self.speed = self.profile["channels"][str(channel)]["speed"]
                self.reference = self.last_commanded[channel]
                self.motion_position = self.reference
                self.last_tick = self.clock()
                self._watch_live(self.generation)
            return self.owner

    def heartbeat(self, token):
        with self.lock:
            self.require_owner(token)
            self.deadline = self.clock() + (self.LIVE_LEASE_SECONDS if self.live else self.LEASE_SECONDS)

    def arm_robot(self):
        with self.lock:
            token = self.arm(self.profile["mapping"]["x"], True, live=True)
            self.robot_session = True
            self.channel = None
            self.reference = self.motion_position = None
            return token

    def robot_pose(self, token, positions):
        with self.lock:
            self.require_owner(token)
            if not self.robot_session:
                raise PermissionError("Brak sesji sterowania robotem")
            if not isinstance(positions, dict) or not set(positions) <= set(ROLES):
                raise ValueError("Niepoprawny zestaw osi/powiek")
            validated = {}
            for role, angle in positions.items():
                channel = self.profile["mapping"][role]
                settings = self.profile["channels"][str(channel)]
                validated[channel] = integer(angle, settings["min"], settings["max"], role)
            for channel, angle in validated.items():
                if self.robot_sent.get(channel) == angle:
                    continue
                try:
                    self.driver.position(channel, angle)
                except OSError as exc:
                    self.last_commanded[channel] = None
                    self.error = f"Błąd sterowania CH {channel}: {exc}"
                    self._stop()
                    raise
                self.last_commanded[channel] = angle
                self.robot_sent[channel] = angle
                self.output = "on"

    def _watch_live(self, generation):
        """Independent watchdog also releases PWM if the motion loop stops."""
        with self.lock:
            if generation != self.generation or not self.live or self.owner is None:
                return
            now = self.clock()
            if now >= self.deadline or ((self.target is not None or self.robot_session) and now - self.last_tick > 0.75):
                self._stop()
                return
            self.timer = self.timer_factory(0.5, lambda: self._watch_live(generation))
            self.timer.daemon = True
            self.timer.start()

    def live_move(self, token, angle, minimum, maximum, speed=None):
        integer(minimum, 0, 179, "Minimum")
        integer(maximum, 1, 180, "Maksimum")
        if minimum >= maximum:
            raise ValueError("Minimum musi być mniejsze od maksimum")
        integer(angle, minimum, maximum, "Pozycja")
        if speed is not None:
            integer(speed, MIN_SPEED, MAX_SPEED, "Prędkość °/s")
        with self.lock:
            self.require_owner(token)
            if not self.live or self.robot_session:
                raise ValueError("Odśwież panel, aby korzystać ze sterowania suwakiem")
            if speed is not None:
                self.speed = speed
            self.limits = (minimum, maximum)
            self.target, self.sweeping, self.hold_until, self.turn_at = angle, False, None, 0
            self.heartbeat(token)
            # No feedback is available: the first requested angle establishes
            # a reference. Subsequent targets are approached gradually by tick().
            if self.reference is None or not minimum <= self.reference <= maximum:
                self._write_live(angle)
                self.motion_position = float(angle)
            elif self.output != "on":
                self._write_live(self.reference)
                self.motion_position = float(self.reference)

    def live_sweep(self, token, angle, minimum, maximum, speed=None):
        with self.lock:
            self.live_move(token, angle, minimum, maximum, speed)
            self.sweeping = True
            self.target = maximum if self.reference < maximum else minimum

    def live_speed(self, token, speed):
        integer(speed, MIN_SPEED, MAX_SPEED, "Prędkość °/s")
        with self.lock:
            self.require_owner(token)
            if not self.live or self.robot_session:
                raise ValueError("Prędkość można zmieniać w trybie sterowania na żywo")
            self.speed = speed
            self.heartbeat(token)

    def _write_live(self, angle):
        try:
            self.driver.position(self.channel, angle)
        except OSError as exc:
            self.last_commanded[self.channel] = None
            self.error = f"Nie wysłano pozycji: {exc}"
            self._stop()
            raise
        self.reference = angle
        self.last_commanded[self.channel] = angle
        self.output = "on"

    def _advance(self, now, elapsed):
        if self.turn_at and now < self.turn_at:
            return
        difference = self.target - self.motion_position
        distance = min(abs(difference), self.speed * elapsed)
        self.motion_position += distance if difference > 0 else -distance
        commanded = round(self.motion_position)
        if commanded != self.reference:
            self._write_live(commanded)
        if abs(self.motion_position - self.target) < 1e-6:
            if self.sweeping:
                self.target = self.limits[0] if self.target == self.limits[1] else self.limits[1]
                self.turn_at = now + 0.3
            elif self.hold_until is None:
                self.hold_until = now + self.HOLD_SECONDS
            elif now >= self.hold_until:
                try:
                    self.driver.disable(self.channel)
                except OSError:
                    self.last_commanded[self.channel] = None
                    raise
                self.output = "off"
                self.target = None

    def resume(self, token, confirmed):
        with self.lock:
            self.require_owner(token)
            if self.robot_session:
                raise ValueError("Najpierw zakończ sterowanie główne")
            if confirmed is not True or self.last_commanded[self.channel] is None:
                raise ValueError("Brak wcześniejszej pozycji lub potwierdzenia, że mechanizm nie zmienił położenia")
            if self.output == "on":
                raise ValueError("Poczekaj na zakończenie testu")
            self.reference = self.last_commanded[self.channel]

    def _finish(self, generation, channel):
        with self.lock:
            if generation != self.generation or self.driver is None:
                return
            self.timer = None
            try:
                self.driver.disable(channel)
                self.output = "off"
            except OSError as exc:
                self.last_commanded[channel] = None
                self.reference = None
                self.error = f"Błąd wyłączenia kanału: {exc}. Sprawdź serwo i odłącz zasilanie, jeśli napiera."
                self._stop()

    def move(self, token, angle=None, delta=None, initialize=False, linkage_free=False):
        with self.lock:
            self.require_owner(token)
            if self.live:
                raise ValueError("Użyj suwaka sterowania na żywo")
            if self.output == "on":
                raise ValueError("Trwa poprzedni test; poczekaj na wyłączenie PWM")
            settings = self.profile["channels"][str(self.channel)]
            if initialize:
                if linkage_free is not True:
                    raise ValueError("Pierwsze 90° wymaga mechanicznego odpięcia tego serwa")
                if self.reference is not None:
                    raise ValueError("Pozycja odniesienia jest już ustalona; użyj kroków 1°")
                target = 90
            else:
                if self.reference is None:
                    raise ValueError("Najpierw ustaw pierwsze 90° bez mechanizmu albo potwierdź wznowienie znanej pozycji")
                if delta is not None:
                    integer(delta, -1, 1, "Krok")
                    if delta == 0:
                        raise ValueError("Wybierz krok -1 albo +1")
                    target = self.reference + delta * (-1 if settings["inverted"] else 1)
                else:
                    target = integer(angle, 0, 180, "Pozycja")
                if not settings["min"] <= target <= settings["max"]:
                    raise ValueError("Pozycja wykracza poza zapisany zakres kanału")
                if not settings["verified"] and (abs(target - self.reference) > 1 or not 45 <= target <= 135):
                    raise ValueError("Nieskalibrowane serwo: tylko kroki 1° w zakresie 45–135°")
            self.generation += 1
            generation = self.generation
            try:
                self.driver.position(self.channel, target)
                self.reference = target
                self.last_commanded[self.channel] = target
                self.output = "on"
                self.timer = self.timer_factory(self.PULSE_SECONDS, lambda: self._finish(generation, self.channel))
                self.timer.daemon = True
                self.timer.start()
            except BaseException:
                self.last_commanded[self.channel] = None
                self.reference = None
                self._stop()
                raise

    def save(self, profile, token=None):
        candidate = validate_profile(profile)
        with self.lock:
            if self.shutting_down:
                raise ValueError("Raspberry Pi jest wyłączane. Zapis jest zablokowany.")
            if self.owner and not self.owned(token):
                raise PermissionError("Inna karta steruje serwem. Najpierw zakończ jej sesję.")
            if candidate["revision"] != self.profile["revision"]:
                raise ValueError("Ustawienia zmieniono w innej karcie. Wczytaj aktualny profil.")
            self._stop()
            if self.output == "unknown":
                raise OSError(self.error)
            return self._write_profile(candidate)

    def set_group_speed(self, token, group, speed):
        """Persist only speed fields; keep a running main session and its targets."""
        integer(speed, MIN_SPEED, MAX_SPEED, "Prędkość °/s")
        if group not in ("eyes", "lids"):
            raise ValueError("Wybierz prędkość oczu albo powiek")
        with self.lock:
            if self.shutting_down:
                raise ValueError("Raspberry Pi jest wyłączane. Zapis jest zablokowany.")
            if not self.path.exists():
                raise ValueError("Najpierw zapisz kalibrację serw")
            if self.owner or token:
                self.require_owner(token)
                if not self.robot_session:
                    raise PermissionError("Najpierw zakończ kalibrację pojedynczego serwa")
            candidate = copy.deepcopy(self.profile)
            for role, channel in candidate["mapping"].items():
                if (role in ("x", "y")) == (group == "eyes"):
                    candidate["channels"][str(channel)]["speed"] = speed
            if candidate == self.profile:
                return candidate
            return self._write_profile(candidate)

    def _write_profile(self, candidate):
        """Called under self.lock, after validation and any required PWM stop."""
        candidate["revision"] += 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(candidate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temporary.replace(self.path)
        except OSError as exc:
            raise OSError(f"Nie zapisano profilu; poprzednie ustawienia zachowano: {exc}") from exc
        self.profile = candidate
        return copy.deepcopy(candidate)

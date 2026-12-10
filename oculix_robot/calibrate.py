"""Ręczna kalibracja LU9685 przez SSH. Nie jest importowana przez usługę WWW."""

import argparse
import json
import math
from pathlib import Path
import signal
import time


ROBOT_CHANNELS = (0, 3, 6, 9, 12, 15)
MARKS = ("min", "max", "neutral", "open", "closed")


class LU9685:
    def __init__(self, lock_path="data/hardware.lock"):
        self.bus = None
        self.lock_file = None
        self.lock_path = Path(lock_path)

    def __enter__(self):
        import fcntl
        from smbus2 import SMBus

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_file = self.lock_path.open("a")
        try:
            fcntl.flock(self.lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.bus = SMBus(1)
        except BaseException:
            self.lock_file.close()
            raise
        return self

    def write(self, payload):
        from smbus2 import i2c_msg
        self.bus.i2c_rdwr(i2c_msg.write(0x00, payload))

    def disable(self, channel):
        self.write([channel, 0xFF])

    def off(self):
        errors = []
        for channel in range(20):
            try:
                self.disable(channel)
            except OSError as exc:
                errors.append(f"CH{channel}: {exc}")
        if errors:
            raise OSError("Nie potwierdzono wyłączenia PWM. Odłącz zasilanie serw. " + "; ".join(errors))

    def frequency_50hz(self):
        self.write([0xFC, 0x00, 50])

    def position(self, channel, angle):
        if type(channel) is not int or not 0 <= channel <= 15:
            raise ValueError("Kanał musi należeć do zakresu 0–15")
        if type(angle) is not int or not 0 <= angle <= 180:
            raise ValueError("Pozycja protokołu musi należeć do zakresu 0–180°")
        self.write([channel, angle])

    def __exit__(self, *exc_info):
        try:
            self.off()
        finally:
            try:
                self.bus.close()
            finally:
                self.lock_file.close()


class CalibrationSession:
    def __init__(self, driver, channel, linkage_free=False, seconds=0.25, sleep=time.sleep):
        if type(channel) is not int or channel not in ROBOT_CHANNELS:
            raise ValueError("Nieznany kanał")
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or not 0.1 <= seconds <= 0.4:
            raise ValueError("Czas testu musi wynosić 0,1–0,4 s")
        self.driver, self.channel = driver, channel
        self.linkage_free, self.seconds, self.sleep = linkage_free, seconds, sleep
        self.reference = None
        self.marks = {}
        self.initialized = False

    def prepare(self):
        self.driver.off()

    def pulse(self, angle):
        try:
            self.driver.position(self.channel, angle)
            self.sleep(self.seconds)
        except BaseException:
            self.reference = None
            raise
        finally:
            try:
                self.driver.disable(self.channel)
            except BaseException:
                self.reference = None
                raise
        self.reference = angle

    def center(self):
        if not self.linkage_free or self.initialized:
            raise ValueError("Pierwsze 90° wymaga odpiętego mechanizmu i flagi --linkage-free. Centrowanie jest jednorazowe.")
        self.driver.off()
        self.driver.frequency_50hz()
        self.pulse(90)
        self.initialized = True
        self.linkage_free = False

    def step(self, delta):
        if type(delta) is not int or delta not in (-1, 1):
            raise ValueError("Dozwolony jest wyłącznie krok -1 albo +1°")
        if self.reference is None:
            raise ValueError("Brak pozycji odniesienia; wymagane pierwsze centrowanie bez mechanizmu")
        target = self.reference + delta
        if not 45 <= target <= 135:
            raise ValueError("Osiągnięto początkowy limit 45–135°. To nie jest pomiar granic mechanizmu.")
        self.pulse(target)

    def mark(self, name):
        if name not in MARKS or self.reference is None:
            raise ValueError("Niepoprawna nazwa lub brak pozycji do zapisania")
        self.marks[name] = self.reference

    def save(self, path):
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"status": "draft", "channels": {}}
        data["channels"][str(self.channel)] = {
            "last_commanded_angle": self.reference, "operator_marks": self.marks.copy(),
            "calibrated": False, "note": "Pozycje zadane, bez sprzężenia zwrotnego; wymagają oceny operatora.",
        }
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--off", action="store_true", help="Wyłącz PWM wszystkich kanałów i zakończ")
    parser.add_argument("--channel", type=int, choices=ROBOT_CHANNELS)
    parser.add_argument("--linkage-free", action="store_true", help="Operator potwierdza odpięte cięgno/orczyk wybranego serwa")
    parser.add_argument("--seconds", type=float, default=0.25)
    parser.add_argument("--draft", default="calibration_draft.json")
    args = parser.parse_args()
    if not args.off and args.channel is None:
        parser.error("Podaj --off albo --channel")

    def interrupted(signum, frame):
        raise KeyboardInterrupt

    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), interrupted)
    try:
        with LU9685() as driver:
            driver.off()
            if args.off:
                print("Sterownik przyjął polecenia wyłączenia PWM. Prąd i moment serw nie są mierzone.")
                return
            session = CalibrationSession(driver, args.channel, args.linkage_free, args.seconds)
            print(f"CH {args.channel}. PWM wyłączone. Brak automatycznego ruchu.")
            print("Odpięty mechanizm: center ustawia pierwsze 90°. Po ocenie i ustawieniu mechanizmu: + / - (1°).")
            print("Zadany czas testu: 0,1–0,4 s, potem program wyłącza PWM. To nie jest sprzętowe zabezpieczenie.")
            print("Polecenia: center, +, -, off, mark min|max|neutral|open|closed, save, show, quit.")
            while True:
                try:
                    command = input("kalibracja> ").strip()
                except EOFError:
                    break
                try:
                    if command in ("quit", "q"):
                        break
                    if command == "center":
                        session.center()
                    elif command in ("+", "-"):
                        session.step(1 if command == "+" else -1)
                    elif command == "off":
                        driver.off()
                    elif command.startswith("mark "):
                        session.mark(command.split(maxsplit=1)[1])
                    elif command == "save":
                        session.save(args.draft)
                        print(f"Zapisano szkic: {args.draft}; konfiguracja aplikacji pozostaje bez zmian.")
                    elif command != "show":
                        raise ValueError("Nieznane polecenie")
                    print(f"CH {args.channel}; ostatnia pozycja zadana: {session.reference}; punkty: {session.marks}; PWM wyłączone")
                except ValueError as exc:
                    print(exc)
    except KeyboardInterrupt:
        print("Przerwano kalibrację. Jeśli serwo nadal napiera, odłącz jego zasilanie.")
    except OSError as exc:
        parser.exit(1, f"Błąd I²C/pliku: {exc}\nOdłącz zasilanie serw i sprawdź sterownik.\n")


if __name__ == "__main__":
    main()

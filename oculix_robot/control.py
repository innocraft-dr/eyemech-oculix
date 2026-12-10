"""Model sześciu serw. Nie otwiera GPIO/I²C i nie wysyła żadnych impulsów."""

import random
import copy
import threading
import time
from collections import deque

from .settings import number
from .tracking import FaceMotion


class EyeController:
    def __init__(self, config, clock=time.monotonic):
        self.clock = clock
        self.servos = config["servos"]["channels"]
        self.options = config["tracking"]
        self.lock = threading.RLock()
        self.mode = "preview"
        self.position = {name: servo["neutral"] for name, servo in self.servos.items()}
        self.target = self.position.copy()
        self.face = None
        self.face_time = 0.0
        self.error = (0.0, 0.0)
        self.last_tick = self.clock()
        self.blink_started = None
        self.blink_phase = None
        self.next_blink = self.last_tick + random.uniform(6, 12)
        self.motion = FaceMotion(self.options)
        self.thinking = None
        # There is no shaft feedback, so keep the final closing target long
        # enough for a slower loaded servo to reach it before reversing.
        self.blink_hold_seconds = self.options.get("blink_hold_seconds", 0.4)
        self.pose_history = deque(maxlen=150)
        self.reset_time = self.last_tick
        self.pose_history.append((self.last_tick, self.position['x'], self.position['y']))

    def apply_calibration(self, profile):
        """Apply saved channel mapping, motion limits and speed, without I/O."""
        with self.lock:
            servos = {}
            for role, channel in profile["mapping"].items():
                values = profile["channels"][str(channel)]
                servo = copy.deepcopy(self.servos[role])
                servo.update(channel=channel, min=values["min"], max=values["max"],
                             neutral=values["zero"] if role in ("x", "y") else values["open"],
                             inverted=values["inverted"], speed=values.get("speed", 30))
                if role not in ("x", "y"):
                    servo["closed"] = values["closed"]
                servos[role] = servo
            self.servos = servos
            self.mode = "preview"
            self.position = {role: servo["neutral"] for role, servo in servos.items()}
            self.target = self.position.copy()
            self.blink_started = None
            self.blink_phase = None
            self.thinking = None
            self.invalidate_face()

    def apply_speeds(self, profile):
        """Update rates without resetting positions, targets, or a blink in progress."""
        with self.lock:
            for role, channel in profile["mapping"].items():
                self.servos[role]["speed"] = profile["channels"][str(channel)]["speed"]

    def seed_positions(self, last_commanded):
        with self.lock:
            for role, servo in self.servos.items():
                previous = last_commanded.get(servo["channel"])
                if previous is not None and servo["min"] <= previous <= servo["max"]:
                    self.position[role] = previous
            self.target = self.position.copy()
            self.last_tick = self.clock()
            self.thinking = None
            self.invalidate_face()

    def start_thinking(self, variant=0, percent=65):
        """Temporarily animate a calibrated tracking gaze without changing its mode."""
        if type(variant) is not int or not 0 <= variant <= 3:
            raise ValueError('Nieznany wariant gestu myślenia')
        if type(percent) is not int or not 20 <= percent <= 80:
            raise ValueError('Zakres gestu myślenia: 20–80 procent kalibracji')
        with self.lock:
            if self.mode != 'tracking':
                return False
            origin = (self.position['x'], self.position['y'])
            effective_x = self.options['direction_x'] * (-1 if self.servos['x'].get('inverted', False) else 1)
            effective_y = self.options['direction_y'] * (-1 if self.servos['y'].get('inverted', False) else 1)
            right, up = effective_x, -effective_y
            x_servo, y_servo = self.servos['x'], self.servos['y']
            # Use the saved mechanical calibration instead of an absolute number of degrees.
            # Shift the horizontal window when the current gaze is close to an edge so every
            # gesture still spans the requested fraction without exceeding the limits.
            x_width = (x_servo['max'] - x_servo['min']) * percent / 100
            x_low, x_high = origin[0] - x_width / 2, origin[0] + x_width / 2
            if x_low < x_servo['min']:
                x_high += x_servo['min'] - x_low
                x_low = x_servo['min']
            if x_high > x_servo['max']:
                x_low -= x_high - x_servo['max']
                x_high = x_servo['max']
            x_center, x_half = (x_low + x_high) / 2, (x_high - x_low) / 2
            # The vertical window covers the same percentage but sits near the upper end.
            # 0 means the calibrated down limit, 1 the calibrated up limit.
            down_limit = y_servo['min'] if up > 0 else y_servo['max']
            up_limit = y_servo['max'] if up > 0 else y_servo['min']
            upper_fraction = 0.98
            lower_fraction = upper_fraction - percent / 100
            y_low = down_limit + (up_limit - down_limit) * lower_fraction
            y_high = down_limit + (up_limit - down_limit) * upper_fraction
            shapes = (
                ((0.1, 0.0, 0.55), (1.0, 1.0, 0.75), (-1.0, 0.75, 0.8), (0.3, 0.4, 0.65)),
                ((-1.0, 0.65, 0.7), (0.7, 1.0, 0.75), (1.0, 0.0, 0.65), (-0.3, 0.8, 0.7)),
                ((1.0, 0.0, 0.6), (-0.5, 1.0, 0.8), (-1.0, 0.35, 0.65), (0.45, 0.8, 0.7)),
                ((-0.25, 1.0, 0.7), (1.0, 0.6, 0.7), (0.0, 0.0, 0.55), (-1.0, 0.85, 0.75)),
            )
            points = []
            for horizontal, vertical, hold in shapes[variant]:
                x = x_center + right * x_half * horizontal
                y = y_low + (y_high - y_low) * vertical
                x = max(x_servo['min'], min(x_servo['max'], x))
                y = max(y_servo['min'], min(y_servo['max'], y))
                points.append((x, y, hold))
            now = self.clock()
            self.thinking = {'variant': variant, 'points': points, 'index': 0,
                             'percent': percent, 'next': now + points[0][2]}
            self.target.update(x=points[0][0], y=points[0][1])
            return True

    def stop_thinking(self):
        with self.lock:
            active = self.thinking is not None
            self.thinking = None
            if active and self.mode == 'tracking':
                # The next control tick resumes the latest face trajectory.
                self.target.update(x=self.position['x'], y=self.position['y'])
            return active

    def invalidate_face(self):
        """Camera failure, orientation/profile change or Stop discards prediction."""
        with self.lock:
            self.face, self.error = None, (0.0, 0.0)
            self.motion.clear()
            self.reset_time = self.clock()
            self.pose_history.clear()
            self.pose_history.append((self.reset_time, self.position['x'], self.position['y']))
            if self.mode == 'tracking':
                self.target.update(x=self.position['x'], y=self.position['y'])

    def _pose_at(self, timestamp):
        previous = self.pose_history[0]
        for current in self.pose_history:
            if current[0] >= timestamp:
                fraction = max(0, min(1, (timestamp - previous[0]) / max(1e-9, current[0] - previous[0])))
                return tuple(a + fraction * (b - a) for a, b in zip(previous[1:], current[1:]))
            previous = current
        return previous[1:]

    def set_face(self, box, width, height, timestamp):
        with self.lock:
            if timestamp < self.reset_time:
                return
            directions = tuple(self.options[f'direction_{axis}'] * (-1 if self.servos[axis].get('inverted', False) else 1)
                               for axis in ('x', 'y'))
            if not self.motion.observe(box, width, height, timestamp, self._pose_at(timestamp), directions):
                return
            self.face = tuple(int(v) for v in box) if box is not None and self.motion.visible else None
            if self.face is None:
                self.error = (0.0, 0.0)
                return
            x, y, w, h = box
            raw = ((x + w / 2 - width / 2) / (width / 2),
                   (y + h / 2 - height / 2) / (height / 2))
            self.error = raw
            self.face_time = timestamp

    def command(self, action, data):
        with self.lock:
            if action == "mode":
                mode = data.get("mode")
                if mode not in ("preview", "tracking", "manual"):
                    raise ValueError("Nieznany tryb")
                if mode != self.mode or mode == 'preview':
                    self.invalidate_face()
                self.mode = mode
                self.thinking = None
                # A stop freezes the current positions, including pending motion.
                self.target = self.position.copy()
                if mode == "preview":
                    self.blink_started = self.blink_phase = None
            elif action == "gaze":
                x = number(data.get("x"), self.servos["x"]["min"], self.servos["x"]["max"], "x")
                y = number(data.get("y"), self.servos["y"]["min"], self.servos["y"]["max"], "y")
                self.mode = "manual"
                self.thinking = None
                self.invalidate_face()
                self.target.update(x=x, y=y)
            elif action == "center":
                self.mode = "manual"
                self.thinking = None
                self.invalidate_face()
                self.target.update(x=self.servos["x"]["neutral"], y=self.servos["y"]["neutral"])
            elif action == "blink":
                self.blink_started = self.clock()
                self.blink_phase = "closing"
            else:
                raise ValueError("Nieznane polecenie")

    def tick(self):
        with self.lock:
            now = self.clock()
            dt = max(0, min(0.1, now - self.last_tick))
            self.last_tick = now
            if self.mode == 'tracking' and self.thinking is not None:
                points = self.thinking['points']
                while now >= self.thinking['next']:
                    self.thinking['index'] = (self.thinking['index'] + 1) % len(points)
                    point = points[self.thinking['index']]
                    self.thinking['next'] += point[2]
                    self.target.update(x=point[0], y=point[1])
            elif self.mode == "tracking":
                pose = (self.position['x'], self.position['y'])
                speeds = self.motion.speeds(now, pose)
                last_face = self.motion.confirmed_time if self.motion.confirmed_time is not None else self.reset_time
                should_center = (self.motion.state in ('waiting', 'acquiring')
                                 and now - last_face >= self.motion.options['return_seconds'])
                if should_center:
                    self.motion.state = 'centering'
                    self.target.update(x=self.servos['x']['neutral'], y=self.servos['y']['neutral'])
                else:
                    for index, (axis, speed) in enumerate(zip(('x', 'y'), speeds)):
                        servo = self.servos[axis]
                        target = self.position[axis] + speed * dt
                        if self.motion.state == 'coasting':
                            origin, budget = self.motion.loss_origin[index], self.motion.options['prediction_degrees']
                            target = max(origin - budget, min(origin + budget, target))
                        self.target[axis] = min(servo['max'], max(servo['min'], target))

            for axis in ("x", "y"):
                delta = self.target[axis] - self.position[axis]
                rate = self.servos[axis].get("speed", self.options["max_speed"])
                if self.mode == 'tracking' and self.motion.state == 'centering':
                    rate = min(rate, self.motion.options['return_speed'])
                step = rate * dt
                self.position[axis] += max(-step, min(step, delta))
            self.pose_history.append((now, self.position['x'], self.position['y']))

            if self.options["auto_blink"] and self.mode == "tracking" and self.blink_phase is None and now >= self.next_blink:
                self.blink_started = now
                self.blink_phase = "closing"
                self.next_blink = now + random.uniform(6, 12)
            if self.blink_phase == "hold" and now - self.blink_started >= self.blink_hold_seconds:
                self.blink_phase = "opening"
            reached = True
            for name, servo in self.servos.items():
                if name not in ("x", "y"):
                    if self.mode == "preview" and self.blink_phase is None:
                        continue
                    target = servo["closed"] if self.blink_phase in ("closing", "hold") else servo["neutral"]
                    step = servo.get("speed", self.options["max_speed"]) * dt
                    self.position[name] += max(-step, min(step, target - self.position[name]))
                    reached = reached and abs(self.position[name] - target) < 1e-6
            if reached and self.blink_phase == "closing":
                self.blink_phase, self.blink_started = "hold", now
            elif reached and self.blink_phase == "opening":
                self.blink_phase = self.blink_started = None
                self.next_blink = now + random.uniform(6, 12)
            return self.position.copy()

    def status(self):
        with self.lock:
            face_fresh = self.face is not None and self.clock() - self.face_time < self.options["face_timeout"]
            return {
                "mode": self.mode,
                "backend": "simulation",
                "hardware_active": False,
                "face_detected": face_fresh,
                "tracking_state": ('thinking' if self.thinking is not None else self.motion.state)
                                  if self.mode == 'tracking' else 'inactive',
                "thinking_gesture": self.thinking['variant'] if self.thinking is not None else None,
                "thinking_gesture_percent": self.thinking['percent'] if self.thinking is not None else None,
                "tracking_velocity": [round(value, 1) for value in self.motion.velocity],
                "face": self.face if face_fresh else None,
                "error": [round(value, 3) for value in self.error] if face_fresh else [0, 0],
                "blinking": self.blink_started is not None,
                "servos": {name: {**servo, "angle": round(self.position[name], 1)}
                           for name, servo in self.servos.items()},
            }

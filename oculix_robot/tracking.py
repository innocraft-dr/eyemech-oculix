"""Estimate a face's bearing in servo coordinates, accounting for camera motion.

Servo positions are commanded estimates, not encoder readings. FOV is an
adjustable approximation; prediction is always bounded in time and distance.
"""
import math
from collections import deque


DEFAULTS = {"prediction_seconds": 0.9, "prediction_degrees": 20,
            "lookahead": 0.12, "horizontal_fov": 60, "vertical_fov": 45,
            "acquire_frames": 3, "velocity_window": 0.3,
            "return_seconds": 2.0, "return_speed": 35,
            "blink_hold_seconds": 0.4}


class FaceMotion:
    def __init__(self, options):
        self.options = {**DEFAULTS, **options}
        self.clear()

    def clear(self):
        self.frame_time = self.seen_time = None
        self.visible = False
        self.candidate_visible = False
        self.confirmed = False
        self.acquire_samples = 0
        self.confirmed_time = None
        self.bearing = self.previous = None
        self.velocity = (0.0, 0.0)
        self.samples = 0
        self.observations = deque(maxlen=12)
        self.loss_origin = None
        self.state = "waiting"

    def _start_acquisition(self, measured, timestamp):
        self.confirmed = self.visible = False
        self.candidate_visible = True
        self.acquire_samples = 1
        self.bearing = self.previous = measured
        self.seen_time = timestamp
        self.velocity = (0.0, 0.0)
        self.samples = 0
        self.observations.clear()
        self.observations.append((timestamp, measured))
        self.loss_origin = None
        self.state = 'acquiring'

    def _estimated_velocity(self, timestamp):
        cutoff = timestamp - self.options['velocity_window']
        while len(self.observations) > 2 and self.observations[0][0] < cutoff:
            self.observations.popleft()
        if len(self.observations) < 3:
            return (0.0, 0.0)
        times = [item[0] for item in self.observations]
        mean_time = sum(times) / len(times)
        denominator = sum((value - mean_time) ** 2 for value in times)
        if denominator <= 1e-9:
            return (0.0, 0.0)
        result = []
        for axis, fov in enumerate(self.fovs):
            values = [item[1][axis] for item in self.observations]
            # Peak-to-peak detector jitter inside the position dead zone is not motion.
            noise_span = 2 * self.options['deadzone'] * fov / 2
            if max(values) - min(values) <= noise_span:
                result.append(0.0)
                continue
            mean_value = sum(values) / len(values)
            slope = sum((time - mean_time) * (value - mean_value)
                        for time, value in zip(times, values)) / denominator
            cap = self.options['max_speed']
            result.append(max(-cap, min(cap, slope)))
        return tuple(result)

    def observe(self, box, width, height, timestamp, pose, directions):
        if self.frame_time is not None and timestamp <= self.frame_time:
            return False
        self.frame_time = timestamp
        if box is None:
            self.visible = self.candidate_visible = False
            if not self.confirmed:
                self.acquire_samples = 0
                self.observations.clear()
            return True
        x, y, w, h = box
        error = ((x + w / 2 - width / 2) / (width / 2),
                 (y + h / 2 - height / 2) / (height / 2))
        offsets = [math.degrees(math.atan(value * math.tan(math.radians(fov / 2))))
                   for value, fov in zip(error, self.fovs)]
        measured = tuple(angle + direction * offset for angle, direction, offset in zip(pose, directions, offsets))
        elapsed = timestamp - self.seen_time if self.seen_time is not None else None
        continuous = (elapsed is not None and 0 < elapsed <= self.options['face_timeout']
                      and all(abs(new - old) < fov * (0.55 if self.confirmed else 0.2)
                              for new, old, fov in zip(measured, self.previous, self.fovs)))
        if not self.confirmed:
            if not continuous or not self.acquire_samples:
                self._start_acquisition(measured, timestamp)
                return True
            self.acquire_samples += 1
            self.observations.append((timestamp, measured))
            self.bearing = measured
            self.previous = measured
            self.seen_time = timestamp
            if self.acquire_samples < self.options['acquire_frames']:
                self.candidate_visible = True
                self.state = 'acquiring'
                return True
            self.confirmed = self.visible = True
            self.candidate_visible = False
            self.confirmed_time = timestamp
            self.samples = self.acquire_samples
            self.state = 'following'
            return True
        if not continuous:
            # A long gap or a large jump must be confirmed as a new face before it can move the eyes.
            self._start_acquisition(measured, timestamp)
            return True
        self.visible, self.candidate_visible = True, False
        self.observations.append((timestamp, measured))
        measured_velocity = self._estimated_velocity(timestamp)
        weight = 1 - math.exp(-elapsed / 0.16)
        self.velocity = tuple(old + weight * (new - old)
                              for old, new in zip(self.velocity, measured_velocity))
        # Smooth the target bearing while keeping enough bandwidth for normal head motion.
        alpha = 1 - math.exp(-elapsed / 0.08)
        self.bearing = tuple(old + alpha * (new - old) for old, new in zip(self.bearing, measured))
        self.samples += 1
        self.previous = measured
        self.seen_time = timestamp
        self.confirmed_time = timestamp
        self.loss_origin = None
        return True

    @property
    def fovs(self):
        return self.options['horizontal_fov'], self.options['vertical_fov']

    def speeds(self, now, pose):
        if (self.seen_time is None or self.frame_time is None
                or now - self.frame_time >= self.options['face_timeout']):
            self.state = 'waiting'
            return (0.0, 0.0)
        if not self.confirmed:
            self.state = 'acquiring' if self.candidate_visible else 'waiting'
            return (0.0, 0.0)
        age = max(0, now - self.seen_time)
        lost = not self.visible
        duration = self.options['prediction_seconds']
        if lost and (self.samples < 2 or duration <= 0 or age >= duration):
            self.state = 'waiting'
            return (0.0, 0.0)
        self.state = 'coasting' if lost else 'following'
        if lost and self.loss_origin is None:
            self.loss_origin = pose
        fade = max(0, 1 - age / duration) if lost else 1
        result = []
        for index, (angle, bearing, velocity, fov) in enumerate(zip(pose, self.bearing, self.velocity, self.fovs)):
            velocity = velocity if abs(velocity) >= 1.5 else 0.0
            predicted = bearing + velocity * (age + (0 if lost else self.options['lookahead']))
            if lost:
                budget = self.options['prediction_degrees']
                origin = self.loss_origin[index]
                predicted = max(origin - budget, min(origin + budget, predicted))
            error = predicted - angle
            if abs(error) <= self.options['deadzone'] * fov / 2:
                error = 0.0
            speed = self.options['gain'] / (fov / 2) * error + 0.5 * velocity * fade
            cap = self.options['max_speed'] * (fade if lost else 1)
            speed = max(-cap, min(cap, speed))
            if lost:
                # An overshoot must not send the search opposite to the last motion.
                if speed * velocity < 0:
                    speed = 0
                # Feed-forward must not cross the travel budget either.
                if angle >= self.loss_origin[index] + budget and speed > 0:
                    speed = 0
                if angle <= self.loss_origin[index] - budget and speed < 0:
                    speed = 0
            result.append(speed)
        return tuple(result)

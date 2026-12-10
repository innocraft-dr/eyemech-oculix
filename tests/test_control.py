import copy
import json
import math
from pathlib import Path
import unittest

from oculix_robot.control import EyeController
from oculix_robot.settings import validate


def configuration():
    return json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))


class Clock:
    value = 100.0

    def __call__(self):
        return self.value

    def advance(self, seconds=0.02):
        self.value += seconds


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.config = configuration()
        self.clock = Clock()
        self.control = EyeController(self.config, self.clock)

    def run_tick(self, face=None, dt=0.02):
        self.clock.advance(dt)
        if face is not None:
            self.control.set_face(face, 320, 240, self.clock())
        self.control.tick()

    def test_camera_on_eye_holds_reached_angle_when_face_is_centered(self):
        self.control.command("mode", {"mode": "tracking"})
        # A stationary world target moves across pixels as the camera turns.
        # Repeating a centered box while the eye moves represents a moving face.
        def stationary_face():
            offset = (75 - self.control.position['x']) / self.config['tracking']['direction_x']
            error = math.tan(math.radians(offset)) / math.tan(math.radians(30))
            return (140 + 160 * error, 100, 40, 40)
        for _ in range(200):
            self.run_tick(stationary_face())
        reached = self.control.position["x"]
        self.assertAlmostEqual(reached, 75, delta=2)
        for _ in range(50):
            self.run_tick(stationary_face())
        self.assertAlmostEqual(self.control.position["x"], reached)
        self.assertNotAlmostEqual(reached, 90)

    def test_integrator_cannot_wind_up_past_mechanical_limits(self):
        self.control.command("mode", {"mode": "tracking"})
        for _ in range(400):
            self.run_tick((280, 100, 40, 40), dt=0.1)
        self.assertEqual(self.control.position["x"], 30)
        self.assertEqual(self.control.target["x"], 30)
        for _ in range(10):
            self.run_tick((0, 100, 40, 40), dt=0.1)
        self.assertGreater(self.control.position["x"], 30)

    def test_stale_or_missing_face_stops_gaze_motion(self):
        self.control.command("mode", {"mode": "tracking"})
        self.run_tick((220, 100, 40, 40))
        before = self.control.position.copy()
        self.clock.advance(2)
        self.control.tick()
        self.assertEqual(before["x"], self.control.position["x"])
        self.assertFalse(self.control.status()["face_detected"])
        self.control.set_face(None, 320, 240, self.clock())
        self.run_tick()
        self.assertEqual(before["x"], self.control.position["x"])

    def test_thinking_gesture_varies_inside_limits_and_resumes_tracking(self):
        self.control.command('mode', {'mode': 'tracking'})
        self.assertTrue(self.control.start_thinking(0, 65))
        self.assertEqual(self.control.status()['tracking_state'], 'thinking')
        targets = []
        for _ in range(120):
            self.run_tick(dt=0.02)
            targets.append((round(self.control.target['x'], 2), round(self.control.target['y'], 2)))
        self.assertGreaterEqual(len(set(targets)), 3)
        for axis in ('x', 'y'):
            self.assertGreaterEqual(self.control.position[axis], self.control.servos[axis]['min'])
            self.assertLessEqual(self.control.position[axis], self.control.servos[axis]['max'])
        self.assertTrue(self.control.stop_thinking())
        self.run_tick((140, 100, 40, 40))
        self.assertNotEqual(self.control.status()['tracking_state'], 'thinking')

    def test_thinking_variants_are_wider_and_keep_the_whole_gesture_high(self):
        self.control.command('mode', {'mode': 'tracking'})
        origin = self.control.position.copy()
        for variant in range(4):
            self.assertTrue(self.control.start_thinking(variant, 65))
            points = self.control.thinking['points']
            xs, ys = [point[0] for point in points], [point[1] for point in points]
            self.assertAlmostEqual(max(xs) - min(xs),
                                   0.65 * (self.control.servos['x']['max'] - self.control.servos['x']['min']))
            self.assertAlmostEqual(max(ys) - min(ys),
                                   0.65 * (self.control.servos['y']['max'] - self.control.servos['y']['min']))
            # In the example profile direction_y=-1 means larger servo angles look up.
            self.assertGreater(sum(ys) / len(ys), origin['y'] + 14)
            self.control.stop_thinking()

    def test_thinking_gesture_requires_tracking_and_valid_parameters(self):
        self.assertFalse(self.control.start_thinking(0, 65))
        self.control.command('mode', {'mode': 'tracking'})
        for variant, percent in ((-1, 65), (4, 65), (True, 65), (0, 19), (0, 81), (0, 65.5)):
            with self.assertRaises(ValueError):
                self.control.start_thinking(variant, percent)
        self.assertTrue(self.control.start_thinking(2, 65))
        self.control.command('mode', {'mode': 'preview'})
        self.assertIsNone(self.control.status()['thinking_gesture'])

    def test_speed_is_limited_even_after_a_long_pause(self):
        self.control.command("gaze", {"x": 150, "y": 130})
        self.run_tick(dt=60)
        self.assertLessEqual(self.control.position["x"] - 90, 6.00001)
        self.control.command("mode", {"mode": "preview"})
        stopped = self.control.position.copy()
        self.run_tick(dt=0.1)
        self.assertEqual(stopped, self.control.position)

    def test_bad_manual_input_does_not_change_any_state(self):
        before = copy.deepcopy(self.control.status())
        for value in (float("nan"), float("inf"), -1, 181, "90", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.control.command("gaze", {"x": 120, "y": value})
            self.assertEqual(before, self.control.status())

    def test_blink_closes_all_lids_and_returns_to_open(self):
        self.control.command("blink", {})
        for _ in range(7):
            self.run_tick(dt=0.1)
        for name, servo in self.config["servos"]["channels"].items():
            if name not in ("x", "y"):
                self.assertEqual(self.control.position[name], servo["closed"])
        for _ in range(12):
            self.run_tick(dt=0.1)
        for name, servo in self.config["servos"]["channels"].items():
            self.assertEqual(self.control.position[name], servo["neutral"])

    def test_blink_keeps_final_closed_target_for_slow_physical_servo(self):
        self.control.command("blink", {})
        while self.control.blink_phase != "hold":
            self.run_tick(dt=0.02)
        closed = self.control.position.copy()
        for _ in range(19):
            self.run_tick(dt=0.02)
            self.assertEqual(self.control.blink_phase, "hold")
            self.assertEqual(self.control.position, closed)
        self.run_tick(dt=0.02)
        self.run_tick(dt=0.02)
        self.assertEqual(self.control.blink_phase, "opening")

    def test_blink_hold_configuration_is_validated(self):
        for value in (0.09, 1.51, True, "0.4"):
            config = configuration()
            config["tracking"]["blink_hold_seconds"] = value
            with self.assertRaises(ValueError):
                validate(config)

    def test_unverified_hardware_cannot_be_enabled_by_configuration(self):
        self.config["servos"]["backend"] = "lu9685"
        with self.assertRaisesRegex(ValueError, "simulation"):
            validate(self.config)

    def test_duplicate_channel_rejected(self):
        self.config["servos"]["channels"]["x"]["channel"] = 12
        with self.assertRaises(ValueError):
            validate(self.config)


if __name__ == "__main__":
    unittest.main()

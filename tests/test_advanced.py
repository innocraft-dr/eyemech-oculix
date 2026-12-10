import copy
import json
from pathlib import Path
import tempfile
import unittest

from oculix_robot.advanced import AdvancedControl
from oculix_robot.control import EyeController


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


class Timer:
    def __init__(self, seconds, callback):
        self.seconds, self.callback = seconds, callback
        self.cancelled = False

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    def fire(self):
        self.callback()


class Driver:
    def __init__(self):
        self.calls = []
        self.fail_disable = False
        self.fail_off = False

    def __enter__(self):
        self.calls.append(("open",))
        return self

    def __exit__(self, *args):
        try:
            self.off()
        finally:
            self.calls.append(("close",))

    def off(self):
        self.calls.append(("off",))
        if self.fail_off:
            raise OSError("off failed")

    def frequency_50hz(self):
        self.calls.append(("frequency", 50))

    def position(self, channel, angle):
        self.calls.append(("position", channel, angle))

    def disable(self, channel):
        self.calls.append(("disable", channel))
        if self.fail_disable:
            raise OSError("disable failed")


class AdvancedTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "profile.json"
        self.config = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        self.driver = Driver()
        self.clock = Clock()
        self.manager = AdvancedControl(self.config, self.path, lambda: self.driver, self.clock, Timer)
        self.addCleanup(self.manager.close)

    def initialize(self, channel=0):
        token = self.manager.arm(channel, True)
        self.manager.move(token, initialize=True, linkage_free=True)
        self.manager.timer.fire()
        return token

    def test_read_startup_save_and_arm_do_not_send_positions(self):
        self.manager.state()
        self.manager.save(self.manager.profile)
        self.assertEqual(self.driver.calls, [])
        with self.assertRaises(ValueError):
            self.manager.arm(0, False)
        self.manager.arm(0, True)
        self.assertEqual(self.driver.calls, [("open",), ("off",), ("frequency", 50)])

    def test_requires_owner_and_mechanically_free_first_position(self):
        token = self.manager.arm(3, True)
        with self.assertRaises(PermissionError):
            self.manager.move("another browser", initialize=True, linkage_free=True)
        with self.assertRaises(ValueError):
            self.manager.move(token, initialize=True, linkage_free=False)
        with self.assertRaises(ValueError):
            self.manager.move(token, angle=90)
        self.assertFalse(any(call[0] == "position" for call in self.driver.calls))

    def test_pulse_turns_off_and_busy_commands_are_rejected(self):
        token = self.manager.arm(3, True)
        self.manager.move(token, initialize=True, linkage_free=True)
        self.assertEqual(self.driver.calls[-1], ("position", 3, 90))
        self.assertEqual(self.manager.timer.seconds, 0.25)
        with self.assertRaises(ValueError):
            self.manager.move(token, delta=1)
        self.manager.timer.fire()
        self.assertEqual(self.driver.calls[-1], ("disable", 3))
        self.assertEqual(self.manager.state(token)["output"], "off")

    def test_unverified_range_and_invalid_numbers_cannot_bypass_guards(self):
        token = self.initialize()
        for angle in (100, -1, 181, True, float("nan"), "91"):
            with self.assertRaises(ValueError):
                self.manager.move(token, angle=angle)
        self.manager.move(token, delta=1)
        self.manager.timer.fire()
        self.assertEqual(self.manager.reference, 91)

    def test_watchdog_stop_and_stale_timer_cannot_touch_new_session(self):
        token = self.manager.arm(0, True)
        self.manager.move(token, initialize=True, linkage_free=True)
        old_timer = self.manager.timer
        self.clock.now += 21
        self.manager.tick()
        self.assertFalse(self.manager.state()["armed"])
        with self.assertRaises(PermissionError):
            self.manager.move(token, delta=1)
        new_token = self.manager.arm(6, True)
        self.manager.move(new_token, initialize=True, linkage_free=True)
        before = self.driver.calls.copy()
        old_timer.fire()
        self.assertEqual(before, self.driver.calls)
        self.manager.timer.fire()
        self.assertEqual(self.driver.calls[-1], ("disable", 6))

    def test_error_cannot_report_output_off_when_disable_is_unconfirmed(self):
        token = self.manager.arm(0, True)
        self.manager.move(token, initialize=True, linkage_free=True)
        self.driver.fail_disable = self.driver.fail_off = True
        self.manager.timer.fire()
        state = self.manager.state()
        self.assertEqual(state["output"], "unknown")
        self.assertFalse(state["armed"])
        self.assertIsNone(state["last_commanded"][0])

    def test_profile_is_atomic_persistent_and_duplicate_mapping_is_rejected(self):
        profile = copy.deepcopy(self.manager.profile)
        profile["mapping"]["x"], profile["mapping"]["top_left"] = 0, 15
        profile["channels"]["0"].update(zero=95, min=70, max=110, open=95, closed=75, inverted=True, verified=True)
        saved = self.manager.save(profile)
        self.assertEqual(saved["revision"], 1)
        restarted = AdvancedControl(self.config, self.path, lambda: self.driver, self.clock, Timer)
        self.assertEqual(restarted.profile, saved)
        self.assertFalse(restarted.state()["armed"])
        previous = self.path.read_bytes()
        invalid = copy.deepcopy(saved)
        invalid["mapping"]["y"] = invalid["mapping"]["x"]
        with self.assertRaises(ValueError):
            self.manager.save(invalid)
        with self.assertRaises(ValueError):
            self.manager.save(profile)
        self.assertEqual(self.path.read_bytes(), previous)
        controller = EyeController(self.config)
        controller.apply_calibration(saved)
        self.assertEqual(controller.status()["servos"]["x"]["channel"], 0)
        self.assertEqual(controller.status()["servos"]["x"]["angle"], 95)

    def test_other_browser_cannot_save_over_active_operator(self):
        token = self.manager.arm(0, True)
        with self.assertRaises(PermissionError):
            self.manager.save(self.manager.profile, "other")
        self.assertTrue(self.manager.state(token)["owned"])
        self.manager.save(self.manager.profile, token)
        self.assertFalse(self.manager.state()["armed"])

    def test_verified_limits_and_inverted_logical_steps(self):
        profile = copy.deepcopy(self.manager.profile)
        profile["channels"]["0"].update(min=60, max=120, inverted=True, verified=True)
        self.manager.save(profile)
        token = self.initialize()
        self.manager.move(token, delta=1)
        self.manager.timer.fire()
        self.assertEqual(self.manager.reference, 89)
        self.manager.move(token, angle=110)
        self.manager.timer.fire()
        with self.assertRaises(ValueError):
            self.manager.move(token, angle=121)

    def test_resume_requires_explicit_confirmation_and_only_previous_channel_value(self):
        self.initialize(0)
        self.manager.stop()
        token = self.manager.arm(3, True)
        with self.assertRaises(ValueError):
            self.manager.resume(token, True)
        self.manager.stop()
        token = self.manager.arm(0, True)
        with self.assertRaises(ValueError):
            self.manager.resume(token, False)
        before = self.driver.calls.copy()
        self.manager.resume(token, True)
        self.assertEqual(self.manager.reference, 90)
        self.assertEqual(before, self.driver.calls)


if __name__ == "__main__":
    unittest.main()

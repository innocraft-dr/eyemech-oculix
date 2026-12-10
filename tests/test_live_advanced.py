import copy
import json
from pathlib import Path
import tempfile
import unittest

from oculix_robot.advanced import AdvancedControl, validate_profile
from test_advanced import Clock, Driver, Timer


class LiveControlTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "profile.json"
        self.config = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        self.driver, self.clock = Driver(), Clock()
        self.manager = AdvancedControl(self.config, self.path, lambda: self.driver, self.clock, Timer)
        self.addCleanup(self.manager.close)
        self.token = self.manager.arm(0, True, live=True)

    def advance(self, seconds, heartbeat=True):
        for _ in range(round(seconds / 0.05)):
            self.clock.now += 0.05
            if heartbeat and self.manager.owner:
                self.manager.heartbeat(self.token)
            self.manager.tick()

    def positions(self):
        return [call[2] for call in self.driver.calls if call[0] == "position"]

    def test_new_slider_range_takes_effect_without_save_or_verified_flag(self):
        self.assertFalse(self.manager.profile["channels"]["0"]["verified"])
        self.manager.live_move(self.token, 20, 10, 160)
        self.assertEqual(self.positions(), [20])
        self.manager.live_move(self.token, 145, 10, 160)
        self.advance(5)
        self.assertEqual(self.manager.reference, 145)
        self.assertFalse(self.path.exists())
        self.assertTrue(all(10 <= value <= 160 for value in self.positions()))

    def test_latest_target_is_reached_gradually_not_as_a_large_jump(self):
        self.manager.live_move(self.token, 90, 0, 180)
        self.manager.live_move(self.token, 160, 0, 180)
        self.advance(0.2)
        self.assertEqual(self.manager.reference, 96)
        self.manager.live_move(self.token, 70, 0, 180)
        self.advance(2)
        self.assertEqual(self.manager.reference, 70)
        self.assertLessEqual(max(self.positions()), 96)
        self.assertTrue(all(abs(b - a) <= 2 for a, b in zip(self.positions(), self.positions()[1:])))

    def test_manual_target_releases_pwm_and_next_gesture_moves_again(self):
        self.manager.live_move(self.token, 90, 60, 120)
        self.advance(1.3)
        self.assertEqual(self.manager.output, "off")
        self.assertIsNone(self.manager.target)
        self.manager.live_move(self.token, 110, 60, 120)
        self.advance(0.8)
        self.assertEqual(self.manager.reference, 110)
        self.assertEqual(self.manager.output, "on")

    def test_sweep_repeats_both_bounds_and_manual_move_cancels_it(self):
        self.manager.live_sweep(self.token, 90, 80, 100)
        self.advance(5)
        self.assertGreaterEqual(self.positions().count(80), 2)
        self.assertGreaterEqual(self.positions().count(100), 2)
        self.assertTrue(all(80 <= value <= 100 for value in self.positions()))
        self.assertTrue(self.manager.sweeping)
        self.manager.live_move(self.token, 92, 80, 100)
        self.advance(2)
        self.assertFalse(self.manager.sweeping)
        self.assertEqual(self.manager.reference, 92)
        self.assertEqual(self.manager.output, "off")

    def test_stop_invalidates_old_commands_and_watchdog_callbacks(self):
        self.manager.live_sweep(self.token, 90, 80, 100)
        old_timer = self.manager.timer
        self.manager.stop()
        with self.assertRaises(PermissionError):
            self.manager.live_move(self.token, 95, 80, 100)
        new_token = self.manager.arm(3, True, live=True)
        self.manager.live_move(new_token, 88, 80, 100)
        before = self.driver.calls.copy()
        old_timer.fire()
        self.manager.release(self.token)
        self.assertEqual(self.driver.calls, before)
        self.assertTrue(self.manager.owned(new_token))

    def test_lost_connection_stops_sweep_within_lease(self):
        self.manager.live_sweep(self.token, 90, 80, 100)
        self.advance(3.1, heartbeat=False)
        self.assertIsNone(self.manager.owner)
        self.assertEqual(self.manager.output, "off")
        self.assertFalse(self.manager.sweeping)

    def test_independent_watchdog_stops_stalled_motion_loop(self):
        self.manager.live_sweep(self.token, 90, 80, 100)
        watchdog = self.manager.timer
        self.clock.now += 0.8
        self.manager.heartbeat(self.token)
        watchdog.fire()
        self.assertIsNone(self.manager.owner)
        self.assertEqual(self.manager.output, "off")

    def test_invalid_limits_or_foreign_session_cannot_move(self):
        for angle, minimum, maximum in ((90, 100, 100), (90, -1, 180), (90, 0, 181),
                                        (90, 0, True), (20, 30, 100), (float("nan"), 0, 180)):
            with self.assertRaises(ValueError):
                self.manager.live_move(self.token, angle, minimum, maximum)
        with self.assertRaises(PermissionError):
            self.manager.live_sweep("wrong", 90, 80, 100)
        self.assertEqual(self.positions(), [])

    def test_range_change_never_emits_commands_outside_new_bounds(self):
        self.manager.live_sweep(self.token, 90, 80, 100)
        self.advance(0.3)
        self.driver.calls.clear()
        self.manager.live_move(self.token, 35, 20, 40)
        self.advance(1)
        self.assertEqual(self.positions(), [35])
        self.assertFalse(self.manager.sweeping)

    def test_save_stops_sweep_and_restores_ranges_after_restart(self):
        self.manager.live_sweep(self.token, 90, 80, 100)
        profile = copy.deepcopy(self.manager.profile)
        profile["channels"]["0"].update(min=20, max=150, zero=85)
        saved = self.manager.save(profile, self.token)
        self.assertEqual(self.manager.output, "off")
        self.assertFalse(self.manager.sweeping)
        restored = AdvancedControl(self.config, self.path, lambda: self.driver, self.clock, Timer)
        self.assertEqual(restored.profile, saved)
        self.assertFalse(restored.state()["armed"])

    def test_pwm_failure_during_sweep_does_not_leave_armed_session(self):
        self.manager.live_sweep(self.token, 90, 80, 100)
        self.driver.position = lambda *args: (_ for _ in ()).throw(OSError("write failed"))
        self.advance(0.1)
        self.assertIsNone(self.manager.owner)
        self.assertFalse(self.manager.sweeping)
        self.assertIsNone(self.manager.last_commanded[0])
        self.assertIn("write failed", self.manager.error)

    def test_poweroff_cancels_live_sweep_before_scheduling(self):
        self.manager.live_sweep(self.token, 90, 80, 100)
        called = []
        self.manager.shutdown(lambda: called.append((self.manager.output, self.manager.sweeping)))
        self.assertEqual(called, [("off", False)])
        with self.assertRaises(ValueError):
            self.manager.arm(0, True, live=True)

    def test_selected_speed_controls_rate_and_can_change_without_changing_target(self):
        self.manager.live_move(self.token, 90, 0, 180, speed=120)
        self.manager.live_move(self.token, 160, 0, 180, speed=120)
        self.advance(0.2)
        self.assertEqual(self.manager.reference, 114)
        before = self.driver.calls.copy()
        self.manager.live_speed(self.token, 60)
        self.assertEqual(self.driver.calls, before)
        self.assertEqual(self.manager.target, 160)
        self.advance(0.2)
        self.assertEqual(self.manager.reference, 126)

    def test_speed_changes_during_sweep_without_restarting_it(self):
        self.manager.live_sweep(self.token, 90, 60, 120, speed=30)
        self.advance(0.2)
        self.assertEqual(self.manager.reference, 96)
        self.manager.live_speed(self.token, 120)
        self.advance(0.1)
        self.assertTrue(self.manager.sweeping)
        self.assertEqual(self.manager.reference, 108)
        self.assertEqual(self.manager.target, 120)

    def test_each_channel_restores_its_saved_speed(self):
        profile = copy.deepcopy(self.manager.profile)
        profile["channels"]["0"]["speed"] = 150
        profile["channels"]["3"]["speed"] = 60
        self.manager.save(profile, self.token)
        restored = AdvancedControl(self.config, self.path, lambda: self.driver, self.clock, Timer)
        self.addCleanup(restored.close)
        owner = restored.arm(3, True, live=True)
        self.assertEqual(restored.state()["speed"], 60)
        restored.live_move(owner, 90, 60, 120)
        restored.live_move(owner, 110, 60, 120)
        self.clock.now += 0.1
        restored.tick()
        self.assertEqual(restored.reference, 96)
        self.assertEqual(restored.profile["channels"]["0"]["speed"], 150)

    def test_invalid_speeds_cannot_mutate_motion_or_saved_profile(self):
        for value in (0, 4, 361, True, float("nan"), "120"):
            with self.assertRaises(ValueError):
                self.manager.live_move(self.token, 90, 0, 180, speed=value)
            with self.assertRaises(ValueError):
                self.manager.live_speed(self.token, value)
            profile = copy.deepcopy(self.manager.profile)
            profile["channels"]["0"]["speed"] = value
            with self.assertRaises(ValueError):
                validate_profile(profile)
        with self.assertRaises(PermissionError):
            self.manager.live_speed("foreign session", 120)
        self.assertEqual(self.positions(), [])
        self.assertEqual(self.manager.speed, 30)

    def test_old_profile_migration_preserves_limits_mapping_and_original_file(self):
        old = copy.deepcopy(self.manager.profile)
        for settings in old["channels"].values():
            settings.pop("speed")
        old["channels"]["0"].update(min=0, max=145, zero=1, open=1, closed=1)
        old["mapping"]["top_right"], old["mapping"]["top_left"] = 0, 9
        self.path.write_text(json.dumps(old), encoding="utf-8")
        original = self.path.read_bytes()
        loaded = AdvancedControl(self.config, self.path, lambda: self.driver, self.clock, Timer)
        self.assertEqual(loaded.profile["mapping"], old["mapping"])
        for channel, settings in old["channels"].items():
            self.assertEqual(loaded.profile["channels"][channel], {**settings, "speed": 30})
        self.assertEqual(self.path.read_bytes(), original)
        saved = loaded.save(loaded.profile)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), saved)


if __name__ == "__main__":
    unittest.main()

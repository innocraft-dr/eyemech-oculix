import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from oculix_robot.advanced import AdvancedControl
from oculix_robot.control import EyeController
from oculix_robot.robot import RobotControl
from test_advanced import Clock, Driver, Timer


class RobotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.config = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        self.config["tracking"]["auto_blink"] = False
        self.driver, self.clock = Driver(), Clock()
        self.advanced = AdvancedControl(self.config, Path(temporary.name) / "profile.json", lambda: self.driver, self.clock, Timer)
        self.addCleanup(self.advanced.close)
        profile = copy.deepcopy(self.advanced.profile)
        profile["mapping"] = {"x": 10, "y": 12, "top_right": 0, "bottom_right": 3, "bottom_left": 4, "top_left": 7}
        profile["channels"]["10"].update(min=40, max=130, zero=95, speed=60)
        profile["channels"]["12"].update(min=55, max=125, zero=90, speed=30)
        for channel in (0, 3, 4, 7):
            profile["channels"][str(channel)].update(min=40, max=140, open=100, closed=60, speed=60)
        self.profile = self.advanced.save(profile)
        self.controller = EyeController(self.config, self.clock)
        self.controller.apply_calibration(self.profile)
        self.robot = RobotControl(self.controller, self.advanced)
        self.owner = None

    def advance(self, seconds, heartbeat=True, face=None):
        for _ in range(round(seconds / 0.02)):
            self.clock.now += 0.02
            if heartbeat and self.owner and self.advanced.owned(self.owner):
                self.robot.heartbeat(self.owner)
            if face:
                self.controller.set_face(face, 320, 240, self.clock())
            self.controller.tick()
            self.advanced.tick()
            self.robot.tick()

    def positions(self):
        return [call[1:] for call in self.driver.calls if call[0] == "position"]

    def arm(self):
        self.owner = self.robot.arm()

    def test_start_reading_status_and_arming_do_not_move(self):
        self.robot.state()
        self.advance(0.1)
        self.assertEqual(self.driver.calls, [])
        self.arm()
        self.advance(0.1)
        self.assertEqual(self.positions(), [])
        self.assertEqual(self.advanced.output, "off")

    def test_manual_moves_saved_channels_with_individual_limits_and_speeds(self):
        self.arm()
        self.robot.command(self.owner, "gaze", {"x": 125, "y": 120})
        self.advance(0.2)
        self.assertEqual(self.advanced.last_commanded[10], 107)
        self.assertEqual(self.advanced.last_commanded[12], 96)
        self.advance(1)
        self.assertEqual(self.advanced.last_commanded[10], 125)
        self.assertEqual(self.advanced.last_commanded[12], 120)
        self.assertEqual({channel for channel, angle in self.positions()}, set(self.profile["mapping"].values()))
        for channel, angle in self.positions():
            settings = self.profile["channels"][str(channel)]
            self.assertTrue(settings["min"] <= angle <= settings["max"])

    def test_center_uses_saved_zero_instead_of_hardcoded_90(self):
        self.advanced.last_commanded.update({10: 120, 12: 110})
        self.arm()
        self.robot.command(self.owner, "center", {})
        self.advance(1)
        self.assertEqual(self.advanced.last_commanded[10], 95)
        self.assertEqual(self.advanced.last_commanded[12], 90)

    def test_blink_reaches_closed_and_open_at_saved_speed_without_moving_axes(self):
        self.arm()
        self.robot.command(self.owner, "blink", {})
        self.advance(2)
        for channel in (0, 3, 4, 7):
            values = [angle for ch, angle in self.positions() if ch == channel]
            self.assertIn(60, values)
            self.assertEqual(values[-1], 100)
            self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(values, values[1:])))
        self.assertFalse(any(ch in (10, 12) for ch, angle in self.positions()))
        self.assertFalse(self.controller.status()["blinking"])

    def test_tracking_drives_mapped_axis_and_missing_face_stops_correction(self):
        self.arm()
        self.robot.command(self.owner, "mode", {"mode": "tracking"})
        self.advance(1, face=(220, 100, 40, 40))
        self.assertLess(self.advanced.last_commanded[10], 95)
        self.advance(1)
        reached = self.advanced.last_commanded[10]
        self.advance(1)
        self.assertEqual(self.advanced.last_commanded[10], reached)

    def test_thinking_gesture_only_uses_an_armed_tracking_session(self):
        self.assertFalse(self.robot.start_thinking(0, 65))
        self.assertFalse(self.advanced.robot_session)
        self.arm()
        self.assertFalse(self.robot.start_thinking(0, 65))
        self.robot.command(self.owner, 'mode', {'mode': 'tracking'})
        self.assertTrue(self.robot.start_thinking(2, 65))
        self.advance(1)
        self.assertEqual(self.controller.status()['tracking_state'], 'thinking')
        self.assertTrue(any(channel in (10, 12) for channel, angle in self.positions()))
        self.assertTrue(self.robot.stop_thinking())
        self.advance(0.1, face=(140, 100, 40, 40))
        self.assertNotEqual(self.controller.status()['tracking_state'], 'thinking')

    def test_inverted_axis_reverses_tracking_direction(self):
        profile = copy.deepcopy(self.profile)
        profile["channels"]["10"]["inverted"] = True
        self.advanced.save(profile)
        self.arm()
        self.robot.command(self.owner, "mode", {"mode": "tracking"})
        self.advance(1, face=(220, 100, 40, 40))
        self.assertGreater(self.advanced.last_commanded[10], 95)

    def test_stop_and_expiry_cannot_be_revived_by_late_commands(self):
        self.arm()
        self.robot.command(self.owner, "center", {})
        self.advance(0.1)
        timer = self.advanced.timer
        old = self.owner
        self.robot.stop()
        with self.assertRaises(PermissionError):
            self.robot.command(old, "blink", {})
        self.arm()
        self.robot.command(self.owner, "center", {})
        self.advance(0.1)
        before = self.driver.calls.copy()
        self.robot.release(old)
        timer.fire()
        self.assertEqual(self.driver.calls, before)
        self.advance(3.1, heartbeat=False)
        self.assertEqual(self.advanced.output, "off")
        self.assertEqual(self.controller.mode, "preview")

    def test_main_and_calibration_sessions_are_exclusive(self):
        calibration = self.advanced.arm(0, True, live=True)
        with self.assertRaises(ValueError):
            self.robot.arm()
        self.advanced.release(calibration)
        self.arm()
        with self.assertRaises(ValueError):
            self.advanced.arm(0, True, live=True)
        with self.assertRaises(ValueError):
            self.advanced.live_move(self.owner, 90, 45, 135)

    def test_foreign_owner_and_out_of_range_commands_do_not_move(self):
        self.arm()
        with self.assertRaises(PermissionError):
            self.robot.command("wrong", "gaze", {"x": 100, "y": 100})
        with self.assertRaises(ValueError):
            self.robot.command(self.owner, "gaze", {"x": 131, "y": 90})
        with self.assertRaises(ValueError):
            self.advanced.robot_pose(self.owner, {"x": 200})
        self.advance(0.1)
        self.assertEqual(self.positions(), [])

    def test_driver_failure_stops_everything_and_reports_error(self):
        self.arm()
        self.robot.command(self.owner, "center", {})
        self.driver.position = lambda *args: (_ for _ in ()).throw(OSError("I2C error"))
        self.advance(0.1)
        self.assertEqual(self.controller.mode, "preview")
        self.assertFalse(self.advanced.robot_session)
        self.assertEqual(self.advanced.output, "off")
        self.assertIn("I2C error", self.robot.state()["error"])

    def test_poweroff_and_watchdog_stop_robot_session(self):
        self.arm()
        self.robot.command(self.owner, "center", {})
        self.advance(0.1)
        scheduled = []
        self.advanced.shutdown(lambda: scheduled.append(self.advanced.output))
        self.assertEqual(scheduled, ["off"])
        self.assertFalse(self.advanced.robot_session)

    def test_equal_lid_points_are_reported_without_guessing_new_values(self):
        profile = copy.deepcopy(self.profile)
        profile["channels"]["4"].update(open=45, closed=45)
        self.advanced.save(profile)
        self.assertEqual(self.robot.state()["unchanging_lids"], ["Dolna lewa powieka"])
        self.arm()
        self.robot.command(self.owner, "blink", {})
        self.advance(2)
        self.assertEqual({angle for ch, angle in self.positions() if ch == 4}, {45})

    def test_group_watchdog_stops_even_when_heartbeats_continue(self):
        self.arm()
        self.robot.command(self.owner, "center", {})
        self.advance(0.1)
        watchdog = self.advanced.timer
        self.clock.now += 0.8
        self.robot.heartbeat(self.owner)
        watchdog.fire()
        self.assertEqual(self.advanced.output, "off")
        self.assertFalse(self.advanced.robot_session)

    def test_group_speed_at_rest_persists_without_moving_or_arming(self):
        original = copy.deepcopy(self.advanced.profile)
        self.robot.set_speed('', 'lids', 240)
        saved = json.loads(self.advanced.path.read_text(encoding='utf-8'))
        self.assertEqual(saved['revision'], original['revision'] + 1)
        expected = copy.deepcopy(original)
        expected['revision'] += 1
        for role in ('top_left', 'top_right', 'bottom_left', 'bottom_right'):
            expected['channels'][str(expected['mapping'][role])]['speed'] = 240
            self.assertEqual(self.controller.servos[role]['speed'], 240)
        self.assertEqual(saved, expected)
        self.assertEqual(self.driver.calls, [])
        self.assertFalse(self.advanced.robot_session)
        self.arm()
        self.assertEqual(self.controller.servos['top_left']['speed'], 240)

    def test_speed_change_during_blink_keeps_phase_and_moves_both_eyes_faster(self):
        self.arm()
        self.robot.command(self.owner, 'blink', {})
        self.advance(0.1)
        before = self.controller.position.copy()
        self.robot.set_speed(self.owner, 'lids', 240)
        self.assertEqual(self.controller.position, before)
        self.assertEqual(self.controller.blink_phase, 'closing')
        self.assertTrue(self.advanced.owned(self.owner))
        self.advance(0.1)
        for role in ('top_left', 'top_right', 'bottom_left', 'bottom_right'):
            self.assertAlmostEqual(self.controller.position[role], before[role] - 24)
        self.advance(0.9)
        for channel in (0, 3, 4, 7):
            angles = [angle for ch, angle in self.positions() if ch == channel]
            self.assertIn(60, angles)
            self.assertEqual(angles[-1], 100)
        self.assertFalse(any(ch in (10, 12) for ch, angle in self.positions()))

    def test_eye_speed_change_preserves_target_and_lid_settings(self):
        self.arm()
        self.robot.command(self.owner, 'gaze', {'x': 125, 'y': 120})
        self.advance(0.1)
        before, target = self.controller.position.copy(), self.controller.target.copy()
        self.robot.set_speed(self.owner, 'eyes', 180)
        self.assertEqual(self.controller.position, before)
        self.assertEqual(self.controller.target, target)
        self.assertEqual(self.controller.servos['top_left']['speed'], 60)
        self.advance(0.1)
        self.assertAlmostEqual(self.controller.position['y'], before['y'] + 18)

    def test_speed_rejects_foreign_owner_calibration_and_invalid_values(self):
        original = copy.deepcopy(self.advanced.profile)
        for speed in (4, 361, True, 90.5, '180', None):
            with self.assertRaises(ValueError):
                self.robot.set_speed('', 'eyes', speed)
        with self.assertRaises(ValueError):
            self.robot.set_speed('', 'unknown', 180)
        self.arm()
        with self.assertRaises(PermissionError):
            self.robot.set_speed('foreign', 'eyes', 180)
        old = self.owner
        self.robot.stop()
        with self.assertRaises(PermissionError):
            self.robot.set_speed(old, 'eyes', 180)
        calibration = self.advanced.arm(0, True, live=True)
        with self.assertRaises(PermissionError):
            self.robot.set_speed(calibration, 'eyes', 180)
        self.assertEqual(self.advanced.profile, original)

    def test_failed_speed_save_preserves_file_and_runtime(self):
        original = copy.deepcopy(self.advanced.profile)
        contents = self.advanced.path.read_bytes()
        with patch.object(Path, 'replace', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.robot.set_speed('', 'lids', 240)
        self.assertEqual(self.advanced.profile, original)
        self.assertEqual(self.advanced.path.read_bytes(), contents)
        self.assertEqual(self.controller.servos['top_left']['speed'], 60)
        self.assertEqual(self.driver.calls, [])

    def test_identical_speed_does_not_rewrite_profile_and_old_draft_is_rejected(self):
        original = copy.deepcopy(self.advanced.profile)
        self.robot.set_speed('', 'lids', 60)
        self.assertEqual(self.advanced.profile['revision'], original['revision'])
        self.robot.set_speed('', 'lids', 240)
        with self.assertRaises(ValueError):
            self.advanced.save(original)


if __name__ == "__main__":
    unittest.main()

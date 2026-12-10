import json
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from oculix_robot.advanced import AdvancedControl
from oculix_robot.control import EyeController
from oculix_robot.power import PowerControl
from oculix_robot.web import create_app
from test_advanced import Clock, Driver, Timer


class PowerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        self.driver = Driver()
        self.advanced = AdvancedControl(self.config, self.root / "profile.json", lambda: self.driver, Clock(), Timer)
        self.addCleanup(self.advanced.close)
        self.ready = Mock(return_value=True)
        self.power = PowerControl(self.advanced, self.root / "request", self.ready)
        vision = Mock()
        vision.status.return_value = {"online": True}
        self.app = create_app(self.config, EyeController(self.config), vision, threading.Event(), self.advanced, self.power)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.token = re.search(r'name="oculix-token" content="([^"]+)"', self.client.get("/").text).group(1)

    def post(self, data=None):
        return self.client.post("/api/poweroff", json={"confirmed": True} if data is None else data,
                                headers={"X-Oculix-Token": self.token})

    def test_read_only_status_and_invalid_requests_never_schedule_shutdown(self):
        self.assertTrue(self.client.get("/api/status").json["power"]["available"])
        self.assertIn('id="power-off"', self.client.get("/").text)
        self.assertEqual(self.client.get("/api/poweroff").status_code, 405)
        self.assertEqual(self.client.post("/api/poweroff", json={"confirmed": True}).status_code, 403)
        for value in (False, None, 1, "true"):
            self.assertEqual(self.post({"confirmed": value}).status_code, 400)
        self.assertEqual(self.post([]).status_code, 400)
        self.assertFalse(self.power.request_path.exists())
        self.assertEqual(self.driver.calls, [])

    def test_poweroff_stops_live_pulse_before_request_and_blocks_new_movements(self):
        owner = self.advanced.arm(0, True)
        self.advanced.move(owner, initialize=True, linkage_free=True)
        timer = self.advanced.timer
        original_touch = Path.touch

        def check_before_request(path, **kwargs):
            self.assertEqual(self.advanced.output, "off")
            self.assertIsNone(self.advanced.owner)
            self.assertTrue(self.advanced.shutting_down)
            self.assertTrue(timer.cancelled)
            original_touch(path, **kwargs)

        with patch.object(Path, "touch", check_before_request):
            self.assertEqual(self.post().status_code, 202)
        self.assertTrue(self.power.request_path.exists())
        calls = list(self.driver.calls)
        timer.fire()
        with self.assertRaises(ValueError):
            self.advanced.arm(3, True)
        with self.assertRaises(PermissionError):
            self.advanced.move(owner, delta=1)
        with self.assertRaises(ValueError):
            self.advanced.save(self.advanced.profile)
        self.assertEqual(self.driver.calls, calls)
        self.assertTrue(self.client.get("/api/status").json["power"]["pending"])
        self.assertEqual(self.client.post("/api/command", json={"action": "center"},
                        headers={"X-Oculix-Token": self.token}).status_code, 409)

    def test_repeated_poweroff_is_idempotent_and_never_sends_position(self):
        self.assertEqual(self.post().status_code, 202)
        calls = list(self.driver.calls)
        self.assertEqual(self.post().status_code, 202)
        self.assertEqual(self.driver.calls, calls)
        self.assertFalse(any(call[0] == "position" for call in calls))

    def test_failed_pwm_stop_blocks_shutdown(self):
        self.driver.fail_off = True
        self.assertEqual(self.post().status_code, 503)
        self.assertFalse(self.power.request_path.exists())
        self.assertFalse(self.power.pending)
        self.assertEqual(self.advanced.output, "unknown")

    def test_failed_pwm_stop_in_active_session_blocks_shutdown(self):
        self.advanced.arm(0, True)
        self.driver.fail_off = True
        self.assertEqual(self.post().status_code, 503)
        self.assertFalse(self.power.request_path.exists())
        self.assertIsNone(self.advanced.owner)

    def test_unavailable_system_service_does_not_touch_hardware(self):
        self.ready.return_value = False
        self.assertEqual(self.post().status_code, 503)
        self.assertEqual(self.driver.calls, [])
        self.assertFalse(self.power.request_path.exists())

    def test_missing_runtime_directory_does_not_create_one(self):
        self.power.request_path = self.root / "missing" / "request"
        self.assertEqual(self.post().status_code, 503)
        self.assertFalse(self.power.request_path.parent.exists())
        self.assertEqual(self.driver.calls, [])

    def test_failed_request_write_leaves_pwm_off_and_allows_retry(self):
        with patch.object(Path, "touch", side_effect=OSError("read-only")):
            self.assertEqual(self.post().status_code, 503)
        self.assertFalse(self.advanced.shutting_down)
        self.assertFalse(self.power.pending)
        self.assertEqual(self.advanced.output, "off")
        self.assertEqual(self.post().status_code, 202)

    def test_arm_cannot_race_the_shutdown_request(self):
        reached = threading.Event()
        release = threading.Event()
        arm_started = threading.Event()
        result = []

        def schedule():
            reached.set()
            if not release.wait(2):
                raise RuntimeError("test timeout")

        def arm():
            arm_started.set()
            try:
                self.advanced.arm(0, True)
                result.append("armed")
            except ValueError:
                result.append("blocked")

        shutdown_thread = threading.Thread(target=lambda: self.advanced.shutdown(schedule))
        shutdown_thread.start()
        try:
            self.assertTrue(reached.wait(2))
            arm_thread = threading.Thread(target=arm)
            arm_thread.start()
            self.assertTrue(arm_started.wait(2))
        finally:
            release.set()
            shutdown_thread.join(2)
        arm_thread.join(2)
        self.assertEqual(result, ["blocked"])
        self.assertFalse(any(call[0] == "position" for call in self.driver.calls))


if __name__ == "__main__":
    unittest.main()

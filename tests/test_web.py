import json
from pathlib import Path
import re
import threading
import tempfile
import unittest

from oculix_robot.control import EyeController
from oculix_robot.web import create_app
from oculix_robot.advanced import AdvancedControl
from oculix_robot.robot import RobotControl
from test_advanced import Driver, Timer, Clock


class FakeVision:
    online = True

    def status(self):
        return {"online": self.online}

    def stream(self):
        yield b"one-frame"

    def orientation(self, rotation, mirror):
        if rotation not in (0, 90, 180, 270) or type(mirror) is not bool:
            raise ValueError("Niepoprawny obrót")


class WebTests(unittest.TestCase):
    def setUp(self):
        config = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        self.controller = EyeController(config)
        self.vision = FakeVision()
        self.app = create_app(config, self.controller, self.vision, threading.Event())
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        root = self.client.get("/")
        self.token = re.search(r'name="oculix-token" content="([^"]+)"', root.text).group(1)

    def post(self, payload):
        return self.client.post("/api/command", json=payload, headers={"X-Oculix-Token": self.token})

    def test_commands_require_same_origin_panel_token(self):
        before = self.controller.status()
        self.assertEqual(self.client.post("/api/command", json={"action": "center"}).status_code, 403)
        self.assertEqual(before, self.controller.status())

    def test_command_validation_and_hardware_state(self):
        self.assertEqual(self.post({"action": "gaze", "x": 120, "y": 500}).status_code, 400)
        self.assertEqual(self.post(["invalid"]).status_code, 400)
        self.assertEqual(self.post({"action": "enable_hardware"}).status_code, 400)
        self.assertEqual(self.post({"action": "mode", "mode": "tracking"}).status_code, 200)
        status = self.client.get("/api/status").json
        self.assertEqual(status["mode"], "tracking")
        self.assertFalse(status["hardware_active"])

    def test_untrusted_hostname_rejected(self):
        self.assertEqual(self.client.get("/", headers={"Host": "untrusted.example"}).status_code, 400)

    def test_camera_health_reports_failure_and_recovery(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.vision.online = False
        self.assertEqual(self.client.get("/healthz").status_code, 503)
        self.vision.online = True
        self.assertEqual(self.client.get("/healthz").status_code, 200)

    def test_stream_limit_and_release_after_disconnect(self):
        responses = [self.client.get("/video", buffered=False) for _ in range(3)]
        try:
            self.assertEqual(self.client.get("/video").status_code, 429)
            responses[0].close()
            responses.pop(0)
            next_response = self.client.get("/video", buffered=False)
            self.assertEqual(next_response.status_code, 200)
            responses.append(next_response)
        finally:
            for response in responses:
                response.close()


class AdvancedWebTests(unittest.TestCase):
    def setUp(self):
        config = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.driver = Driver()
        self.manager = AdvancedControl(config, Path(temporary.name) / "profile.json", lambda: self.driver, Clock(), Timer)
        self.addCleanup(self.manager.close)
        self.controller = EyeController(config)
        app = create_app(config, self.controller, FakeVision(), threading.Event(), self.manager)
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.token = re.search(r'name="oculix-token" content="([^"]+)"', self.client.get("/").text).group(1)

    def post(self, data, owner=""):
        return self.client.post("/api/advanced", json=data, headers={"X-Oculix-Token": self.token, "X-Oculix-Operator": owner})

    def test_opening_advanced_panel_does_not_touch_hardware(self):
        self.assertIn('id="advanced-panel"', self.client.get("/").text)
        self.assertEqual(self.client.get("/api/advanced").status_code, 200)
        self.assertFalse(self.client.get("/api/advanced").json["armed"])
        self.assertEqual(self.driver.calls, [])
        self.assertEqual(self.client.post("/api/advanced", json={"action": "arm", "channel": 0, "present": True}).status_code, 403)

    def test_lease_motion_and_global_stop(self):
        arm = self.post({"action": "arm", "channel": 0, "present": True})
        owner = arm.json["operator"]
        self.assertEqual(self.post({"action": "initialize", "linkage_free": True}).status_code, 403)
        self.assertEqual(self.post({"action": "initialize", "linkage_free": True}, owner).status_code, 200)
        self.assertTrue(self.client.get("/api/status").json["hardware_active"])
        self.assertEqual(self.post({"action": "stop"}).status_code, 200)
        self.assertFalse(self.client.get("/api/status").json["hardware_active"])
        self.assertEqual(self.post({"action": "move", "delta": 1}, owner).status_code, 403)

    def test_save_mapping_and_zero_without_motion(self):
        profile = self.client.get("/api/advanced").json["profile"]
        profile["mapping"]["x"], profile["mapping"]["top_left"] = 0, 15
        profile["channels"]["0"]["zero"] = 94
        saved = self.post({"action": "save", "profile": profile})
        self.assertEqual(saved.status_code, 200)
        state = self.client.get("/api/status").json
        self.assertEqual(state["servos"]["x"]["channel"], 0)
        self.assertEqual(state["servos"]["x"]["neutral"], 94)
        self.assertEqual(self.driver.calls, [])

    def test_invalid_profile_and_hardware_error(self):
        self.assertEqual(self.post({"action": "save", "profile": {}}).status_code, 400)
        self.assertEqual(self.post({"action": "arm", "channel": True, "present": True}).status_code, 400)
        self.driver.fail_off = True
        self.assertEqual(self.post({"action": "arm", "channel": 0, "present": True}).status_code, 503)
        self.assertFalse(self.manager.state()["armed"])

    def test_live_slider_uses_current_limits_without_calibration_gate(self):
        arm = self.post({"action": "arm", "channel": 0, "present": True, "live": True})
        owner = arm.json["operator"]
        moved = self.post({"action": "live_move", "angle": 20, "min": 10, "max": 160}, owner)
        self.assertEqual(moved.status_code, 200)
        self.assertEqual(self.driver.calls[-1], ("position", 0, 20))
        self.assertEqual(moved.json["state"]["limits"], [10, 160])
        self.assertFalse(moved.json["state"]["profile"]["channels"]["0"]["verified"])
        self.assertEqual(self.post({"action": "live_move", "angle": 170, "min": 10, "max": 160}, owner).status_code, 400)

    def test_live_test_and_release_require_same_session(self):
        owner = self.post({"action": "arm", "channel": 3, "present": True, "live": True}).json["operator"]
        test = {"action": "sweep", "angle": 90, "min": 80, "max": 100}
        self.assertEqual(self.post(test).status_code, 403)
        self.assertEqual(self.post(test, owner).status_code, 200)
        self.assertTrue(self.manager.sweeping)
        self.post({"action": "release"}, "old session")
        self.assertTrue(self.manager.sweeping)
        self.post({"action": "release"}, owner)
        self.assertFalse(self.manager.sweeping)
        self.assertEqual(self.manager.output, "off")

    def test_speed_endpoint_preserves_sweep_and_checks_owner_and_limits(self):
        owner = self.post({"action": "arm", "channel": 0, "present": True, "live": True}).json["operator"]
        started = self.post({"action": "sweep", "angle": 90, "min": 80, "max": 100, "speed": 120}, owner)
        self.assertEqual(started.json["state"]["speed"], 120)
        self.assertEqual(self.post({"action": "speed", "speed": 180}).status_code, 403)
        self.assertEqual(self.post({"action": "speed", "speed": 361}, owner).status_code, 400)
        changed = self.post({"action": "speed", "speed": 180}, owner)
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json["state"]["speed"], 180)
        self.assertTrue(changed.json["state"]["sweeping"])


class RobotWebTests(unittest.TestCase):
    def setUp(self):
        config = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.clock, self.driver = Clock(), Driver()
        self.advanced = AdvancedControl(config, Path(temporary.name) / "profile.json", lambda: self.driver, self.clock, Timer)
        self.addCleanup(self.advanced.close)
        profile = self.advanced.save(self.advanced.profile)
        self.controller = EyeController(config, self.clock)
        self.controller.apply_calibration(profile)
        self.robot = RobotControl(self.controller, self.advanced)
        app = create_app(config, self.controller, FakeVision(), threading.Event(), self.advanced, robot=self.robot)
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.token = re.search(r'name="oculix-token" content="([^"]+)"', self.client.get("/").text).group(1)

    def post(self, data, owner=""):
        return self.client.post("/api/command", json=data, headers={"X-Oculix-Token": self.token, "X-Oculix-Robot": owner})

    def test_main_read_and_arm_are_motionless_and_csrf_is_required(self):
        state = self.client.get("/api/status").json
        self.assertEqual(state["backend"], "lu9685")
        self.assertTrue(state["robot"]["available"])
        self.assertEqual(self.driver.calls, [])
        self.assertEqual(self.client.post("/api/command", json={"action": "arm"}).status_code, 403)
        arm = self.post({"action": "arm"})
        self.assertEqual(arm.status_code, 200)
        self.assertTrue(arm.json["robot"]["owned"])
        self.assertFalse(any(call[0] == "position" for call in self.driver.calls))

    def test_main_commands_reach_driver_and_preview_stops_hardware(self):
        owner = self.post({"action": "arm"}).json["operator"]
        self.assertEqual(self.post({"action": "gaze", "x": 105, "y": 100}).status_code, 403)
        self.assertEqual(self.post({"action": "gaze", "x": 105, "y": 100}, owner).status_code, 200)
        self.clock.now += 0.1
        self.controller.tick(); self.advanced.tick(); self.robot.tick()
        self.assertIn(("position", 15, 93), self.driver.calls)
        state = self.client.get("/api/status", headers={"X-Oculix-Robot": owner}).json
        self.assertTrue(state["robot"]["owned"])
        self.assertTrue(state["hardware_active"])
        self.assertFalse(state["calibration_armed"])
        self.assertEqual(self.post({"action": "mode", "mode": "preview"}).status_code, 200)
        self.assertEqual(self.advanced.output, "off")
        self.assertEqual(self.post({"action": "center"}, owner).status_code, 403)

    def test_operator_exclusivity_and_range_errors_are_clear(self):
        owner = self.post({"action": "arm"}).json["operator"]
        self.assertEqual(self.post({"action": "gaze", "x": 999, "y": 90}, owner).status_code, 400)
        self.assertEqual(self.post({"action": "arm"}).status_code, 400)
        self.assertEqual(self.post({"action": "heartbeat"}, owner).status_code, 200)
        self.assertEqual(self.post({"action": "release"}, owner).status_code, 200)
        self.assertFalse(self.advanced.robot_session)

    def test_main_speed_saves_at_rest_without_arming_and_requires_csrf(self):
        data = {"action": "speed", "group": "lids", "speed": 240}
        self.assertEqual(self.client.post('/api/command', json=data).status_code, 403)
        self.assertEqual(self.post(data).status_code, 200)
        self.assertEqual(self.driver.calls, [])
        state = self.client.get('/api/status').json
        self.assertEqual(state['servos']['top_left']['speed'], 240)
        self.assertEqual(state['servos']['x']['speed'], 30)
        self.assertFalse(state['robot']['armed'])
        self.assertEqual(self.post({**data, 'speed': 361}).status_code, 400)

    def test_live_speed_requires_owner_and_preserves_running_command(self):
        owner = self.post({'action': 'arm'}).json['operator']
        self.post({'action': 'gaze', 'x': 120, 'y': 100}, owner)
        data = {'action': 'speed', 'group': 'eyes', 'speed': 180}
        self.assertEqual(self.post(data).status_code, 403)
        self.assertEqual(self.post(data, owner).status_code, 200)
        self.assertTrue(self.advanced.owned(owner))
        self.assertEqual(self.controller.target['x'], 120)
        self.clock.now += 0.1
        self.controller.tick(); self.advanced.tick(); self.robot.tick()
        self.assertIn(('position', 15, 108), self.driver.calls)


if __name__ == "__main__":
    unittest.main()

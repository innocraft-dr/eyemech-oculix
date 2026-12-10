"""Connect the main eye model to the shared, exclusive I2C session."""

from .advanced import ROLES


class RobotControl:
    def __init__(self, controller, advanced):
        self.controller = controller
        self.advanced = advanced
        self.token = None
        self.roles = set()
        self.lock = advanced.lock

    def arm(self):
        with self.lock:
            if not self.advanced.path.exists():
                raise ValueError("Najpierw zapisz zakresy i przypisania w trybie zaawansowanym")
            token = self.advanced.arm_robot()
            self.controller.apply_calibration(self.advanced.profile)
            self.controller.seed_positions(self.advanced.last_commanded)
            self.token, self.roles = token, set()
            return token

    def require_owner(self, token):
        self.advanced.require_owner(token)
        if not self.advanced.robot_session:
            raise PermissionError("Ta sesja należy do kalibracji pojedynczego serwa")

    def command(self, token, action, data):
        with self.lock:
            self.require_owner(token)
            if action == "blink" and self.controller.mode == "preview":
                self.controller.command("mode", {"mode": "manual"})
            self.controller.command(action, data)
            # Blinking alone should not reposition the eye axes.
            if action == "blink":
                self.roles.update(set(ROLES) - {"x", "y"})
            else:
                self.roles.update(ROLES)
            self.advanced.heartbeat(token)

    def heartbeat(self, token):
        with self.lock:
            self.require_owner(token)
            self.advanced.heartbeat(token)

    def set_speed(self, token, group, speed):
        with self.lock:
            profile = self.advanced.set_group_speed(token, group, speed)
            self.controller.apply_speeds(profile)

    def start_thinking(self, variant=0, percent=65):
        """Animate only an already armed tracking session; never enables PWM itself."""
        with self.lock:
            if (self.token is None or not self.advanced.robot_session
                    or not self.advanced.owned(self.token)
                    or self.controller.mode != 'tracking'):
                return False
            started = self.controller.start_thinking(variant, percent)
            if started:
                self.roles.update({'x', 'y'})
            return started

    def stop_thinking(self):
        with self.lock:
            return self.controller.stop_thinking()

    def release(self, token):
        with self.lock:
            if self.advanced.robot_session and self.advanced.owned(token):
                self.stop()

    def stop(self):
        with self.lock:
            try:
                self.controller.stop_thinking()
                self.advanced.stop()
            finally:
                self.token, self.roles = None, set()
                self.controller.command("mode", {"mode": "preview"})

    def tick(self):
        with self.lock:
            if self.token is None:
                return
            if not self.advanced.robot_session or not self.advanced.owned(self.token):
                self.token, self.roles = None, set()
                self.controller.command("mode", {"mode": "preview"})
                return
            if not self.roles:
                return
            state = self.controller.status()
            positions = {role: round(state["servos"][role]["angle"]) for role in self.roles}
            try:
                self.advanced.robot_pose(self.token, positions)
            except (OSError, PermissionError, ValueError) as exc:
                self.advanced.error = str(exc)
                self.advanced.close()
                self.token, self.roles = None, set()
                self.controller.command("mode", {"mode": "preview"})

    def state(self, token=None):
        with self.lock:
            profile = self.advanced.profile
            return {"available": self.advanced.path.exists(),
                    "armed": self.advanced.robot_session,
                    "owned": self.advanced.robot_session and self.advanced.owned(token),
                    "error": self.advanced.error,
                    "profile_revision": profile["revision"],
                    "unchanging_lids": [ROLES[role] for role, channel in profile["mapping"].items()
                        if role not in ("x", "y") and profile["channels"][str(channel)]["open"] == profile["channels"][str(channel)]["closed"]]}

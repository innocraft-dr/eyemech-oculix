import unittest

from oculix_robot.calibrate import CalibrationSession, LU9685


class Driver:
    def __init__(self):
        self.calls = []

    def off(self):
        self.calls.append(("off",))

    def frequency_50hz(self):
        self.calls.append(("frequency", 50))

    def position(self, channel, angle):
        self.calls.append(("position", channel, angle))

    def disable(self, channel):
        self.calls.append(("disable", channel))


class CalibrationTests(unittest.TestCase):
    def test_start_and_missing_mechanical_confirmation_never_move(self):
        driver = Driver()
        session = CalibrationSession(driver, 9, sleep=lambda _: None)
        session.prepare()
        with self.assertRaises(ValueError):
            session.center()
        with self.assertRaises(ValueError):
            session.step(1)
        self.assertEqual(driver.calls, [("off",)])

    def test_each_movement_is_followed_by_disable_and_only_selected_channel_moves(self):
        driver = Driver()
        session = CalibrationSession(driver, 9, linkage_free=True, sleep=lambda _: None)
        session.center()
        session.step(1)
        self.assertEqual(driver.calls, [("off",), ("frequency", 50), ("position", 9, 90),
                                       ("disable", 9), ("position", 9, 91), ("disable", 9)])
        with self.assertRaises(ValueError):
            session.center()

    def test_interruption_turns_output_off_and_invalidates_reference(self):
        driver = Driver()

        def interrupt(seconds):
            raise KeyboardInterrupt

        session = CalibrationSession(driver, 0, linkage_free=True, sleep=interrupt)
        with self.assertRaises(KeyboardInterrupt):
            session.center()
        self.assertEqual(driver.calls[-1], ("disable", 0))
        self.assertIsNone(session.reference)

    def test_position_write_failure_still_attempts_disable(self):
        driver = Driver()

        def failure(channel, angle):
            raise OSError("bus failed")

        driver.position = failure
        session = CalibrationSession(driver, 3, linkage_free=True, sleep=lambda _: None)
        with self.assertRaises(OSError):
            session.center()
        self.assertEqual(driver.calls[-1], ("disable", 3))
        self.assertIsNone(session.reference)

    def test_steps_and_duration_cannot_bypass_limits(self):
        driver = Driver()
        session = CalibrationSession(driver, 15, sleep=lambda _: None)
        session.reference = 135
        for delta in (True, 0, 2, 1.0, 100, 1):
            with self.assertRaises(ValueError):
                session.step(delta)
        self.assertEqual(driver.calls, [])
        for seconds in (True, -1, 0.5, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                CalibrationSession(driver, 15, seconds=seconds)

    def test_emergency_off_attempts_remaining_channels_after_one_failure(self):
        driver = LU9685()
        disabled = []

        def disable(channel):
            disabled.append(channel)
            if channel == 3:
                raise OSError("failed")

        driver.disable = disable
        with self.assertRaises(OSError):
            driver.off()
        self.assertEqual(disabled, list(range(20)))


if __name__ == "__main__":
    unittest.main()

import copy
import math
import unittest

from oculix_robot.control import EyeController
from oculix_robot.settings import validate
from oculix_robot.tracking import FaceMotion
from test_control import Clock, configuration


def face_box(bearing, pose, direction=-1, fov=60):
    error = math.tan(math.radians((bearing - pose) / direction)) / math.tan(math.radians(fov / 2))
    return (140 + 160 * error, 100, 40, 40)


class TrackingTests(unittest.TestCase):
    def setUp(self):
        self.config = configuration()
        self.config['tracking']['auto_blink'] = False
        self.clock = Clock()
        self.control = EyeController(self.config, self.clock)
        self.control.command('mode', {'mode': 'tracking'})

    def sample(self, bearing=None, dt=0.1):
        self.clock.advance(dt)
        box = None if bearing is None else face_box(bearing, self.control.position['x'])
        self.control.set_face(box, 320, 240, self.clock())
        self.control.tick()

    def moving_face(self):
        for index in range(10):
            self.sample(90 - 1.5 * index)

    def test_predicts_last_direction_then_returns_to_neutral(self):
        self.moving_face()
        before = self.control.position['x']
        self.sample(None)
        self.assertLess(self.control.position['x'], before)
        self.assertEqual(self.control.status()['tracking_state'], 'coasting')
        self.assertFalse(self.control.status()['face_detected'])
        for _ in range(15):
            self.sample(None)
        stopped = self.control.position['x']
        self.assertEqual(self.control.status()['tracking_state'], 'waiting')
        for _ in range(15):
            self.sample(None)
        self.assertGreater(self.control.position['x'], stopped)
        self.assertEqual(self.control.position['x'], self.control.servos['x']['neutral'])
        self.assertEqual(self.control.status()['tracking_state'], 'centering')
        self.assertLessEqual(before - stopped, self.config['tracking']['prediction_degrees'] + 1e-8)

    def test_stalled_camera_does_not_keep_predicting(self):
        self.moving_face()
        self.sample(None)
        self.clock.advance(self.config['tracking']['face_timeout'] + 0.01)
        before = self.control.position['x']
        self.control.tick()
        self.assertEqual(self.control.position['x'], before)
        self.assertEqual(self.control.status()['tracking_state'], 'waiting')

    def test_camera_failure_discards_motion_immediately(self):
        self.moving_face()
        self.control.invalidate_face()
        before = self.control.position.copy()
        self.clock.advance(0.02)
        self.control.tick()
        self.assertEqual(self.control.position, before)
        self.assertEqual(self.control.motion.velocity, (0, 0))

    def test_prediction_never_reverses_last_direction_after_overshoot(self):
        self.moving_face()
        tracker = self.control.motion
        tracker.observe(None, 320, 240, self.clock() + 0.1, (60, 90), (-1, -1))
        self.assertLess(tracker.velocity[0], 0)
        # The camera is already beyond the estimated position of the moving face.
        self.assertEqual(tracker.speeds(self.clock() + 0.1, (60, 90))[0], 0)

    def test_stop_and_restart_cannot_reuse_old_direction(self):
        self.moving_face()
        self.sample(None)
        self.control.command('mode', {'mode': 'preview'})
        self.control.command('mode', {'mode': 'tracking'})
        before = self.control.position.copy()
        for _ in range(10):
            self.sample(None)
        self.assertEqual(before, self.control.position)

    def test_single_detection_cannot_trigger_blind_following(self):
        self.sample(70)
        before = self.control.position['x']
        self.sample(None)
        self.assertEqual(before, self.control.position['x'])

    def test_distance_budget_is_hard_limit_including_feed_forward(self):
        self.control.motion.options['prediction_degrees'] = 1
        self.moving_face()
        before = self.control.position['x']
        for _ in range(15):
            self.sample(None)
            self.assertLessEqual(abs(self.control.position['x'] - before), 1.000001)

    def test_saved_speed_and_mechanical_limits_are_respected(self):
        self.control.servos['x'].update(min=85, max=95, speed=5)
        positions = []
        for index in range(100):
            before = self.control.position['x']
            self.sample(60 if index < 25 else None)
            positions.append(self.control.position['x'])
            self.assertTrue(85 <= self.control.position['x'] <= 95)
            self.assertLessEqual(abs(self.control.position['x'] - before), 0.500001)
        self.assertEqual(min(positions), 85)
        self.assertEqual(self.control.position['x'], 90)

    def test_vertical_detector_jitter_does_not_create_false_velocity_or_eye_motion(self):
        positions = []
        for index in range(90):
            pose = self.control.position['y']
            error = math.tan(math.radians((90 - pose) / self.config['tracking']['direction_y']))
            error /= math.tan(math.radians(self.config['tracking']['vertical_fov'] / 2))
            self.clock.advance(1 / 15)
            jitter = 5 if index % 2 else -5
            self.control.set_face((140, 100 + 120 * error + jitter, 40, 40), 320, 240, self.clock())
            self.control.tick()
            positions.append(self.control.position['y'])
        self.assertLess(max(positions) - min(positions), 0.1)
        self.assertAlmostEqual(self.control.motion.velocity[1], 0)

    def test_isolated_false_detections_do_not_cancel_return_to_neutral(self):
        for _ in range(20):
            self.sample(70)
        self.assertLess(self.control.position['x'], 85)
        for _ in range(10):
            self.sample(None)
        for index in range(30):
            if index % 5 == 0:
                self.clock.advance(0.1)
                self.control.set_face((250, 20, 40, 40), 320, 240, self.clock())
                self.control.tick()
            else:
                self.sample(None)
        self.assertEqual(self.control.position['x'], self.control.servos['x']['neutral'])
        self.assertEqual(self.control.position['y'], self.control.servos['y']['neutral'])
        self.assertEqual(self.control.status()['tracking_state'], 'centering')
        self.assertFalse(self.control.status()['face_detected'])

    def test_reacquisition_can_reverse_direction_without_old_inertia(self):
        self.moving_face()
        for _ in range(4):
            self.sample(None)
        before = self.control.position['x']
        for _ in range(6):
            self.sample(115)
        self.assertGreater(self.control.position['x'], before)
        self.assertEqual(self.control.status()['tracking_state'], 'following')

    def test_missing_frames_do_not_extend_the_prediction_deadline(self):
        self.moving_face()
        seen = self.control.motion.seen_time
        for _ in range(20):
            self.sample(None)
        self.assertEqual(self.control.motion.seen_time, seen)
        self.assertEqual(self.control.motion.state, 'waiting')

    def test_old_frames_after_reset_and_out_of_order_frames_are_ignored(self):
        self.moving_face()
        timestamp = self.clock()
        self.control.invalidate_face()
        self.control.set_face((200, 100, 40, 40), 320, 240, timestamp - 0.1)
        self.assertIsNone(self.control.face)
        self.sample(80)
        before = self.control.motion.previous
        self.control.set_face((0, 100, 40, 40), 320, 240, timestamp)
        self.assertEqual(self.control.motion.previous, before)

    def test_camera_motion_is_not_mistaken_for_a_moving_person(self):
        tracker = FaceMotion(self.config['tracking'])
        for index in range(20):
            pose = 90 - index * 0.8
            tracker.observe(face_box(70, pose), 320, 240, 100 + index * 0.1, (pose, 90), (-1, -1))
        self.assertAlmostEqual(tracker.velocity[0], 0, places=6)
        self.assertAlmostEqual(tracker.bearing[0], 70, places=6)

    def test_capture_pose_is_interpolated_for_delayed_detection(self):
        self.control.pose_history.clear()
        self.control.pose_history.extend([(100, 90, 90), (100.1, 80, 90), (100.2, 70, 90)])
        self.clock.value = 100.2
        self.control.position['x'] = 70
        self.control.set_face(face_box(60, 85), 320, 240, 100.05)
        self.assertAlmostEqual(self.control.motion.bearing[0], 60)

    def test_y_axis_and_inverted_x_keep_correct_direction(self):
        self.control.servos['x']['inverted'] = True
        for index in range(5):
            self.clock.advance(0.1)
            self.control.set_face((160 + index * 5, 120 + index * 4, 40, 40), 320, 240, self.clock())
            self.control.tick()
        self.assertGreater(self.control.position['x'], 90)
        self.assertLess(self.control.position['y'], 90)
        before = self.control.position.copy()
        self.sample(None)
        self.assertGreater(self.control.position['x'], before['x'])
        self.assertLess(self.control.position['y'], before['y'])

    def test_invalid_prediction_configuration_rejected(self):
        for name, value in (('prediction_seconds', -1), ('prediction_seconds', 10),
                            ('prediction_degrees', 60), ('lookahead', float('nan')),
                            ('horizontal_fov', 0), ('vertical_fov', True),
                            ('acquire_frames', 1), ('acquire_frames', 3.5),
                            ('velocity_window', 2), ('return_seconds', 0.1),
                            ('return_speed', 500)):
            config = copy.deepcopy(self.config)
            config['tracking'][name] = value
            with self.assertRaises(ValueError):
                validate(config)

    def test_prediction_can_be_disabled(self):
        self.control.motion.options['prediction_seconds'] = 0
        self.moving_face()
        before = self.control.position.copy()
        self.sample(None)
        self.assertEqual(before, self.control.position)


def simulate(legacy=False, fps=7, delay=0.1, missing=(1.8, 2.2)):
    """Moving-camera model with frame latency and a temporary detection loss."""
    config, clock = configuration(), Clock()
    config['tracking']['auto_blink'] = False
    control = EyeController(config, clock)
    control.command('mode', {'mode': 'tracking'})
    queue, errors, next_frame, old_error, seen, visible = [], [], 0, 0, -10, False
    for step in range(450):
        t = step * 0.01
        clock.value = 100 + t
        world = 90 - 18 * min(2.4, max(0, t - 0.4))
        if t >= next_frame:
            box = None if missing[0] <= t <= missing[1] else face_box(world, control.position['x'])
            queue.append((t + delay, 100 + t, box))
            next_frame += 1 / fps
        while queue and queue[0][0] <= t:
            _, timestamp, box = queue.pop(0)
            if legacy:
                visible = box is not None
                if visible:
                    raw = (box[0] + 20 - 160) / 160
                    old_error = old_error + 0.4 * (raw - old_error) if timestamp - seen <= 0.6 else raw
                    seen = timestamp
                else:
                    old_error = 0
            else:
                control.set_face(box, 320, 240, timestamp)
        if legacy:
            if visible and clock() - seen < 0.6:
                velocity = -25 * old_error if abs(old_error) > 0.08 else 0
                control.position['x'] = max(30, min(150, control.position['x'] + velocity * 0.01))
        else:
            control.tick()
        if 1 < t < 3.2:
            errors.append(abs(world - control.position['x']))
    return sum(errors) / len(errors), control.position['x']


class TrackingSimulationTests(unittest.TestCase):
    def test_moving_face_lag_is_reduced_at_seven_fps_with_lost_frames(self):
        old, _ = simulate(legacy=True)
        new, final = simulate()
        self.assertLess(new, old * 0.5, (new, old))
        self.assertAlmostEqual(final, 46.8, delta=2)

    def test_tracking_is_stable_at_higher_frame_rate(self):
        error, final = simulate(fps=15, delay=0.06)
        self.assertLess(error, 5)
        self.assertAlmostEqual(final, 46.8, delta=2)


if __name__ == '__main__':
    unittest.main()

import json
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

from oculix_robot.control import EyeController
from oculix_robot.vision import Vision, attention_score


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        self.stop = threading.Event()
        self.control = EyeController(self.config)
        self.vision = Vision(self.config, self.control, self.stop)

    def test_blank_frame_pipeline_and_clean_shutdown(self):
        worker = threading.Thread(target=self.vision.detect_loop, daemon=True)
        worker.start()
        try:
            with self.vision.lock:
                self.vision.frame = np.zeros((480, 640, 3), dtype=np.uint8)
                self.vision.frame_at = time.monotonic()
                self.vision.counter += 1
                self.vision.lock.notify_all()
                self.assertTrue(self.vision.lock.wait_for(lambda: self.vision.jpeg is not None, timeout=5))
            self.assertTrue(self.vision.status()["online"])
            self.assertEqual(self.vision.size, (640, 480))
            self.assertEqual(self.vision.face_count, 0)
            self.assertTrue(self.vision.jpeg.startswith(b"\xff\xd8"))
        finally:
            self.stop.set()
            with self.vision.lock:
                self.vision.lock.notify_all()
            worker.join(timeout=2)
        self.assertFalse(worker.is_alive())

    def test_rotating_camera_cancels_tracking_and_invalidates_target(self):
        self.control.command("mode", {"mode": "tracking"})
        self.control.set_face((10, 10, 80, 80), 640, 480, time.monotonic())
        self.vision.orientation(90, True)
        self.assertEqual(self.control.mode, "preview")
        self.assertFalse(self.control.status()["face_detected"])
        self.assertEqual(self.vision.rotation, 90)

    def test_stale_frame_is_not_reported_as_live(self):
        self.vision.processed_at = time.monotonic() - 10
        self.vision.error = None
        self.assertFalse(self.vision.status()["online"])

    def test_attention_score_prefers_centered_frontal_face_with_visible_eyes(self):
        self.assertEqual(attention_score(None, 640, 480, 2), 0)
        engaged = attention_score((240, 140, 160, 160), 640, 480, 2)
        distant = attention_score((5, 20, 20, 20), 640, 480, 0)
        self.assertGreaterEqual(engaged, 0.9)
        self.assertLess(distant, 0.7)

    def run_capture_start(self, command):
        capture = Mock()
        calls = []
        def read():
            calls.append('frame')
            if len(calls) >= 3:
                self.stop.set()
            return True, np.zeros((480, 640, 3), dtype=np.uint8)
        def configure(*args, **kwargs):
            calls.append('control')
            return command(*args, **kwargs)
        capture.read.side_effect = read
        with patch('oculix_robot.vision.cv2.VideoCapture', return_value=capture), \
             patch('oculix_robot.vision.subprocess.run', side_effect=configure):
            self.vision.capture_loop()
        self.assertEqual(calls, ['frame', 'control', 'frame'])
        self.assertEqual(self.vision.counter, 1)
        self.assertIsNotNone(self.vision.frame)
        capture.release.assert_called_once()

    def test_fixed_fps_applied_after_stream_starts(self):
        self.run_capture_start(lambda *args, **kwargs: Mock(returncode=0))

    def test_camera_still_streams_without_v4l2_tool(self):
        def missing(*args, **kwargs):
            raise FileNotFoundError('v4l2-ctl unavailable')
        self.run_capture_start(missing)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for the shared capture session, its status and the simulator."""

from __future__ import annotations

import gc
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from src.core.device.base import BaseDeviceBackend, CaptureError
from src.core.device.platforms.simulator import SimulatorBackend
from src.core.device_manager import ThermalDeviceManager
from src.core.processor import process_thermal_frame


def _wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


class _ScriptedBackend(BaseDeviceBackend):
    """Runs the given function as its capture loop."""

    def __init__(self, script):
        super().__init__()
        self.script = script

    def get_device_names(self):
        return ["Scripted"]

    def _capture_loop(self, device_index, stop_event):
        self.script(self, stop_event)

    def send(self, stop_event):
        self._publish_frame(stop_event, np.zeros(16, np.uint8), 2, 4, 4)


class CaptureSessionTests(unittest.TestCase):
    def setUp(self):
        # Free the Tk objects left by other tests here: a capture thread would deadlock on them.
        gc.collect()

    def _start(self, script):
        backend = _ScriptedBackend(script)
        self.addCleanup(backend.stop)
        backend.start(0)
        return backend

    def test_connecting_streaming_stopped(self):
        go = threading.Event()

        def script(backend, stop_event):
            go.wait(2)
            backend.send(stop_event)
            stop_event.wait(2)

        backend = self._start(script)
        self.assertEqual(backend.status, "connecting")
        self.assertIsNone(backend.get_latest_frame())
        go.set()
        self.assertTrue(_wait_until(lambda: backend.status == "streaming"))
        self.assertIsNotNone(backend.get_latest_frame())
        backend.stop()
        self.assertEqual(backend.status, "stopped")
        self.assertIsNone(backend.get_latest_frame())

    def test_capture_error_reports_reason_and_drops_the_stale_frame(self):
        def script(backend, stop_event):
            backend.send(stop_event)
            raise CaptureError("The camera was unplugged")

        backend = self._start(script)
        self.assertTrue(_wait_until(lambda: backend.status == "lost"))
        self.assertEqual(backend.error, "The camera was unplugged")
        self.assertFalse(backend.is_connected)
        self.assertIsNone(backend.get_latest_frame())

    def test_loop_that_returns_by_itself_is_a_loss(self):
        backend = self._start(lambda _b, _s: None)
        self.assertTrue(_wait_until(lambda: backend.status == "lost"))

    def test_silent_camera_is_lost(self):
        def script(backend, stop_event):
            backend.send(stop_event)
            stop_event.wait(2)

        backend = self._start(script)
        self.assertTrue(_wait_until(lambda: backend.get_latest_frame() is not None))
        with patch.object(BaseDeviceBackend, "FRAME_TIMEOUT_S", 0.05):
            self.assertTrue(_wait_until(lambda: backend.status == "lost"))
        self.assertIn("stopped sending", backend.error)

    def test_restart_after_loss_and_late_frames_of_an_old_session_are_ignored(self):
        events = []

        def script(backend, stop_event):
            events.append(stop_event)
            if len(events) == 1:
                raise CaptureError("first try fails")
            stop_event.wait(2)

        backend = self._start(script)
        self.assertTrue(_wait_until(lambda: backend.status == "lost"))
        backend.start(0)
        self.assertTrue(_wait_until(lambda: len(events) == 2))
        self.assertEqual(backend.status, "connecting")
        backend.send(events[0])
        self.assertIsNone(backend.get_latest_frame())
        backend.send(events[1])
        self.assertIsNotNone(backend.get_latest_frame())

    def test_listeners_get_every_frame_and_a_failing_one_is_isolated(self):
        received = []

        def bad(_frame):
            raise ValueError("listener bug")

        def script(backend, stop_event):
            for _ in range(50):
                backend.send(stop_event)
            stop_event.wait(2)

        backend = _ScriptedBackend(script)
        self.addCleanup(backend.stop)
        backend.add_frame_listener(bad)
        backend.add_frame_listener(received.append)
        with self.assertLogs("src.core.device.base", "ERROR"):
            backend.start(0)
            self.assertTrue(_wait_until(lambda: len(received) == 50))
        backend.remove_frame_listener(received.append)


class SimulatorTests(unittest.TestCase):
    def test_frames_look_like_a_tc001(self):
        frame = SimulatorBackend().make_frame(0)
        self.assertEqual((frame.dtype, frame.shape), (np.uint8, (384 * 512,)))
        raw = frame[192 * 512:].view('<u2')
        self.assertTrue(np.all(raw % 4 == 0))
        image, info, _ = process_thermal_frame(frame, 256, 384, 512, {})
        self.assertEqual(image.shape, (192, 256, 3))
        self.assertTrue(20 < info['min_c'] < 25 and 35 < info['max_c'] < 45)

    def test_manager_simulates_without_loading_a_real_backend(self):
        with patch.object(ThermalDeviceManager, "_init_backend", side_effect=AssertionError):
            camera = ThermalDeviceManager(simulate=True)
        self.assertTrue(camera.is_simulated)
        self.assertEqual(camera.get_device_names(), ["Simulated TC001"])
        camera.start(0)
        self.addCleanup(camera.stop)
        self.assertTrue(_wait_until(lambda: camera.status == "streaming"))


if __name__ == "__main__":
    unittest.main()

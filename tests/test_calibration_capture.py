import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from src.core.components.calibration import FLAT_FIELD_LIVE_FRAMES, PluginClass
from src.core.components.calibration.model import CalibrationProfile
from src.core.events import EventBus
from src.gui.theme import apply_theme
import tests._headless  # noqa: F401

FRAME = np.full((192, 256), 19000, dtype=np.uint16)


class FakeRoot:
    """Records after() timers so the test can fire them by hand."""

    def __init__(self):
        self.timers = {}
        self._next = 0

    def after(self, _ms, callback):
        self._next += 1
        self.timers[self._next] = callback
        return self._next

    def after_cancel(self, timer_id):
        self.timers.pop(timer_id, None)


class FlatFieldCaptureTests(unittest.TestCase):
    def setUp(self):
        self.tk_root = tk.Tk()
        self.tk_root.withdraw()
        apply_theme(self.tk_root)
        self.live_frame = {"frame": object()}
        camera = SimpleNamespace(get_latest_frame=lambda: self.live_frame)
        self.logs = []
        self.context = SimpleNamespace(
            event_bus=EventBus(),
            state={"params": {}, "camera_connected": True, "frozen_frame_data": None},
            root=FakeRoot(),
            get_service=lambda name: camera,
            register_service=lambda name, service: None,
        )
        self.context.event_bus.subscribe("LOG_MESSAGE", self.logs.append)
        with patch.object(CalibrationProfile, "auto_load_default", return_value=None):
            self.plugin = PluginClass()
            self.plugin.on_load(self.context)
        self.ui = self.plugin.get_ui(self.tk_root, "left_sidebar")

    def tearDown(self):
        self.plugin.on_unload(self.context)
        self.tk_root.destroy()

    def _feed(self, count=1):
        for _ in range(count):
            self.context.event_bus.pipeline("CALIBRATION_PIPELINE", FRAME, FRAME)

    def _start(self):
        self.ui.btn_capture_ff.invoke()

    def _assert_idle(self):
        self.assertEqual(self.ui.btn_capture_ff.cget("text"), "Capture Uniform Frame")
        self.assertEqual(str(self.ui.btn_capture_ff.cget("state")), "normal")
        self.assertEqual(self.plugin._ff_capture_target, 0)
        self.assertEqual(self.plugin._ff_capture_buffer, [])
        self.assertEqual(self.context.root.timers, {})

    def test_imported_file_is_never_calibrated_from_the_previous_live_frame(self):
        self._feed()
        self.context.state["frozen_frame_data"] = {"source": "import"}
        self._start()
        self._assert_idle()
        self.assertIn("No sensor frame", self.logs[-1])
        self.ui._on_auto_fit_plane()
        self.assertIn("No sensor frame", self.logs[-1])
        self.assertFalse(self.plugin.profile.enabled)
        self.assertIsNone(self.plugin.profile.flat_field_half_span_c())

    def test_refused_without_camera(self):
        self.context.state["camera_connected"] = False
        self._start()
        self._assert_idle()
        self.assertIn("No live frame", self.logs[-1])

    def test_refused_without_latest_frame(self):
        self.live_frame = None
        self._start()
        self._assert_idle()
        self.assertIn("No live frame", self.logs[-1])

    def test_completes_and_cancels_timer(self):
        self._start()
        self._feed(FLAT_FIELD_LIVE_FRAMES)
        self._assert_idle()
        self.assertIsNotNone(self.plugin.profile.flat_field_half_span_c())

    def _assert_cancelled(self):
        self._assert_idle()
        self.assertIsNone(self.plugin.profile.flat_field_half_span_c())

    def test_cancelled_on_disconnect(self):
        self._start()
        self._feed(2)
        self.context.event_bus.publish("CAMERA_STATE_CHANGED", False)
        self._assert_cancelled()

    def test_cancelled_on_reset(self):
        self._start()
        self._feed(2)
        self.ui._on_reset()
        self._assert_cancelled()

    def test_frozen_frame_cancels_and_is_not_mixed_in(self):
        self._start()
        self._feed(FLAT_FIELD_LIVE_FRAMES - 1)
        self.context.state["frozen_frame_data"] = {"frame": object()}
        self._feed()
        self._assert_cancelled()

    def test_cancelled_on_timeout(self):
        self._start()
        list(self.context.root.timers.values())[0]()
        self.context.root.timers.clear()  # a fired Tk timer is gone
        self._assert_cancelled()
        self.assertIn("timed out", self.logs[-1])

    def test_unload_cancels_timer_and_unsubscribes(self):
        self._start()
        self.plugin.on_unload(self.context)
        self.assertEqual(self.context.root.timers, {})
        self.assertFalse(any(self.context.event_bus._listeners[name] for name in
                             ("CALIBRATION_PIPELINE", "HUD_DRAW", "CAMERA_STATE_CHANGED",
                              "EXIT_CALIBRATION_MODE_REQUEST")))


if __name__ == "__main__":
    unittest.main()

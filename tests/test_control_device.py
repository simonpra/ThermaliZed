"""Unit tests for asynchronous device scanning and connection state in ControlDeviceFrame."""

from __future__ import annotations

import threading
import time
import tkinter as tk
import unittest

from src.core.components.controls.control_device import ControlDeviceFrame
from src.gui.theme import apply_theme
import tests._headless  # noqa: F401


def _has_tk_display() -> bool:
    try:
        probe = tk.Tk()
        probe.withdraw()
        probe.destroy()
        return True
    except tk.TclError:
        return False


_HAS_TK_DISPLAY = _has_tk_display()


class _DummyBus:
    def __init__(self):
        self.events = []

    def publish(self, name, payload=None):
        self.events.append((name, payload))


class _DummyParent(tk.Frame):
    def __init__(self, master, context):
        super().__init__(master)
        self.context = context
        self.control_frames = []

    def add_control_frame(self, frame):
        self.control_frames.append(frame)
        frame.pack(fill=tk.X)


class _DummyContext:
    def __init__(self, camera):
        self.event_bus = _DummyBus()
        self.state = {
            "params": {},
            "devices": [],
            "camera_connected": False,
        }
        self._services = {"camera": camera}

    def get_service(self, name):
        return self._services.get(name)


class _FakeAVFDevice:
    def __init__(self, name):
        self._name = name

    def localizedName(self):
        return self._name


class _FakeCamera:
    def __init__(self, get_devices_fn=None):
        self._get_devices_fn = get_devices_fn or (lambda: [])
        self.scan_calls = 0
        self.started_indices = []
        self.stop_calls = 0

    def get_device_names(self):
        self.scan_calls += 1
        return self._get_devices_fn()

    def start(self, idx):
        self.started_indices.append(idx)

    def stop(self):
        self.stop_calls += 1


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestControlDeviceFrame(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        apply_theme(self.root)

    def tearDown(self):
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def _pump_until(self, predicate, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.root.winfo_exists():
                self.root.update()
            if predicate():
                return True
            time.sleep(0.01)
        return predicate()

    def test_async_refresh_does_not_block_and_populates_devices(self):
        gate = threading.Event()
        devices = [_FakeAVFDevice("TC001 Thermal"), "Generic Cam"]

        def slow_scan():
            gate.wait(timeout=2.0)
            return devices

        camera = _FakeCamera(get_devices_fn=slow_scan)
        ctx = _DummyContext(camera)
        parent = _DummyParent(self.root, ctx)
        parent.pack()

        t0 = time.monotonic()
        frame = ControlDeviceFrame(parent)
        elapsed = time.monotonic() - t0

        # Construction / initial refresh must return immediately while scan is gated
        self.assertLess(elapsed, 0.5)
        self.assertTrue(frame._scan_in_progress)
        self.assertEqual(str(frame.refresh_btn.cget("state")), "disabled")
        self.assertEqual(str(frame.connect_btn.cget("state")), "disabled")
        self.assertEqual(str(frame.device_combo.cget("state")), "disabled")
        self.assertEqual(list(frame.device_combo.cget("values")), ["Scanning..."])
        self.assertEqual(frame.device_var.get(), "Scanning...")
        self.assertEqual(frame.status_var.get(), "Scanning...")
        self.assertEqual(frame.status_badge.text, "Scanning...")
        self.assertEqual(frame.status_badge.variant, "neutral")

        # Duplicate refresh while scanning must be ignored
        frame._on_refresh()
        frame._on_refresh()

        gate.set()
        done = self._pump_until(lambda: not frame._scan_in_progress)
        self.assertTrue(done)
        frame._scan_thread.join(timeout=1.0)

        self.assertEqual(camera.scan_calls, 1)
        self.assertEqual(ctx.state["devices"], devices)
        self.assertEqual(list(frame.device_combo.cget("values")), ["TC001 Thermal", "Generic Cam"])
        self.assertEqual(frame.device_var.get(), "TC001 Thermal")
        self.assertEqual(str(frame.device_combo.cget("state")), "readonly")
        self.assertEqual(str(frame.connect_btn.cget("state")), "normal")
        self.assertEqual(str(frame.refresh_btn.cget("state")), "normal")
        self.assertEqual(frame.status_var.get(), "Not Connected")
        self.assertEqual(frame.status_badge.text, "Not Connected")
        self.assertIn(("LOG_MESSAGE", "Found 2 device(s)"), ctx.event_bus.events)

    def test_scan_exception_restores_ui_and_logs_error(self):
        def failing_scan():
            raise RuntimeError("USB bus error")

        camera = _FakeCamera(get_devices_fn=failing_scan)
        ctx = _DummyContext(camera)
        parent = _DummyParent(self.root, ctx)
        frame = ControlDeviceFrame(parent)

        done = self._pump_until(lambda: not frame._scan_in_progress)
        self.assertTrue(done)
        frame._scan_thread.join(timeout=1.0)

        self.assertEqual(str(frame.refresh_btn.cget("state")), "normal")
        self.assertEqual(str(frame.connect_btn.cget("state")), "disabled")
        self.assertEqual(str(frame.device_combo.cget("state")), "readonly")
        self.assertEqual(list(frame.device_combo.cget("values")), ["No devices found"])
        self.assertEqual(frame.device_var.get(), "No devices found")
        self.assertEqual(frame.status_var.get(), "Not Connected")
        self.assertEqual(frame.status_badge.text, "Not Connected")
        self.assertIn(("LOG_MESSAGE", "Error refreshing devices: USB bus error"), ctx.event_bus.events)

    def test_destroy_during_inflight_scan_raises_no_tcl_error(self):
        gate = threading.Event()
        errors = []

        def report_callback_exception(exc, val, tb):
            errors.append(val)

        self.root.report_callback_exception = report_callback_exception

        def slow_scan():
            gate.wait(timeout=2.0)
            return ["TC001"]

        camera = _FakeCamera(get_devices_fn=slow_scan)
        ctx = _DummyContext(camera)
        parent = _DummyParent(self.root, ctx)
        frame = ControlDeviceFrame(parent)
        worker = frame._scan_thread

        frame.destroy()
        self.root.update()

        gate.set()
        worker.join(timeout=2.0)
        self.assertFalse(worker.is_alive())
        self.root.update()

        self.assertEqual(errors, [])

    def test_connect_and_disconnect_update_state_and_publish_events(self):
        camera = _FakeCamera(get_devices_fn=lambda: ["TC001"])
        ctx = _DummyContext(camera)
        parent = _DummyParent(self.root, ctx)
        frame = ControlDeviceFrame(parent)

        done = self._pump_until(lambda: not frame._scan_in_progress)
        self.assertTrue(done)
        frame._scan_thread.join(timeout=1.0)

        frame._on_connect()
        self.assertTrue(ctx.state["camera_connected"])
        self.assertEqual(camera.started_indices, [0])
        self.assertEqual(str(frame.refresh_btn.cget("state")), "disabled")
        self.assertEqual(frame.status_badge.text, "Connected")
        self.assertEqual(frame.status_badge.variant, "success")
        self.assertIn(("CAMERA_STATE_CHANGED", True), ctx.event_bus.events)

        # Refresh should be ignored while connected
        calls_before = camera.scan_calls
        frame._on_refresh()
        self.assertEqual(camera.scan_calls, calls_before)

        frame._on_disconnect()
        self.assertFalse(ctx.state["camera_connected"])
        self.assertEqual(camera.stop_calls, 1)
        self.assertEqual(str(frame.refresh_btn.cget("state")), "normal")
        self.assertEqual(frame.status_badge.text, "Not Connected")
        self.assertEqual(frame.status_badge.variant, "neutral")
        self.assertIn(("CAMERA_STATE_CHANGED", False), ctx.event_bus.events)

    def _connected_frame(self, camera):
        ctx = _DummyContext(camera)
        frame = ControlDeviceFrame(_DummyParent(self.root, ctx))
        self.assertTrue(self._pump_until(lambda: not frame._scan_in_progress))
        frame._on_connect()
        return ctx, frame

    def test_badge_follows_the_stream_and_camera_loss_disconnects(self):
        camera = _FakeCamera(get_devices_fn=lambda: ["TC001"])
        camera.status, camera.error = "connecting", None
        ctx, frame = self._connected_frame(camera)
        self.assertEqual(frame.status_badge.text, "Connecting...")

        camera.status = "streaming"
        self.assertTrue(self._pump_until(lambda: frame.status_badge.text == "Connected"))

        camera.status, camera.error = "lost", "The camera was unplugged"
        self.assertTrue(self._pump_until(lambda: frame.status_badge.text == "Camera lost"))
        self.assertEqual(frame.status_badge.variant, "error")
        self.assertFalse(ctx.state["camera_connected"])
        self.assertEqual(camera.stop_calls, 1)
        self.assertEqual(ctx.event_bus.events.count(("CAMERA_STATE_CHANGED", False)), 1)
        self.assertIn(("LOG_MESSAGE", "Camera lost: The camera was unplugged"), ctx.event_bus.events)
        self.assertEqual(frame.connect_btn.cget("text"), "Connect")
        self.assertIsNone(frame._status_poll_id)

    def test_manual_disconnect_stops_following_the_camera(self):
        camera = _FakeCamera(get_devices_fn=lambda: ["TC001"])
        camera.status, camera.error = "streaming", None
        _ctx, frame = self._connected_frame(camera)
        frame._on_disconnect()
        self.assertIsNone(frame._status_poll_id)
        self.assertEqual(frame.status_badge.text, "Not Connected")


if __name__ == "__main__":
    unittest.main()

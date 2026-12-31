import os
import struct
import tempfile
import time
import tkinter as tk
import unittest
import zlib
from unittest.mock import patch

import numpy as np

from src.core.components.recorder import PluginClass as RecorderPlugin
from src.core.components.recorder.player import RecordingPlayer
from src.core.components.recorder.ui import (
    PlaybackOverlay,
    RecorderFrame,
    format_duration,
    format_interval,
)
from src.core.device.platforms.simulator import SimulatorBackend
from src.core.events import EventBus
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


class _FakeCamera:
    def __init__(self, is_connected=False, latest_frame=None):
        self.is_connected = is_connected
        self._latest_frame = latest_frame

    def get_latest_frame(self):
        return self._latest_frame


class _FakeEngine:
    def __init__(self, filepath="/tmp/test.trv", frames_written=12, bytes_written=2048, error=None):
        self.filepath = filepath
        self.is_recording = True
        self.start_time = time.time() - 2.0
        self.frames_written = frames_written
        self.bytes_written = bytes_written
        self.error = error
        self.stop_calls = 0

    def stop_recording(self):
        self.stop_calls += 1
        self.is_recording = False


class _FakeContext:
    def __init__(self, root=None, camera=None):
        self.root = root
        self.state = {
            'devices': [],
            'camera_connected': False,
            'frozen_frame_data': None,
            'infos': {},
        }
        self.event_bus = EventBus()
        self.post = self.event_bus.publish
        self._services = {}
        if camera is not None:
            self._services['camera'] = camera

    def get_service(self, name):
        return self._services.get(name)

    def set_service(self, name, value):
        self._services[name] = value


def _make_frame_bytes(width=16, height=8, raw_temp=19000):
    thermal_h = height // 2
    packed = np.zeros((height, width, 2), dtype=np.uint8)
    th = np.full((thermal_h, width), raw_temp, dtype='<u2')
    packed[thermal_h:, :, :] = th.view(np.uint8).reshape(thermal_h, width, 2)
    return packed.reshape(-1)


def _write_trv(path, frames, width=16, height=8, fps=30.0):
    with open(path, 'wb') as f:
        f.write(struct.pack('<4sIIf', b'TRV1', width, height, fps))
        for i, buf in enumerate(frames):
            compressed = zlib.compress(buf.tobytes(), level=1)
            f.write(struct.pack('<4sdI', b'FRME', float(i) / fps, len(compressed)))
            f.write(compressed)


def _wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


@unittest.skipUnless(_HAS_TK_DISPLAY, "Tk display not available")
class RecorderUITests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        apply_theme(self.root)
        self.camera = _FakeCamera(is_connected=False, latest_frame=None)
        self.ctx = _FakeContext(root=self.root, camera=self.camera)
        self.plugin = RecorderPlugin()
        self.plugin.on_load(self.ctx)
        self.logs = []
        self.playback_stopped_events = 0
        self.ctx.event_bus.subscribe('LOG_MESSAGE', lambda msg: self.logs.append(msg))
        self.ctx.event_bus.subscribe('PLAYBACK_STOPPED', self._on_playback_stopped)
        self.ui = self.plugin.get_ui(self.root, 'left_sidebar')
        self.assertIsInstance(self.ui, RecorderFrame)

    def _on_playback_stopped(self, _data=None):
        self.playback_stopped_events += 1

    def tearDown(self):
        self.plugin.on_unload(self.ctx)
        self.root.destroy()

    def test_devices_present_but_disconnected_keeps_record_hidden(self):
        self.ctx.state['devices'] = ['TC001']
        self.ctx.state['camera_connected'] = False
        self.camera.is_connected = False

        self.ui.refresh_status()
        self.assertEqual(self.ui.btn_record.winfo_manager(), "")
        self.assertEqual(self.ui.lbl_stats.cget("text"), "No camera connected")
        self.assertEqual(self.ui._dot_color, "#CBD5E1")

    def test_initial_state_syncs_immediately_without_timer_delay(self):
        # Built in setUp while camera_connected=False — already hidden before 500ms tick.
        self.assertEqual(self.ui.btn_record.winfo_manager(), "")
        self.assertEqual(self.ui.lbl_stats.cget("text"), "No camera connected")

    def test_waiting_for_stream_then_ready_transitions(self):
        self.ctx.state['camera_connected'] = True
        self.camera.is_connected = True
        self.camera._latest_frame = None

        self.ctx.event_bus.publish('CAMERA_STATE_CHANGED', True)
        self.assertEqual(self.ui.btn_record.winfo_manager(), "")
        self.assertEqual(self.ui.lbl_stats.cget("text"), "Waiting for stream...")
        self.assertEqual(self.ui._dot_color, "#F59E0B")

        # Once a live frame arrives, button appears and status becomes Ready.
        self.camera._latest_frame = {'width': 256, 'height': 384}
        self.ui.refresh_status()
        self.assertNotEqual(self.ui.btn_record.winfo_manager(), "")
        self.assertEqual(self.ui.lbl_stats.cget("text"), "Ready")
        self.assertEqual(self.ui._dot_color, "#16A34A")

        # If backend reports disconnected even while state flag is True, hide button.
        self.camera.is_connected = False
        self.ui.refresh_status()
        self.assertEqual(self.ui.btn_record.winfo_manager(), "")
        self.assertEqual(self.ui.lbl_stats.cget("text"), "No camera connected")

    def test_disconnect_during_recording_stops_engine_and_resets_ui(self):
        self.ctx.state['camera_connected'] = True
        self.camera.is_connected = True
        self.camera._latest_frame = {'width': 256, 'height': 384}
        self.ui.refresh_status()

        engine = _FakeEngine(filepath="/tmp/sample.trv", frames_written=42)
        self.plugin.engine = engine
        self.ui.refresh_status()
        self.assertEqual(self.ui.btn_record.cget("text").strip(), "Stop Recording")
        self.assertTrue(self.ui._btn_is_recording)

        self.ctx.state['camera_connected'] = False
        self.camera.is_connected = False
        self.camera._latest_frame = None
        self.ctx.event_bus.publish('CAMERA_STATE_CHANGED', False)

        self.assertEqual(engine.stop_calls, 1)
        self.assertIsNone(self.plugin.engine)
        self.assertEqual(self.ui.btn_record.winfo_manager(), "")
        self.assertEqual(self.ui.lbl_stats.cget("text"), "No camera connected")
        self.assertEqual(self.ui.btn_record.cget("text").strip(), "Start Recording")
        self.assertFalse(self.ui._btn_is_recording)
        self.assertTrue(any("sample.trv" in msg and "42 frames" in msg for msg in self.logs))

    def test_stop_playback_request_stops_active_playback(self):
        canvas = tk.Canvas(self.root, width=320, height=240)
        canvas.pack()
        self.root.update_idletasks()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "play.trv")
            _write_trv(path, [_make_frame_bytes(raw_temp=19000 + i * 50) for i in range(20)], fps=60.0)

            player = RecordingPlayer(path, self.ctx)
            self.plugin.player = player
            player.start()
            self.assertTrue(_wait_until(lambda: self.ctx.state.get('frozen_frame_data') is not None))

            overlay = PlaybackOverlay(controller=self.plugin)
            self.plugin.overlay = overlay
            overlay.show(canvas)
            self.assertTrue(overlay.visible)

            self.ui.btn_play.config(state=tk.DISABLED)
            self.ui.btn_stop_play.config(state=tk.NORMAL)

            self.ctx.event_bus.publish('STOP_PLAYBACK_REQUEST')

            self.assertIsNone(self.plugin.player)
            self.assertFalse(player.is_alive())
            self.assertFalse(overlay.visible)
            self.assertIsNone(self.ctx.state.get('frozen_frame_data'))
            self.assertEqual(str(self.ui.btn_play.cget("state")), "normal")
            self.assertEqual(str(self.ui.btn_stop_play.cget("state")), "disabled")
            self.assertEqual(self.playback_stopped_events, 1)
            self.assertIn("Stopped playback.", self.logs)

    def test_stop_playback_request_when_idle_is_noop(self):
        snapshot = {'frame': np.zeros((4,), dtype=np.uint8)}
        self.ctx.state['frozen_frame_data'] = snapshot

        self.ctx.event_bus.publish('STOP_PLAYBACK_REQUEST')

        self.assertIs(self.ctx.state['frozen_frame_data'], snapshot)
        self.assertEqual(self.playback_stopped_events, 0)
        self.assertEqual(self.logs, [])

    def test_cleanup_and_on_unload_unsubscribe_cleanly(self):
        self.assertIn(
            self.plugin._on_stop_playback_request,
            self.ctx.event_bus._listeners.get('STOP_PLAYBACK_REQUEST', []),
        )
        self.assertIn(
            self.plugin._on_camera_state_changed,
            self.ctx.event_bus._listeners.get('CAMERA_STATE_CHANGED', []),
        )
        self.assertIn(
            self.ui._on_camera_state_changed,
            self.ctx.event_bus._listeners.get('CAMERA_STATE_CHANGED', []),
        )

        self.plugin.on_unload(self.ctx)

        self.assertEqual([cb for cbs in self.ctx.event_bus._listeners.values() for cb in cbs
                          if getattr(cb, '__self__', None) is self.plugin], [])
        self.assertNotIn(
            self.plugin._on_stop_playback_request,
            self.ctx.event_bus._listeners.get('STOP_PLAYBACK_REQUEST', []),
        )
        self.assertNotIn(
            self.plugin._on_camera_state_changed,
            self.ctx.event_bus._listeners.get('CAMERA_STATE_CHANGED', []),
        )
        self.assertNotIn(
            self.ui._on_camera_state_changed,
            self.ctx.event_bus._listeners.get('CAMERA_STATE_CHANGED', []),
        )
        self.assertIsNone(self.ui._stats_after_id)

    def _start_recording(self, camera, path):
        self.ctx.set_service('camera', camera)
        camera.start(0)
        self.addCleanup(camera.stop)
        self.assertTrue(_wait_until(lambda: camera.get_latest_frame() is not None))
        with patch('src.core.components.recorder.filedialog.asksaveasfilename', return_value=path):
            self.plugin.toggle_recording()

    def test_every_camera_frame_is_recorded_once_while_the_ui_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "full.trv")
            camera, sent = SimulatorBackend(), []
            self._start_recording(camera, path)
            camera.add_frame_listener(lambda frame: sent.append(frame['timestamp']))
            time.sleep(1.0)  # the main thread does nothing: no UI loop, no FRAME_READY
            camera.stop()
            self.plugin.toggle_recording()

            recorded = RecordingPlayer(path, self.ctx).frame_timestamps
            self.assertGreater(len(sent), 15)
            self.assertEqual(len(recorded), len(set(recorded)))
            self.assertEqual(recorded[-len(sent):], sent)
            self.assertLessEqual(len(recorded) - len(sent), 1)
            self.assertTrue(any("full.trv" in m and "dropped" not in m for m in self.logs))
            self.assertEqual(camera._listeners[:-1], [])

    def test_write_error_ends_the_recording_and_tells_the_menu(self):
        states = []
        self.ctx.event_bus.subscribe('RECORDING_STATE_CHANGED', states.append)
        posted = []
        self.ctx.post = lambda name, data=None: posted.append((name, data))
        with tempfile.TemporaryDirectory() as tmpdir:
            self._start_recording(SimulatorBackend(), os.path.join(tmpdir, "missing", "x.trv"))
            self.assertTrue(_wait_until(lambda: posted))
        self.ctx.event_bus.publish(*posted[0])
        self.assertIsNone(self.plugin.engine)
        self.assertEqual(states, [True, False])
        self.assertTrue(any(m.startswith("Recording failed") for m in self.logs))

    def test_camera_lost_while_the_file_dialog_is_open(self):
        camera = SimulatorBackend()

        def dialog(**_kwargs):
            camera.stop()
            return "/tmp/never-created.trv"

        self.ctx.set_service('camera', camera)
        camera.start(0)
        self.assertTrue(_wait_until(lambda: camera.get_latest_frame() is not None))
        with patch('src.core.components.recorder.filedialog.asksaveasfilename', dialog):
            self.plugin.toggle_recording()
        self.assertIsNone(self.plugin.engine)
        self.assertFalse(os.path.exists("/tmp/never-created.trv"))


    # -- timelapse ---------------------------------------------------------
    def _type_interval(self, text):
        self.ui.interval_spin.delete(0, tk.END)
        self.ui.interval_spin.insert(0, text)

    def _select_unit(self, unit):
        self.ui.unit_var.set(unit)
        self.ui.unit_combo.event_generate("<<ComboboxSelected>>")
        self.root.update()

    def test_timelapse_is_off_by_default_and_reveals_its_interval(self):
        self.assertFalse(self.plugin.timelapse_enabled)
        self.assertEqual(self.ui.interval_row.winfo_manager(), "")
        self.ui.chk_timelapse.invoke()
        self.assertTrue(self.plugin.timelapse_enabled)
        self.assertEqual(self.ui.interval_row.winfo_manager(), "pack")
        self.assertEqual((self.ui.interval_var.get(), self.ui.unit_var.get()), ("10", "seconds"))
        self.ui.chk_timelapse.invoke()
        self.assertFalse(self.plugin.timelapse_enabled)
        self.assertEqual(self.ui.interval_row.winfo_manager(), "")

    def test_interval_value_and_unit(self):
        self._type_interval("45")
        self.assertEqual(self.plugin.timelapse_interval_s, 45)
        self._select_unit("minutes")
        self.assertEqual(self.plugin.timelapse_interval_s, 45 * 60)
        self._select_unit("hours")  # 45 h is over the limit
        self.assertEqual(self.plugin.timelapse_interval_s, 24 * 3600)
        self.assertEqual(self.ui.interval_var.get(), "24")

    def test_invalid_interval_goes_back_to_the_last_valid_one(self):
        self._type_interval("45")
        for text in ("", "abc", "0", "-3", "1.5", "86401"):
            self.ui._show_interval()
            self.ui.interval_var.set(text)
            self.assertEqual(self.plugin.timelapse_interval_s, 45, text)
            self.ui._show_interval()  # Return or focus loss
            self.assertEqual(self.ui.interval_var.get(), "45")

    def test_timelapse_recording_from_the_menu_shortcut(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "lapse.trv")
            self.ui.chk_timelapse.invoke()
            self._type_interval("45")
            camera = SimulatorBackend()
            self.ctx.set_service('camera', camera)
            camera.start(0)
            self.addCleanup(camera.stop)
            self.assertTrue(_wait_until(lambda: camera.get_latest_frame() is not None))
            with patch('src.core.components.recorder.filedialog.asksaveasfilename',
                       return_value=path) as dialog:
                self.ctx.event_bus.publish('TOGGLE_RECORDING_REQUEST')
            self.assertTrue(dialog.call_args.kwargs['initialfile'].startswith("tc001_timelapse_"))
            self.assertEqual(self.plugin.engine.interval, 45)
            self.assertIn("Started timelapse to: lapse.trv (one frame every 45 s)", self.logs)

            self.assertTrue(_wait_until(lambda: self.plugin.engine.frames_written == 1))
            self.ui.refresh_status()
            self.assertRegex(self.ui.lbl_stats.cget("text"), r"1 frames \| .* MB\nNext frame in 4[45]s$")
            for widget in (self.ui.chk_timelapse, self.ui.interval_spin, self.ui.unit_combo):
                self.assertEqual(str(widget.cget("state")), "disabled")

            self.ctx.state['frozen_frame_data'] = {'frame': None}
            self.ui.refresh_status()
            self.assertTrue(self.ui.lbl_stats.cget("text").endswith("\nPaused: the view is frozen"))
            self.ctx.state['frozen_frame_data'] = None

            self.plugin.toggle_recording()
            self.ui.refresh_status()
            self.assertEqual(str(self.ui.chk_timelapse.cget("state")), "normal")
            self.assertEqual(str(self.ui.interval_spin.cget("state")), "normal")
            self.assertEqual(str(self.ui.unit_combo.cget("state")), "readonly")

    def test_durations_and_intervals_as_text(self):
        self.assertEqual([format_duration(s) for s in (0, 59.9, 75, 3725)], ["0s", "59s", "1:15", "1:02:05"])
        self.assertEqual([format_interval(s) for s in (45, 60, 90, 7200)], ["45 s", "1 min", "90 s", "2 h"])

    def _play(self, tmpdir, timestamps):
        path = os.path.join(tmpdir, "play.trv")
        payload = zlib.compress(_make_frame_bytes().tobytes())
        with open(path, 'wb') as f:
            f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 25.0))
            for ts in timestamps:
                f.write(struct.pack('<4sdI', b'FRME', ts, len(payload)) + payload)
        self.ctx.set_service('renderer_canvas', tk.Canvas(self.root, width=320, height=240))
        self.plugin.play_file(path)
        self.plugin.player.toggle_pause()
        return self.plugin.overlay

    def test_overlay_speed_and_capture_time_for_a_timelapse(self):
        start = time.mktime((2026, 12, 30, 14, 5, 0, 0, 0, -1))
        with tempfile.TemporaryDirectory() as tmpdir:
            overlay = self._play(tmpdir, [start, start + 60, 1e300, start + 180, start + 240])
            self.assertEqual(overlay.lbl_speed.cget("text"), "10 fps")
            speeds = []
            for _ in range(3):
                overlay._cycle_speed()
                speeds.append((overlay.lbl_speed.cget("text"), self.plugin.player.playback_fps))
            self.assertEqual(speeds, [("25 fps", 25), ("5 fps", 5), ("10 fps", 10)])

            overlay._show_capture_time(self.plugin.player, 1)
            self.assertEqual(overlay.lbl_capture_time.cget("text"), "2026-12-30 14:06:00")
            overlay._show_capture_time(self.plugin.player, 2)  # damaged timestamp
            self.assertEqual(overlay.lbl_capture_time.cget("text"), "")
            self.plugin.stop_playback()

    def test_overlay_of_a_normal_recording_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            overlay = self._play(tmpdir, [0.0, 0.04, 0.08])
            self.assertIsNone(overlay.lbl_speed)
            self.assertIsNone(overlay.lbl_capture_time)
            self.plugin.stop_playback()


if __name__ == "__main__":
    unittest.main()

"""Unit tests for SnapshotFrame button state, playback coordination, and cleanup."""

from __future__ import annotations

import os
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import numpy as np

from src.core.components.snapshot import SnapshotFrame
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


def _make_frame(fill_value: int, width: int = 8, height: int = 12, source: str | None = None) -> dict:
    stride = width * 2
    buf = np.full(height * stride, fill_value, dtype=np.uint8)
    data = {
        "frame": buf,
        "width": width,
        "height": height,
        "stride": stride,
        "timestamp": 1.0,
    }
    if source is not None:
        data["source"] = source
    return data


class _FakeCamera:
    def __init__(self, frame: dict | None = None, is_connected: bool = False):
        self._frame = frame
        self.is_connected = is_connected

    def get_latest_frame(self):
        return self._frame


class _TrackingState(dict):
    def __init__(self, *args, on_set=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._on_set = on_set

    def __setitem__(self, key, value):
        if self._on_set is not None:
            self._on_set(key, value)
        super().__setitem__(key, value)


class _MiniContext:
    def __init__(self, camera=None, state=None):
        self.event_bus = EventBus()
        self.post = self.event_bus.publish
        self.state = state if state is not None else {"params": {}}
        self._services = {}
        if camera is not None:
            self._services["camera"] = camera

    def get_service(self, name: str):
        return self._services.get(name)

    def register_service(self, name: str, service):
        self._services[name] = service


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestSnapshotUI(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        apply_theme(self.root)
        self.ctx = _MiniContext()
        self.panel = SnapshotFrame(self.root, self.ctx)
        self.panel.pack()
        self.root.update_idletasks()

    def tearDown(self):
        if self.panel is not None:
            self.panel.cleanup()
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def _btn_state(self, btn) -> str:
        return str(btn.cget("state"))

    def test_btn_snap_starts_disabled(self):
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.DISABLED)
        self.assertEqual(self._btn_state(self.panel.btn_resume), tk.DISABLED)
        self.assertIsNone(self.panel.last_frame_data)

    def test_valid_live_frame_ready_enables_snap_and_stores_frame(self):
        # Invalid frames are ignored
        self.ctx.event_bus.publish("FRAME_READY", None)
        self.ctx.event_bus.publish("FRAME_READY", {"frame": None, "width": 8, "height": 12, "stride": 16})
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.DISABLED)
        self.assertIsNone(self.panel.last_frame_data)

        frame = _make_frame(42)
        self.ctx.event_bus.publish("FRAME_READY", frame)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.NORMAL)
        self.assertIs(self.panel.last_frame_data, frame)

    def test_camera_state_changed_false_behavior(self):
        live_frame = _make_frame(10)
        self.ctx.event_bus.publish("FRAME_READY", live_frame)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.NORMAL)

        # Without a frozen frame: clears last_frame_data and disables btn_snap
        self.ctx.event_bus.publish("CAMERA_STATE_CHANGED", False)
        self.assertIsNone(self.panel.last_frame_data)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.DISABLED)

        # With a frozen snapshot: keeps btn_snap enabled and preserves frame
        snap = _make_frame(20)
        self.ctx.state["frozen_frame_data"] = snap
        self.ctx.event_bus.publish("FRAME_READY", snap)
        self.ctx.event_bus.publish("CAMERA_STATE_CHANGED", False)
        self.assertIs(self.panel.last_frame_data, snap)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.NORMAL)

        # With a playback frame: keeps btn_snap enabled and preserves frame
        pb = _make_frame(30, source="playback")
        self.ctx.state["frozen_frame_data"] = pb
        self.ctx.event_bus.publish("FRAME_READY", pb)
        self.ctx.event_bus.publish("CAMERA_STATE_CHANGED", False)
        self.assertIs(self.panel.last_frame_data, pb)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.NORMAL)

    def test_playback_frame_updates_snap_disables_resume_and_saves_exact_frame(self):
        # Simulate prior loaded snapshot enabling Resume Live
        self.panel.btn_resume.config(state=tk.NORMAL)
        self.assertEqual(self._btn_state(self.panel.btn_resume), tk.NORMAL)

        pb_frame = _make_frame(77, source="playback")
        self.ctx.state["frozen_frame_data"] = pb_frame
        self.ctx.event_bus.publish("FRAME_READY", pb_frame)

        self.assertIs(self.panel.last_frame_data, pb_frame)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.NORMAL)
        self.assertEqual(self._btn_state(self.panel.btn_resume), tk.DISABLED)

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "playback_snap.npz")
            with patch("src.core.components.snapshot.filedialog.asksaveasfilename", return_value=out_path):
                self.panel._take_snapshot()

            self.assertTrue(os.path.exists(out_path))
            with np.load(out_path) as saved:
                np.testing.assert_array_equal(saved["frame"], pb_frame["frame"])
                self.assertEqual(int(saved["width"]), pb_frame["width"])
                self.assertEqual(int(saved["height"]), pb_frame["height"])
                self.assertEqual(int(saved["stride"]), pb_frame["stride"])

    def _save_to(self, path, frame, during_dialog=None):
        self.ctx.event_bus.publish("FRAME_READY", frame)

        def _dialog(**_kwargs):
            if during_dialog is not None:
                self.ctx.event_bus.publish("FRAME_READY", during_dialog)
            return path

        with patch("src.core.components.snapshot.filedialog.asksaveasfilename", side_effect=_dialog):
            self.panel._take_snapshot()

    def test_snapshot_saves_clicked_frame_not_one_arriving_during_dialog(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "clicked.npz")
            self._save_to(path, _make_frame(1), during_dialog=_make_frame(2))
            with np.load(path) as saved:
                np.testing.assert_array_equal(saved["frame"], _make_frame(1)["frame"])

    def test_snapshot_timestamp_round_trip(self):
        playback = _make_frame(3, source="playback")
        playback["recorded_timestamp"] = 1234.5
        with tempfile.TemporaryDirectory() as tmpdir:
            for frame, expected in ((_make_frame(3), 1.0), (playback, 1234.5)):
                path = os.path.join(tmpdir, "t.npz")
                self._save_to(path, frame)
                with np.load(path) as saved:
                    self.assertEqual(float(saved["timestamp"]), expected)
                self.panel._load_npz(path)
                loaded = self.ctx.state["frozen_frame_data"]
                self.assertEqual(loaded["recorded_timestamp"], expected)
                self.assertGreater(loaded["timestamp"], 1_000_000)

    def test_load_npz_without_timestamp(self):
        frame = _make_frame(4)
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "old.npz")
            np.savez_compressed(path, frame=frame["frame"], width=8, height=12, stride=16)
            self.panel._load_npz(path)
        self.assertNotIn("recorded_timestamp", self.ctx.state["frozen_frame_data"])

    def test_load_npz_rejects_wrong_frame_size(self):
        messages: list[str] = []
        self.ctx.event_bus.subscribe("LOG_MESSAGE", messages.append)
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "bad.npz")
            np.savez_compressed(path, frame=np.zeros(10, dtype=np.uint8), width=8, height=12, stride=16)
            self.panel._load_npz(path)
        self.assertIsNone(self.ctx.state.get("frozen_frame_data"))
        self.assertEqual(len(messages), 1)
        self.assertIn("expected 192", messages[0])

    def test_load_npz_and_csv_stop_playback_before_setting_frozen_frame(self):
        events: list[str] = []

        def on_state_set(key, _value):
            if key == "frozen_frame_data":
                events.append("SET_FROZEN")

        tracking_state = _TrackingState({"params": {}}, on_set=on_state_set)
        self.ctx.state = tracking_state
        self.ctx.event_bus.subscribe("STOP_PLAYBACK_REQUEST", lambda _d=None: events.append("STOP_PLAYBACK"))

        sample_frame = _make_frame(55)
        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. NPZ load ordering
            npz_path = os.path.join(tmpdir, "sample.npz")
            np.savez_compressed(
                npz_path,
                frame=sample_frame["frame"],
                width=sample_frame["width"],
                height=sample_frame["height"],
                stride=sample_frame["stride"],
            )
            events.clear()
            self.panel._load_npz(npz_path)

            self.assertEqual(events, ["STOP_PLAYBACK", "SET_FROZEN"])
            self.assertNotIn("source", self.ctx.state["frozen_frame_data"])
            self.assertIs(self.panel.last_frame_data, self.ctx.state["frozen_frame_data"])
            self.assertEqual(self._btn_state(self.panel.btn_resume), tk.NORMAL)
            self.assertEqual(self._btn_state(self.panel.btn_snap), tk.NORMAL)

            # 2. CSV load ordering
            csv_path = os.path.join(tmpdir, "sample.csv")
            with open(csv_path, "w", encoding="utf-8") as fh:
                fh.write("20.0,21.5\n22.0,23.5\n")
            events.clear()
            self.panel._load_csv(csv_path)

            self.assertEqual(events, ["STOP_PLAYBACK", "SET_FROZEN"])
            self.assertEqual(self.ctx.state["frozen_frame_data"]["source"], "import")
            self.assertIs(self.panel.last_frame_data, self.ctx.state["frozen_frame_data"])
            self.assertEqual(self._btn_state(self.panel.btn_resume), tk.NORMAL)
            self.assertEqual(self._btn_state(self.panel.btn_snap), tk.NORMAL)

    def test_renderer_calibrates_snapshots_and_playback_but_not_imports(self):
        from src.core.components.renderer import ThermalViewFrame

        view = ThermalViewFrame(self.root, self.ctx)
        imported = self.panel._create_raw_buffer(np.full((6, 8), 30.0))
        for frame, expected in (
            (imported, False),
            (_make_frame(1), True),
            (_make_frame(1, source="playback"), True),
        ):
            view._last_render_state = None
            with patch("src.core.components.renderer.process_thermal_frame",
                       return_value=(None, {}, {})) as process:
                view.on_frame_ready(frame)
            self.assertIs(process.call_args.kwargs["apply_calibration"], expected)

    def test_playback_stopped_with_and_without_live_camera(self):
        # No live camera -> clears frame and disables btn_snap
        pb_frame = _make_frame(88, source="playback")
        self.ctx.state["frozen_frame_data"] = pb_frame
        self.ctx.event_bus.publish("FRAME_READY", pb_frame)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.NORMAL)

        self.ctx.state["frozen_frame_data"] = None
        self.ctx.state["camera_connected"] = False
        self.ctx.event_bus.publish("PLAYBACK_STOPPED")
        self.assertIsNone(self.panel.last_frame_data)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.DISABLED)

        # Connected live camera with valid frame -> restores live frame and enables btn_snap
        live_frame = _make_frame(99)
        self.ctx._services["camera"] = _FakeCamera(frame=live_frame, is_connected=True)
        self.ctx.state["camera_connected"] = True
        self.ctx.event_bus.publish("PLAYBACK_STOPPED")
        self.assertIs(self.panel.last_frame_data, live_frame)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.NORMAL)

    def test_resume_live_without_camera_disables_snap_and_resume(self):
        snap = _make_frame(33)
        self.ctx.state["frozen_frame_data"] = snap
        self.panel.last_frame_data = snap
        self.panel.btn_resume.config(state=tk.NORMAL)
        self.panel.btn_snap.config(state=tk.NORMAL)

        stop_calls: list = []
        self.ctx.event_bus.subscribe("STOP_PLAYBACK_REQUEST", lambda _d=None: stop_calls.append(True))

        self.ctx.state["camera_connected"] = False
        self.panel._resume_live()

        self.assertIsNone(self.ctx.state["frozen_frame_data"])
        self.assertIsNone(self.panel.last_frame_data)
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.DISABLED)
        self.assertEqual(self._btn_state(self.panel.btn_resume), tk.DISABLED)
        self.assertEqual(stop_calls, [])

        # Resuming while frozen_frame_data is playback also publishes STOP_PLAYBACK_REQUEST
        self.ctx.state["frozen_frame_data"] = _make_frame(44, source="playback")
        self.panel.btn_snap.config(state=tk.NORMAL)
        self.panel._resume_live()
        self.assertEqual(stop_calls, [True])
        self.assertIsNone(self.ctx.state["frozen_frame_data"])
        self.assertEqual(self._btn_state(self.panel.btn_snap), tk.DISABLED)
        self.assertEqual(self._btn_state(self.panel.btn_resume), tk.DISABLED)

    def test_cleanup_unsubscribes_all_listeners(self):
        expected_events = (
            "FRAME_READY",
            "LOAD_SNAPSHOT_REQUEST",
            "SAVE_SNAPSHOT_REQUEST",
            "SAVE_PNG_REQUEST",
            "CAMERA_STATE_CHANGED",
            "PLAYBACK_STOPPED",
        )
        for ev in expected_events:
            self.assertGreater(len(self.ctx.event_bus._listeners.get(ev, [])), 0, f"Expected listener for {ev}")

        self.panel.cleanup()

        for ev in expected_events:
            self.assertEqual(self.ctx.event_bus._listeners.get(ev, []), [], f"Listener leaked for {ev}")


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestSnapshotRecorderIntegration(unittest.TestCase):
    def test_load_snapshot_stops_active_playback_and_allows_snapping_paused_frame(self):
        import struct
        import time
        import zlib

        from src.core.components.recorder import PluginClass as RecorderPlugin
        from src.core.components.recorder.player import RecordingPlayer

        def _make_trv_frame(raw_temp: int, width: int = 8, height: int = 12) -> np.ndarray:
            thermal_h = height // 2
            packed = np.zeros((height, width, 2), dtype=np.uint8)
            th = np.full((thermal_h, width), raw_temp, dtype="<u2")
            packed[thermal_h:, :, :] = th.view(np.uint8).reshape(thermal_h, width, 2)
            return packed.reshape(-1)

        def _write_trv(path: str, frames: list[np.ndarray], width: int = 8, height: int = 12, fps: float = 30.0) -> None:
            with open(path, "wb") as fh:
                fh.write(struct.pack("<4sIIf", b"TRV1", width, height, fps))
                for i, buf in enumerate(frames):
                    comp = zlib.compress(buf.tobytes(), level=1)
                    fh.write(struct.pack("<4sdI", b"FRME", float(i) * (1.0 / fps), len(comp)))
                    fh.write(comp)

        def _wait_until(pred, timeout: float = 2.0) -> bool:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if pred():
                    return True
                time.sleep(0.01)
            return False

        root = tk.Tk()
        root.withdraw()
        apply_theme(root)
        ctx = _MiniContext()
        ctx.root = root

        recorder = RecorderPlugin()
        recorder.on_load(ctx)
        snap_panel = SnapshotFrame(root, ctx)
        snap_panel.pack()
        root.update_idletasks()

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                trv_path = os.path.join(tmpdir, "loop.trv")
                pb_frames = [_make_trv_frame(19000 + i * 100) for i in range(40)]
                _write_trv(trv_path, pb_frames, fps=60.0)

                player = RecordingPlayer(trv_path, ctx)
                recorder.player = player
                player.start()
                self.assertTrue(_wait_until(lambda: ctx.state.get("frozen_frame_data") is not None))

                # 1. Pause playback and snapshot the paused playback frame
                player.is_paused = True
                paused_frame = ctx.state["frozen_frame_data"]
                ctx.event_bus.publish("FRAME_READY", paused_frame)
                self.assertEqual(str(snap_panel.btn_snap.cget("state")), tk.NORMAL)

                out_snap = os.path.join(tmpdir, "from_paused.npz")
                with patch("src.core.components.snapshot.filedialog.asksaveasfilename", return_value=out_snap):
                    snap_panel._take_snapshot()
                with np.load(out_snap) as saved:
                    np.testing.assert_array_equal(saved["frame"], paused_frame["frame"])

                # 2. Resume playback, then load an .npz snapshot: player must stop & not overwrite
                player.toggle_pause()
                loaded_frame = _make_frame(21)
                npz_path = os.path.join(tmpdir, "override.npz")
                np.savez_compressed(
                    npz_path,
                    frame=loaded_frame["frame"],
                    width=loaded_frame["width"],
                    height=loaded_frame["height"],
                    stride=loaded_frame["stride"],
                )

                snap_panel._load_npz(npz_path)

                self.assertIsNone(recorder.player)
                self.assertFalse(player.is_alive())
                time.sleep(0.08)
                frozen = ctx.state.get("frozen_frame_data")
                self.assertIsNotNone(frozen)
                self.assertNotIn("source", frozen)
                np.testing.assert_array_equal(frozen["frame"], loaded_frame["frame"])
        finally:
            snap_panel.cleanup()
            recorder.on_unload(ctx)
            if root.winfo_exists():
                root.destroy()


if __name__ == "__main__":
    unittest.main()

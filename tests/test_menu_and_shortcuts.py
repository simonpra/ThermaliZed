"""Unit tests for ApplicationMenu, global keyboard shortcuts, and request wiring."""

from __future__ import annotations

import os
import tempfile
import tkinter as tk
from tkinter import ttk
import types
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from src.core.components.calibration import PluginClass as CalibrationPlugin
from src.core.components.recorder import PluginClass as RecorderPlugin
from src.core.components.snapshot import SnapshotFrame
from src.core.events import EventBus
from src.gui.menu import ApplicationMenu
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
    def __init__(self, is_connected: bool = True, latest_frame: dict | None = None):
        self.is_connected = is_connected
        self._latest_frame = latest_frame

    def get_latest_frame(self):
        return self._latest_frame

    def add_frame_listener(self, callback):
        pass


class _FakeEngine:
    def __init__(self, filepath: str = "/tmp/rec.trv", is_recording: bool = True):
        self.filepath = filepath
        self.is_recording = is_recording
        self.frames_written = 5
        self.bytes_written = 1024
        self.error = None
        self.start_calls = 0
        self.stop_calls = 0

    def start_recording(self):
        self.start_calls += 1
        self.is_recording = True

    def enqueue_frame(self, _frame):
        pass

    def stop_recording(self):
        self.stop_calls += 1
        self.is_recording = False


class _FakeContext:
    def __init__(self, root=None, camera=None):
        self.root = root
        self.event_bus = EventBus()
        self.post = self.event_bus.publish
        self.state = {
            "params": {},
            "infos": {"fps": 30.0},
            "camera_connected": False,
            "frozen_frame_data": None,
            "canvas_interaction_owner": None,
        }
        self._services = {}
        if camera is not None:
            self._services["camera"] = camera

    def register_service(self, name: str, service):
        self._services[name] = service

    def get_service(self, name: str):
        return self._services.get(name)


def _make_root_with_context() -> tuple[tk.Tk, _FakeContext]:
    root = tk.Tk()
    root.withdraw()
    apply_theme(root)
    ctx = _FakeContext(root=root)
    root.context = ctx
    root.version = "test"
    return root, ctx


def _file_menu_labels(menu: ApplicationMenu) -> list[str | None]:
    end = menu.file_menu.index("end")
    if end is None:
        return []
    labels = []
    for i in range(end + 1):
        entry_type = menu.file_menu.type(i)
        if entry_type == "separator":
            labels.append(None)
        else:
            labels.append(menu.file_menu.entrycget(i, "label"))
    return labels


@unittest.skipUnless(_HAS_TK_DISPLAY, "Tk display not available")
class TestApplicationMenuAndShortcuts(unittest.TestCase):
    def setUp(self):
        self.root, self.ctx = _make_root_with_context()
        self.menu = None

    def tearDown(self):
        if self.menu is not None:
            self.menu.cleanup()
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def test_file_menu_items_and_recording_label_toggle(self):
        with patch("src.gui.menu.sys.platform", "linux"):
            self.menu = ApplicationMenu(self.root)

        self.assertEqual(
            _file_menu_labels(self.menu),
            [
                "Load Snapshot...",
                "Save Snapshot...",
                "Save as PNG...",
                None,
                "Load Recording...",
                "Start Recording",
                None,
                "Exit",
            ],
        )
        self.assertEqual(self.menu.help_menu.entrycget(0, "label"), "About")
        self.assertEqual(self.menu.file_menu.entrycget(4, "accelerator"), "Ctrl+Shift+O")
        self.assertEqual(self.menu.file_menu.entrycget(5, "accelerator"), "Ctrl+R")

        self.ctx.event_bus.publish("RECORDING_STATE_CHANGED", True)
        self.assertEqual(
            self.menu.file_menu.entrycget(self.menu._record_menu_index, "label"),
            "Stop Recording",
        )

        self.ctx.event_bus.publish("RECORDING_STATE_CHANGED", False)
        self.assertEqual(
            self.menu.file_menu.entrycget(self.menu._record_menu_index, "label"),
            "Start Recording",
        )

        # Verify request publishers on menu actions
        events = []
        self.ctx.event_bus.subscribe("LOAD_RECORDING_REQUEST", lambda _d=None: events.append("LOAD_REC"))
        self.ctx.event_bus.subscribe("TOGGLE_RECORDING_REQUEST", lambda _d=None: events.append("TOGGLE_REC"))
        self.menu._load_recording()
        self.menu._toggle_recording()
        self.assertEqual(events, ["LOAD_REC", "TOGGLE_REC"])

        # Cleanup unsubscribes and clears bindings
        listeners = self.ctx.event_bus._listeners.get("RECORDING_STATE_CHANGED", [])
        self.assertIn(self.menu._on_recording_state_changed, listeners)
        self.assertGreater(len(self.menu._bind_ids), 0)

        self.menu.cleanup()

        self.assertNotIn(
            self.menu._on_recording_state_changed,
            self.ctx.event_bus._listeners.get("RECORDING_STATE_CHANGED", []),
        )
        self.assertEqual(self.menu._bind_ids, [])

    def test_macos_menu_structure(self):
        with patch("src.gui.menu.sys.platform", "darwin"):
            self.menu = ApplicationMenu(self.root)

        self.assertEqual(
            _file_menu_labels(self.menu),
            [
                "Load Snapshot...",
                "Save Snapshot...",
                "Save as PNG...",
                None,
                "Load Recording...",
                "Start Recording",
            ],
        )
        self.assertEqual(self.menu.help_menu.entrycget(0, "label"), "About ThermaliZed")
        self.assertEqual(self.menu.file_menu.entrycget(0, "accelerator"), "Cmd+O")
        self.assertEqual(self.menu.file_menu.entrycget(4, "accelerator"), "Cmd+Shift+O")
        self.assertEqual(self.menu.file_menu.entrycget(5, "accelerator"), "Cmd+R")

    def test_escape_priority_calibration_then_snapshot_then_playback_then_noop(self):
        self.menu = ApplicationMenu(self.root)

        events: list[str] = []
        self.ctx.event_bus.subscribe(
            "EXIT_CALIBRATION_MODE_REQUEST", lambda _d=None: events.append("EXIT_CAL")
        )
        self.ctx.event_bus.subscribe(
            "RESUME_LIVE_REQUEST", lambda _d=None: events.append("RESUME_LIVE")
        )
        self.ctx.event_bus.subscribe(
            "STOP_PLAYBACK_REQUEST", lambda _d=None: events.append("STOP_PLAYBACK")
        )

        # Mount real calibration & snapshot components to verify end-to-end state updates
        cal_plugin = CalibrationPlugin()
        with patch.object(cal_plugin.profile, "auto_load_default", return_value=None):
            cal_plugin.on_load(self.ctx)
        cal_ui = cal_plugin.get_ui(self.root, "left_sidebar")
        snap_ui = SnapshotFrame(self.root, self.ctx)

        try:
            # Enter calibration mode while a snapshot is frozen
            snapshot = {"frame": np.zeros((16,), dtype=np.uint8), "width": 4, "height": 4, "stride": 8}
            self.ctx.state["frozen_frame_data"] = snapshot
            snap_ui.btn_resume.config(state=tk.NORMAL)
            cal_ui.set_canvas_edit_state(True)
            self.assertEqual(self.ctx.state["canvas_interaction_owner"], "calibration")
            self.assertEqual(cal_ui.btn_canvas_edit.cget("text"), "Done Calibrating")

            # First Escape exits calibration only; snapshot stays frozen
            res1 = self.menu._on_escape()
            self.assertEqual(res1, "break")
            self.assertEqual(events, ["EXIT_CAL"])
            self.assertIsNone(self.ctx.state["canvas_interaction_owner"])
            self.assertEqual(cal_ui.btn_canvas_edit.cget("text"), "Calibrate on Canvas")
            self.assertIs(self.ctx.state["frozen_frame_data"], snapshot)

            # Second Escape resumes live and clears snapshot
            res2 = self.menu._on_escape()
            self.assertEqual(res2, "break")
            self.assertEqual(events, ["EXIT_CAL", "RESUME_LIVE"])
            self.assertIsNone(self.ctx.state["frozen_frame_data"])
            self.assertEqual(str(snap_ui.btn_resume.cget("state")), tk.DISABLED)

            # During playback, Escape publishes STOP_PLAYBACK_REQUEST
            self.ctx.state["frozen_frame_data"] = {"source": "playback", "frame": np.zeros((4,), dtype=np.uint8)}
            res3 = self.menu._on_escape()
            self.assertEqual(res3, "break")
            self.assertEqual(events, ["EXIT_CAL", "RESUME_LIVE", "STOP_PLAYBACK"])

            # When live, Escape is a no-op
            self.ctx.state["frozen_frame_data"] = None
            res4 = self.menu._on_escape()
            self.assertIsNone(res4)
            self.assertEqual(events, ["EXIT_CAL", "RESUME_LIVE", "STOP_PLAYBACK"])
        finally:
            snap_ui.cleanup()
            cal_plugin.on_unload(self.ctx)

    def test_space_toggles_playback_pause_except_in_text_inputs(self):
        self.menu = ApplicationMenu(self.root)
        pause_events = []
        self.ctx.event_bus.subscribe(
            "TOGGLE_PLAYBACK_PAUSE_REQUEST", lambda _d=None: pause_events.append(True)
        )

        # Not in playback -> no-op
        self.ctx.state["frozen_frame_data"] = None
        self.assertIsNone(self.menu._on_space())
        self.assertEqual(pause_events, [])

        # Static snapshot (not playback) -> no-op
        self.ctx.state["frozen_frame_data"] = {"frame": np.zeros((4,), dtype=np.uint8)}
        self.assertIsNone(self.menu._on_space())
        self.assertEqual(pause_events, [])

        # Active playback -> publishes toggle pause
        self.ctx.state["frozen_frame_data"] = {"source": "playback"}
        canvas = tk.Canvas(self.root, width=100, height=100)
        self.assertEqual(self.menu._on_space(types.SimpleNamespace(widget=canvas)), "break")
        self.assertEqual(len(pause_events), 1)

        # Ignored inside text input widget classes
        text_widgets = [
            ttk.Entry(self.root),
            ttk.Spinbox(self.root, from_=0, to=10),
            ttk.Combobox(self.root, values=("a", "b")),
            tk.Text(self.root, height=1, width=10),
        ]
        for widget in text_widgets:
            res = self.menu._on_space(types.SimpleNamespace(widget=widget))
            self.assertIsNone(res, f"Space should be ignored in {widget.winfo_class()}")
        self.assertEqual(len(pause_events), 1)


@unittest.skipUnless(_HAS_TK_DISPLAY, "Tk display not available")
class TestComponentRequestWiring(unittest.TestCase):
    def setUp(self):
        self.root, self.ctx = _make_root_with_context()

    def tearDown(self):
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def test_recorder_request_events_state_notifications_and_unload(self):
        camera = _FakeCamera(
            is_connected=True,
            latest_frame={"width": 16, "height": 8, "frame": np.zeros((256,), dtype=np.uint8)},
        )
        self.ctx.register_service("camera", camera)
        self.ctx.state["camera_connected"] = True

        plugin = RecorderPlugin()
        plugin.on_load(self.ctx)

        rec_states: list[bool] = []
        self.ctx.event_bus.subscribe("RECORDING_STATE_CHANGED", lambda s: rec_states.append(s))

        # Request subscriptions active
        for ev in (
            "LOAD_RECORDING_REQUEST",
            "TOGGLE_RECORDING_REQUEST",
            "TOGGLE_PLAYBACK_PAUSE_REQUEST",
        ):
            self.assertGreater(len(self.ctx.event_bus._listeners.get(ev, [])), 0)

        # LOAD_RECORDING_REQUEST & TOGGLE_RECORDING_REQUEST delegate
        with patch.object(plugin, "load_recording") as mock_load, patch.object(
            plugin, "toggle_recording"
        ) as mock_toggle:
            self.ctx.event_bus.publish("LOAD_RECORDING_REQUEST")
            self.ctx.event_bus.publish("TOGGLE_RECORDING_REQUEST")
            mock_load.assert_called_once()
            mock_toggle.assert_called_once()

        # TOGGLE_PLAYBACK_PAUSE_REQUEST toggles player and updates overlay buttons
        plugin.player = MagicMock()
        plugin.overlay = MagicMock()
        self.ctx.event_bus.publish("TOGGLE_PLAYBACK_PAUSE_REQUEST")
        plugin.player.toggle_pause.assert_called_once()
        plugin.overlay._update_button_states.assert_called_once()
        plugin.player = None
        plugin.overlay = None

        # Start & stop via toggle_recording publishes True then False
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "rec.trv")
            with patch(
                "src.core.components.recorder.filedialog.asksaveasfilename",
                return_value=out_path,
            ), patch("src.core.components.recorder.RecordingEngine", return_value=_FakeEngine(out_path, False)):
                plugin.toggle_recording()
                self.assertEqual(rec_states, [True])
                plugin.toggle_recording()
                self.assertEqual(rec_states, [True, False])

        # Camera disconnect during active recording publishes False
        plugin.engine = _FakeEngine(is_recording=True)
        self.ctx.event_bus.publish("CAMERA_STATE_CHANGED", False)
        self.assertEqual(rec_states, [True, False, False])

        # load_recording stops active recording and publishes False
        plugin.engine = _FakeEngine(is_recording=True)
        fake_player = MagicMock()
        fake_player.frame_offsets = [0]
        with patch(
            "src.core.components.recorder.filedialog.askopenfilename",
            return_value="/tmp/sample.trv",
        ), patch("src.core.components.recorder.RecordingPlayer", return_value=fake_player):
            plugin.load_recording()
        self.assertEqual(rec_states, [True, False, False, False])
        plugin.player = None

        # on_unload while recording publishes False and unsubscribes all request events
        plugin.engine = _FakeEngine(is_recording=True)
        plugin.on_unload(self.ctx)
        self.assertEqual(rec_states, [True, False, False, False, False])
        for ev in (
            "LOAD_RECORDING_REQUEST",
            "TOGGLE_RECORDING_REQUEST",
            "TOGGLE_PLAYBACK_PAUSE_REQUEST",
        ):
            self.assertEqual(self.ctx.event_bus._listeners.get(ev, []), [])

    def test_snapshot_resume_live_request_cleanup_and_docstrings(self):
        snap_ui = SnapshotFrame(self.root, self.ctx)
        try:
            self.assertIn(
                snap_ui._on_resume_live_request,
                self.ctx.event_bus._listeners.get("RESUME_LIVE_REQUEST", []),
            )

            # No-op when not frozen
            with patch.object(snap_ui, "_resume_live") as mock_resume:
                self.ctx.state["frozen_frame_data"] = None
                self.ctx.event_bus.publish("RESUME_LIVE_REQUEST")
                mock_resume.assert_not_called()

                # Resumes when frozen
                self.ctx.state["frozen_frame_data"] = {"frame": np.zeros((4,), dtype=np.uint8)}
                self.ctx.event_bus.publish("RESUME_LIVE_REQUEST")
                mock_resume.assert_called_once()

            # Data method docstrings present
            for method_name in ("_load_npz", "_create_raw_buffer"):
                doc = getattr(SnapshotFrame, method_name).__doc__
                self.assertTrue(doc and doc.strip(), f"{method_name} should have a docstring")
        finally:
            snap_ui.cleanup()

        self.assertNotIn(
            snap_ui._on_resume_live_request,
            self.ctx.event_bus._listeners.get("RESUME_LIVE_REQUEST", []),
        )

    def test_calibration_exit_request_with_and_without_ui_and_unload(self):
        plugin = CalibrationPlugin()
        with patch.object(plugin.profile, "auto_load_default", return_value=None):
            plugin.on_load(self.ctx)

        self.assertIn(
            plugin._on_exit_calibration_mode_request,
            self.ctx.event_bus._listeners.get("EXIT_CALIBRATION_MODE_REQUEST", []),
        )

        # Without UI mounted -> calls overlay.set_editing(False)
        plugin.overlay = MagicMock()
        self.ctx.event_bus.publish("EXIT_CALIBRATION_MODE_REQUEST")
        plugin.overlay.set_editing.assert_called_once_with(False)

        # With UI mounted -> calls ui.set_canvas_edit_state(False)
        plugin.overlay = MagicMock()
        ui = plugin.get_ui(self.root, "left_sidebar")
        ui.set_canvas_edit_state(True)
        self.assertEqual(ui.btn_canvas_edit.cget("text"), "Done Calibrating")
        self.ctx.event_bus.publish("EXIT_CALIBRATION_MODE_REQUEST")
        self.assertEqual(ui.btn_canvas_edit.cget("text"), "Calibrate on Canvas")

        plugin.on_unload(self.ctx)
        self.assertNotIn(
            plugin._on_exit_calibration_mode_request,
            self.ctx.event_bus._listeners.get("EXIT_CALIBRATION_MODE_REQUEST", []),
        )


if __name__ == "__main__":
    unittest.main()

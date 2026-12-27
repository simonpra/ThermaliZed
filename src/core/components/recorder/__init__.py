import os
import sys
import time
import tkinter as tk
from tkinter import filedialog

from src.core.plugin_base import SystemComponent
from src.core.components.recorder.engine import RecordingEngine
from src.core.components.recorder.player import RecordingPlayer
from src.core.components.recorder.ui import RecorderFrame, PlaybackOverlay


class PluginClass(SystemComponent):
    """Video Recorder plugin."""

    def on_load(self, context):
        self.context = context
        self.ui_components = []

        self.engine = None
        self.player = None
        self.overlay = None

        self.context.event_bus.subscribe('FRAME_READY', self._on_frame_ready)
        self.context.event_bus.subscribe('STOP_PLAYBACK_REQUEST', self._on_stop_playback_request)
        self.context.event_bus.subscribe('CAMERA_STATE_CHANGED', self._on_camera_state_changed)
        self.context.event_bus.subscribe('LOAD_RECORDING_REQUEST', self._on_load_recording_request)
        self.context.event_bus.subscribe('TOGGLE_RECORDING_REQUEST', self._on_toggle_recording_request)
        self.context.event_bus.subscribe('TOGGLE_PLAYBACK_PAUSE_REQUEST', self._on_toggle_playback_pause_request)

    def get_ui(self, parent_widget, zone):
        if zone == 'left_sidebar':
            ui = RecorderFrame(parent_widget, self.context, controller=self)
            self.ui_components.append(ui)
            return ui
        return None

    def on_unload(self, context):
        self.context.event_bus.unsubscribe('FRAME_READY', self._on_frame_ready)
        self.context.event_bus.unsubscribe('STOP_PLAYBACK_REQUEST', self._on_stop_playback_request)
        self.context.event_bus.unsubscribe('CAMERA_STATE_CHANGED', self._on_camera_state_changed)
        self.context.event_bus.unsubscribe('LOAD_RECORDING_REQUEST', self._on_load_recording_request)
        self.context.event_bus.unsubscribe('TOGGLE_RECORDING_REQUEST', self._on_toggle_recording_request)
        self.context.event_bus.unsubscribe('TOGGLE_PLAYBACK_PAUSE_REQUEST', self._on_toggle_playback_pause_request)

        if self.engine:
            was_recording = self.engine.is_recording
            self.engine.stop_recording()
            self.engine = None
            if was_recording:
                self.context.event_bus.publish('RECORDING_STATE_CHANGED', False)

        if self.player:
            self.player.stop_playback()
            self.player = None

        self._clear_playback_frozen_frame()

        if self.overlay:
            self.overlay.hide()
            self.overlay = None

        for ui in self.ui_components:
            if hasattr(ui, 'cleanup'):
                ui.cleanup()
        self.ui_components.clear()

    def _clear_playback_frozen_frame(self):
        frozen = self.context.state.get('frozen_frame_data')
        if isinstance(frozen, dict) and frozen.get('source') == 'playback':
            self.context.state['frozen_frame_data'] = None

    def _log_threadsafe(self, message):
        root = getattr(self.context, 'root', None)
        if root is not None:
            try:
                root.after(0, self.context.event_bus.publish, 'LOG_MESSAGE', message)
            except (RuntimeError, tk.TclError):
                pass
        else:
            self.context.event_bus.publish('LOG_MESSAGE', message)

    def _get_recording_fps(self):
        infos = self.context.state.get('infos', {})
        fps = infos.get('fps', 0.0) if isinstance(infos, dict) else 0.0
        if isinstance(fps, (int, float)) and 5.0 <= fps <= 120.0:
            return float(fps)
        return 25.0 if sys.platform == 'darwin' else 30.0

    def _on_frame_ready(self, frame_data):
        if self.context.state.get('frozen_frame_data') is not None:
            return

        if self.engine and self.engine.is_recording:
            self.engine.enqueue_frame(frame_data)

    def _on_stop_playback_request(self, _data=None):
        frozen = self.context.state.get('frozen_frame_data')
        has_playback_frame = isinstance(frozen, dict) and frozen.get('source') == 'playback'
        has_overlay = self.overlay is not None and self.overlay.visible
        if self.player is not None or has_overlay or has_playback_frame:
            self.stop_playback(log_message="Stopped playback.")

    def _on_load_recording_request(self, _data=None):
        self.load_recording()

    def _on_toggle_recording_request(self, _data=None):
        self.toggle_recording()

    def _on_toggle_playback_pause_request(self, _data=None):
        if self.player is not None:
            self.player.toggle_pause()
            if self.overlay is not None:
                self.overlay._update_button_states()

    def _on_camera_state_changed(self, connected):
        if not connected and self.engine and self.engine.is_recording:
            engine = self.engine
            engine.stop_recording()
            self.engine = None
            self.context.event_bus.publish('RECORDING_STATE_CHANGED', False)
            if engine.error is not None:
                self.context.event_bus.publish(
                    'LOG_MESSAGE',
                    f"Recording stopped (camera disconnected) with error: {engine.error}",
                )
            else:
                self.context.event_bus.publish(
                    'LOG_MESSAGE',
                    f"Recording saved (camera disconnected): "
                    f"{os.path.basename(engine.filepath)} ({engine.frames_written} frames)",
                )

        for ui in self.ui_components:
            if isinstance(ui, RecorderFrame):
                ui.refresh_status()

    def toggle_recording(self):
        if self.engine and self.engine.is_recording:
            engine = self.engine
            engine.stop_recording()
            self.engine = None
            self.context.event_bus.publish('RECORDING_STATE_CHANGED', False)
            if engine.error is not None:
                self.context.event_bus.publish(
                    'LOG_MESSAGE',
                    f"Recording failed: {engine.error}",
                )
            else:
                self.context.event_bus.publish(
                    'LOG_MESSAGE',
                    f"Recording saved: {os.path.basename(engine.filepath)} ({engine.frames_written} frames)",
                )
            return

        if self.engine:
            self.engine.stop_recording()
            if self.engine.error is not None:
                self.context.event_bus.publish(
                    'LOG_MESSAGE',
                    f"Previous recording failed: {self.engine.error}",
                )
            self.engine = None

        frozen = self.context.state.get('frozen_frame_data')
        if frozen is not None:
            source = frozen.get('source') if isinstance(frozen, dict) else 'snapshot'
            if source != 'playback':
                self.context.event_bus.publish(
                    'LOG_MESSAGE',
                    "Error: Resume live feed before recording (snapshot is active).",
                )
                return

        camera = self.context.get_service('camera')
        latest_frame = camera.get_latest_frame() if camera else None
        if not latest_frame:
            self.context.event_bus.publish(
                'LOG_MESSAGE',
                "Error: No camera feed available to record.",
            )
            return

        initial_dir = os.path.expanduser("~/Pictures/TC001_Recordings")
        try:
            os.makedirs(initial_dir, exist_ok=True)
        except OSError:
            initial_dir = os.path.expanduser("~")

        timestamp_str = time.strftime("%Y%m%d_%H%M%S")
        default_name = f"tc001_vid_{timestamp_str}.trv"

        filepath = filedialog.asksaveasfilename(
            parent=self.context.root,
            initialdir=initial_dir,
            title="Save Recording",
            initialfile=default_name,
            defaultextension=".trv",
            filetypes=(("Thermal Raw Video", "*.trv"), ("All Files", "*.*")),
        )

        if not filepath:
            return

        if self.player:
            self.stop_playback()

        fps = self._get_recording_fps()
        self.engine = RecordingEngine(
            filepath,
            width=latest_frame['width'],
            height=latest_frame['height'],
            fps=fps,
            on_error=lambda err: self._log_threadsafe(f"Recording error: {err}"),
        )
        self.engine.start_recording()
        self.context.event_bus.publish('RECORDING_STATE_CHANGED', True)
        self.context.event_bus.publish(
            'LOG_MESSAGE',
            f"Started recording to: {os.path.basename(filepath)} ({fps:.1f} FPS)",
        )

    def load_recording(self):
        initial_dir = os.path.expanduser("~/Pictures/TC001_Recordings")
        if not os.path.exists(initial_dir):
            initial_dir = os.path.expanduser("~")

        filepath = filedialog.askopenfilename(
            parent=self.context.root,
            initialdir=initial_dir,
            title="Load Recording",
            filetypes=(("Thermal Raw Video", "*.trv"), ("All Files", "*.*")),
        )

        if not filepath:
            return

        if self.player:
            self.stop_playback()

        player = RecordingPlayer(filepath, self.context)
        if not player.frame_offsets:
            self.context.event_bus.publish(
                'LOG_MESSAGE',
                f"Error: No valid frames found in {os.path.basename(filepath)}.",
            )
            return

        if self.engine:
            engine = self.engine
            was_recording = engine.is_recording
            engine.stop_recording()
            self.engine = None
            if was_recording:
                self.context.event_bus.publish('RECORDING_STATE_CHANGED', False)
            if engine.error is not None:
                self.context.event_bus.publish(
                    'LOG_MESSAGE',
                    f"Recording failed before playback: {engine.error}",
                )
            elif was_recording:
                self.context.event_bus.publish(
                    'LOG_MESSAGE',
                    f"Stopped active recording before playback: "
                    f"{os.path.basename(engine.filepath)} ({engine.frames_written} frames)",
                )

        self.player = player
        self.player.start()

        if self.overlay is None:
            self.overlay = PlaybackOverlay(controller=self)

        canvas = self.context.get_service('renderer_canvas')
        if canvas is not None:
            self.overlay.show(canvas)

        for ui in self.ui_components:
            if isinstance(ui, RecorderFrame):
                ui.btn_play.config(state=tk.DISABLED)
                ui.btn_stop_play.config(state=tk.NORMAL)

        self.context.event_bus.publish(
            'LOG_MESSAGE',
            f"Playing recording: {os.path.basename(filepath)}",
        )

    def stop_playback(self, log_message="Stopped playback. Resumed live feed."):
        if self.player:
            self.player.stop_playback()
            self.player = None

        if self.overlay:
            self.overlay.hide()

        self._clear_playback_frozen_frame()

        for ui in self.ui_components:
            if isinstance(ui, RecorderFrame):
                ui.btn_play.config(state=tk.NORMAL)
                ui.btn_stop_play.config(state=tk.DISABLED)

        self.context.event_bus.publish('PLAYBACK_STOPPED')
        if log_message:
            self.context.event_bus.publish('LOG_MESSAGE', log_message)

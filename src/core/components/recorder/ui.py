import tkinter as tk
from tkinter import ttk
import time

from src.gui.components import CardFrame, Button, Label, Frame, ButtonIcon, Slider
from src.gui.icons import get_icon
from src.gui.theme import FONTS, SIDEBAR_PALETTE
from src.core.components.overlay.canvas_overlay import CanvasOverlay


class RecorderFrame(CardFrame):
    """
    Recorder plugin UI component. Provides tools for saving the raw thermal
    stream to disk as a compressed .trv file.
    """

    def __init__(self, parent, context, controller, **kwargs):
        super().__init__(parent, **kwargs)
        self.context = context
        self.controller = controller
        self._btn_is_recording = False
        self._dot_color = None
        self._stats_after_id = None

        self._build_ui()
        self.context.event_bus.subscribe('CAMERA_STATE_CHANGED', self._on_camera_state_changed)
        self._sync_ui_state()
        self._stats_after_id = self.after(500, self._update_ui_stats)

    def _build_ui(self):
        self.add_header(0, "Video Recorder", icon="video")

        tools_frame = Frame(self, style="CardInner.TFrame")
        tools_frame.grid(row=1, column=0, sticky=tk.EW)

        self.btn_record = Button(
            tools_frame,
            text="Start Recording",
            variant="secondary",
            icon="record",
            command=self.controller.toggle_recording,
        )
        self.btn_record.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))

        self.status_row = Frame(tools_frame, style="CardInner.TFrame")
        self.status_row.pack(side=tk.TOP, fill=tk.X, pady=(0, 2))

        self.lbl_dot = ttk.Label(self.status_row, style="Card.TLabel")
        self.lbl_dot.pack(side=tk.LEFT, padx=(2, 6))

        self.lbl_stats = Label(
            self.status_row,
            text="No camera connected",
            style="CardMuted.TLabel",
        )
        self.lbl_stats.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self._set_dot_color("#CBD5E1")

        tk.Frame(
            tools_frame,
            height=1,
            bg=SIDEBAR_PALETTE["DIVIDER"],
            bd=0,
            highlightthickness=0,
        ).pack(fill=tk.X, pady=(6, 8))

        self.btn_play = Button(
            tools_frame,
            text="Load Recording",
            variant="secondary",
            icon="folder",
            command=self.controller.load_recording,
        )
        self.btn_play.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))

        self.btn_stop_play = Button(
            tools_frame,
            text="Stop Playback / Resume Live",
            variant="secondary",
            icon="play",
            command=self.controller.stop_playback,
            state=tk.DISABLED,
        )
        self.btn_stop_play.pack(side=tk.TOP, fill=tk.X, pady=0)

    def _set_dot_color(self, color_hex):
        if self._dot_color == color_hex:
            return
        self._dot_color = color_hex
        img = get_icon(self, "dot", size=8, color=color_hex)
        self.lbl_dot._dot_img = img
        self.lbl_dot.configure(image=img)

    def cleanup(self):
        """Cancel scheduled UI update timers and unsubscribe event listeners."""
        if self._stats_after_id is not None:
            try:
                self.after_cancel(self._stats_after_id)
            except tk.TclError:
                pass
            self._stats_after_id = None
        self.context.event_bus.unsubscribe('CAMERA_STATE_CHANGED', self._on_camera_state_changed)

    def _on_camera_state_changed(self, _connected=None):
        if self.winfo_exists():
            self._sync_ui_state()

    def refresh_status(self):
        if self.winfo_exists():
            self._sync_ui_state()

    def _camera_stream_state(self) -> tuple[bool, bool]:
        camera = self.context.get_service('camera') if hasattr(self.context, 'get_service') else None
        state_connected = bool(self.context.state.get('camera_connected', False))
        backend_connected = (
            bool(camera.is_connected)
            if (camera is not None and hasattr(camera, 'is_connected'))
            else (camera is not None)
        )
        is_connected = state_connected and backend_connected
        has_live_frame = is_connected and (camera is not None and camera.get_latest_frame() is not None)
        return is_connected, has_live_frame

    def _sync_ui_state(self):
        if not self.winfo_exists():
            return

        engine = self.controller.engine
        is_recording = bool(engine and engine.is_recording)
        btn_managed = bool(self.btn_record.winfo_manager())

        if is_recording:
            if not btn_managed:
                self.btn_record.pack(
                    side=tk.TOP,
                    fill=tk.X,
                    pady=(0, 6),
                    before=self.status_row,
                )
            if not self._btn_is_recording:
                self.btn_record.configure(
                    text="Stop Recording",
                    variant="danger",
                    icon="stop",
                )
                self._btn_is_recording = True
            elapsed = time.time() - engine.start_time
            mb_written = engine.bytes_written / (1024 * 1024)
            self._set_dot_color(SIDEBAR_PALETTE["DANGER"])
            text = f"{int(elapsed)}s | {engine.frames_written} frames | {mb_written:.1f} MB"
            dropped = getattr(engine, 'dropped_frames', 0)
            if dropped:
                text += f" | {dropped} dropped"
            self.lbl_stats.config(text=text)
            return

        if self._btn_is_recording:
            self.btn_record.configure(
                text="Start Recording",
                variant="secondary",
                icon="record",
            )
            self._btn_is_recording = False

        is_connected, has_live_frame = self._camera_stream_state()
        if not is_connected:
            if btn_managed:
                self.btn_record.pack_forget()
            self._set_dot_color("#CBD5E1")
            self.lbl_stats.config(text="No camera connected")
        elif not has_live_frame:
            if btn_managed:
                self.btn_record.pack_forget()
            self._set_dot_color("#F59E0B")
            self.lbl_stats.config(text="Waiting for stream...")
        else:
            if not btn_managed:
                self.btn_record.pack(
                    side=tk.TOP,
                    fill=tk.X,
                    pady=(0, 6),
                    before=self.status_row,
                )
            self._set_dot_color("#16A34A")
            self.lbl_stats.config(text="Ready")

    def _update_ui_stats(self):
        self._stats_after_id = None
        if not self.winfo_exists():
            return

        self._sync_ui_state()

        if self.winfo_exists():
            self._stats_after_id = self.after(500, self._update_ui_stats)


class PlaybackOverlay(CanvasOverlay):
    """
    Overlay that appears on the canvas during playback to provide transport controls.
    """

    def __init__(self, controller, **kwargs):
        super().__init__(x=20, y=20, anchor='se', **kwargs)
        self.controller = controller
        self._programmatic_update = False
        self._is_dragging = False
        self._slider_after_id = None

    def hide(self) -> None:
        if self._slider_after_id is not None and self.overlay_frame is not None:
            try:
                self.overlay_frame.after_cancel(self._slider_after_id)
            except tk.TclError:
                pass
            self._slider_after_id = None
        super().hide()

    def _build_overlay_content(self, frame: ttk.Frame) -> None:
        frame._exclude_from_export = True
        frame.configure(padding=0, borderwidth=0)
        bar = tk.Frame(
            frame,
            bg="#141923",
            highlightthickness=1,
            highlightbackground="#334155",
            bd=0,
            padx=8,
            pady=6,
        )
        bar.pack(fill=tk.BOTH, expand=True)

        buttons_frame = tk.Frame(bar, bg="#141923")
        buttons_frame.pack(side=tk.TOP, fill=tk.X, pady=(0, 4))

        self.btn_step_back = ButtonIcon(
            buttons_frame,
            icon_name="step-backward",
            size=24,
            color="#ffffff",
            bg="#141923",
            command=self._step_backward,
        )
        self.btn_step_back.pack(side=tk.LEFT, padx=6, expand=True)

        self.btn_play_pause = ButtonIcon(
            buttons_frame,
            icon_name="pause",
            size=24,
            color="#ffffff",
            bg="#141923",
            command=self._toggle_play_pause,
        )
        self.btn_play_pause.pack(side=tk.LEFT, padx=6, expand=True)

        self.btn_step_fwd = ButtonIcon(
            buttons_frame,
            icon_name="step-forward",
            size=24,
            color="#ffffff",
            bg="#141923",
            command=self._step_forward,
        )
        self.btn_step_fwd.pack(side=tk.LEFT, padx=6, expand=True)

        self.lbl_frame_counter = tk.Label(
            bar,
            text="0 / 0",
            bg="#141923",
            fg="#E2E8F0",
            font=FONTS["mono"],
        )
        self.lbl_frame_counter.pack(side=tk.TOP, pady=(0, 4))

        self.timeline_slider = Slider(
            bar,
            from_=0,
            to=1,
            length=200,
            command=self._on_slider_change,
        )
        self.timeline_slider.pack(side=tk.TOP, fill=tk.X, padx=2, pady=(0, 2))
        self.timeline_slider.bind("<ButtonPress-1>", self._on_slider_press)
        self.timeline_slider.bind("<ButtonRelease-1>", self._on_slider_release)

        self._update_button_states()
        self._slider_update_loop()

    def _on_slider_press(self, _event):
        self._is_dragging = True

    def _on_slider_release(self, _event):
        self._is_dragging = False
        if self.controller.player and hasattr(self, 'timeline_slider') and self.timeline_slider.winfo_exists():
            new_frame_idx = int(round(float(self.timeline_slider.get())))
            if new_frame_idx != self.controller.player.current_frame_idx:
                self.controller.player.seek_frame(new_frame_idx)

    def _on_slider_change(self, value):
        if self._programmatic_update:
            return
        player = self.controller.player
        if player is None:
            return
        new_frame_idx = int(round(float(value)))
        if new_frame_idx != player.current_frame_idx:
            player.seek_frame(new_frame_idx)

    def _slider_update_loop(self):
        self._slider_after_id = None
        if not self.overlay_frame or not self.overlay_frame.winfo_exists():
            return

        player = self.controller.player
        if player and hasattr(self, 'timeline_slider') and self.timeline_slider.winfo_exists():
            total = len(player.frame_offsets)
            if total <= 1:
                max_idx = 1
                if str(self.timeline_slider.cget("state")) != "disabled":
                    self.timeline_slider.config(state=tk.DISABLED)
            else:
                max_idx = total - 1
                if str(self.timeline_slider.cget("state")) == "disabled":
                    self.timeline_slider.config(state=tk.NORMAL)

            if float(self.timeline_slider.cget("to")) != float(max_idx):
                self.timeline_slider.config(to=max_idx)

            current_idx = player.current_frame_idx
            if hasattr(self, 'lbl_frame_counter') and self.lbl_frame_counter.winfo_exists():
                display_idx = current_idx + 1 if total > 0 else 0
                self.lbl_frame_counter.config(text=f"{display_idx} / {total}")

            if not self._is_dragging:
                self._programmatic_update = True
                try:
                    self.timeline_slider.set(current_idx)
                finally:
                    self._programmatic_update = False

            self._update_button_states()

        if self.overlay_frame and self.overlay_frame.winfo_exists():
            self._slider_after_id = self.overlay_frame.after(100, self._slider_update_loop)

    def _toggle_play_pause(self):
        if self.controller.player:
            self.controller.player.toggle_pause()
            self._update_button_states()

    def _step_backward(self):
        if self.controller.player:
            self.controller.player.step_frame(-1)
            self._update_button_states()

    def _step_forward(self):
        if self.controller.player:
            self.controller.player.step_frame(1)
            self._update_button_states()

    def _update_button_states(self):
        if self.controller.player and hasattr(self, 'btn_play_pause') and self.btn_play_pause.winfo_exists():
            desired = "play" if self.controller.player.is_paused else "pause"
            if self.btn_play_pause.icon_name != desired:
                self.btn_play_pause.update_icon(icon_name=desired)

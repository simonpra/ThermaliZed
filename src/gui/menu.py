import tkinter as tk
import sys
from src.gui.about import show_about_dialog

_TEXT_INPUT_CLASSES = frozenset({"Entry", "TEntry", "Spinbox", "TSpinbox", "Text", "TCombobox"})


class ApplicationMenu:
    """Handles the application menu bar and cross-platform differences."""

    def __init__(self, app):
        self.app = app
        self.root = app
        self.menubar = tk.Menu(self.root)
        self._bind_ids: list[tuple[str, str]] = []
        self._record_menu_index = None
        self._subscribed_recording = False

        self._setup_menus()

        if hasattr(self.app, "context"):
            self.app.context.event_bus.subscribe(
                "RECORDING_STATE_CHANGED", self._on_recording_state_changed
            )
            self._subscribed_recording = True

        # IMPORTANT: Configure root menu AFTER setting it up for macOS to respect it properly
        self.root.config(menu=self.menubar)

    def _setup_menus(self):
        is_macos = sys.platform == "darwin"
        mod = "Cmd" if is_macos else "Ctrl"

        # File Menu
        self.file_menu = tk.Menu(self.menubar, tearoff=0)
        self.menubar.add_cascade(label="File", menu=self.file_menu)

        self.file_menu.add_command(
            label="Load Snapshot...",
            command=self._load_snapshot,
            accelerator=f"{mod}+O",
        )
        self.file_menu.add_command(
            label="Save Snapshot...",
            command=self._save_snapshot,
            accelerator=f"{mod}+S",
        )
        self.file_menu.add_command(
            label="Save as PNG...",
            command=self._save_png,
            accelerator=f"{mod}+E",
        )
        self.file_menu.add_separator()
        self.file_menu.add_command(
            label="Load Recording...",
            command=self._load_recording,
            accelerator=f"{mod}+Shift+O",
        )
        self.file_menu.add_command(
            label="Start Recording",
            command=self._toggle_recording,
            accelerator=f"{mod}+R",
        )
        self._record_menu_index = self.file_menu.index("end")

        if is_macos:
            # Hook into native macOS Application menu (the one named "Python" when running from CLI)
            # When bundled with PyInstaller, this will automatically become "About ThermaliZed"
            self.root.createcommand("tk::mac::ShowAbout", self._show_about)
            self.root.createcommand("tk::mac::Quit", self._quit_app)
            about_label = "About ThermaliZed"
        else:
            self.file_menu.add_separator()
            self.file_menu.add_command(
                label="Exit",
                command=self._quit_app,
                accelerator="Alt+F4",
            )
            about_label = "About"

        self.help_menu = tk.Menu(self.menubar, tearoff=0)
        self.menubar.add_cascade(label="Help", menu=self.help_menu)
        self.help_menu.add_command(label=about_label, command=self._show_about)

        # Bind keyboard shortcuts
        self._bind_shortcuts(is_macos)

    def _bind_shortcuts(self, is_macos):
        prefix = "Command" if is_macos else "Control"
        bindings = (
            (f"<{prefix}-o>", lambda _e: self._load_snapshot()),
            (f"<{prefix}-s>", lambda _e: self._save_snapshot()),
            (f"<{prefix}-e>", lambda _e: self._save_png()),
            (f"<{prefix}-r>", lambda _e: self._toggle_recording()),
            (f"<{prefix}-Shift-O>", lambda _e: self._load_recording()),
            (f"<{prefix}-Shift-o>", lambda _e: self._load_recording()),
            ("<Escape>", self._on_escape),
            ("<space>", self._on_space),
        )
        for seq, handler in bindings:
            funcid = self.root.bind(seq, handler, add="+")
            if funcid:
                self._bind_ids.append((seq, funcid))

    def cleanup(self):
        """Unsubscribe menu event listeners and remove root keybindings."""
        if self._subscribed_recording and hasattr(self.app, "context"):
            self.app.context.event_bus.unsubscribe(
                "RECORDING_STATE_CHANGED", self._on_recording_state_changed
            )
            self._subscribed_recording = False

        for seq, funcid in self._bind_ids:
            try:
                self.root.unbind(seq, funcid)
            except tk.TclError:
                pass
        self._bind_ids.clear()

    def _on_recording_state_changed(self, is_recording):
        if self._record_menu_index is None:
            return
        label = "Stop Recording" if is_recording else "Start Recording"
        try:
            self.file_menu.entryconfig(self._record_menu_index, label=label)
        except tk.TclError:
            pass

    def _on_escape(self, _event=None):
        if not hasattr(self.app, "context"):
            return None
        state = self.app.context.state
        if state.get("canvas_interaction_owner") == "calibration":
            self.app.context.event_bus.publish("EXIT_CALIBRATION_MODE_REQUEST")
            return "break"
        frozen = state.get("frozen_frame_data")
        if frozen is not None:
            if isinstance(frozen, dict) and frozen.get("source") == "playback":
                self.app.context.event_bus.publish("STOP_PLAYBACK_REQUEST")
            else:
                self.app.context.event_bus.publish("RESUME_LIVE_REQUEST")
            return "break"
        return None

    def _on_space(self, event=None):
        if not hasattr(self.app, "context"):
            return None
        widget = getattr(event, "widget", None)
        if widget is None:
            try:
                widget = self.root.focus_get()
            except (tk.TclError, KeyError):
                widget = None
        if widget is not None:
            try:
                widget_class = widget.winfo_class()
            except tk.TclError:
                widget_class = None
            if widget_class in _TEXT_INPUT_CLASSES:
                return None
        frozen = self.app.context.state.get("frozen_frame_data")
        if isinstance(frozen, dict) and frozen.get("source") == "playback":
            self.app.context.event_bus.publish("TOGGLE_PLAYBACK_PAUSE_REQUEST")
            return "break"
        return None

    def _show_about(self):
        show_about_dialog(self.root, getattr(self.app, "version", "Unknown"))

    def _quit_app(self):
        # Call the app's close handler
        if hasattr(self.app, "_on_closing"):
            self.app._on_closing()
        else:
            self.root.destroy()

    def _load_snapshot(self):
        if hasattr(self.app, "context"):
            self.app.context.event_bus.publish("LOAD_SNAPSHOT_REQUEST")

    def _save_snapshot(self):
        if hasattr(self.app, "context"):
            self.app.context.event_bus.publish("SAVE_SNAPSHOT_REQUEST")

    def _save_png(self):
        if hasattr(self.app, "context"):
            self.app.context.event_bus.publish("SAVE_PNG_REQUEST")

    def _load_recording(self):
        if hasattr(self.app, "context"):
            self.app.context.event_bus.publish("LOAD_RECORDING_REQUEST")

    def _toggle_recording(self):
        if hasattr(self.app, "context"):
            self.app.context.event_bus.publish("TOGGLE_RECORDING_REQUEST")

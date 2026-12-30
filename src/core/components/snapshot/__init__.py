import tkinter as tk
from tkinter import filedialog
import csv
import numpy as np
import os
import time

from src.core.plugin_base import SystemComponent
from src.core.components.snapshot.png_export import render_export_image
from src.gui.components import CardFrame, Button, Checkbox, Frame
from src.gui.theme import SIDEBAR_PALETTE

# Temperatures a uint16 raw value can hold: raw = (T + 273.15) * 64
MIN_TEMP_C = -273.15
MAX_TEMP_C = 65535 / 64.0 - 273.15


def _to_float(value, decimal_comma=False):
    """Return a cell as a float (``'°C'`` suffix allowed), or ``NaN``."""
    if isinstance(value, str):
        value = value.replace('°C', '').strip()
        if decimal_comma:
            value = value.replace(',', '.')
    try:
        return float(value)
    except (TypeError, ValueError):
        return np.nan


def cells_to_array(rows, decimal_comma=False):
    """Convert rows of cells to a 2D float array, ``NaN`` where unreadable."""
    width = max((len(row) for row in rows), default=0)
    data = np.full((len(rows), width), np.nan)
    for y, row in enumerate(rows):
        data[y, :len(row)] = [_to_float(value, decimal_comma) for value in row]
    return data


def parse_csv_text(text):
    """Parse CSV text into a 2D float array, ``NaN`` where unreadable.

    The separator is ``;``, tab or ``,``, looked for in the whole text. With
    ``;`` or tab, numbers may use a decimal comma or a decimal point.
    """
    lines = text.lstrip('\ufeff').splitlines()
    stripped = [line.strip() for line in lines]
    separator = next(
        (sep for sep in (';', '\t') if any(sep in line for line in stripped)), ','
    )
    rows = [row for row in csv.reader(lines, delimiter=separator)
            if any(cell.strip() for cell in row)]
    # Trailing separators would otherwise add empty columns to the image.
    for row in rows:
        while row and not row[-1].strip():
            row.pop()
    return cells_to_array(rows, decimal_comma=separator != ',')


def read_xlsx(filepath):
    """Read the first sheet into a 2D float array, ``NaN`` where unreadable."""
    from openpyxl import load_workbook

    workbook = load_workbook(filepath, read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[0]
        sheet.reset_dimensions()  # some programs write a wrong size in the file
        rows = [list(row) for row in sheet.iter_rows(values_only=True)]
    finally:
        workbook.close()
    # Formatted but empty cells at the end would otherwise enlarge the image.
    for row in rows:
        while row and row[-1] in (None, ''):
            row.pop()
    while rows and not rows[-1]:
        rows.pop()
    return cells_to_array(rows)


def clean_temperatures(data):
    """Make a float array of °C (``NaN`` = unreadable) safe to pack as raw counts.

    Values out of the sensor range are clipped and unreadable cells become the
    frame minimum. Returns ``(array, note)``, ``note`` describing what changed
    (empty if nothing did). Raises ``ValueError`` if no cell is numeric.
    """
    unreadable = ~np.isfinite(data)
    if unreadable.all():
        raise ValueError("no numeric values found")

    out_of_range = ~unreadable & ((data < MIN_TEMP_C) | (data > MAX_TEMP_C))
    data = np.clip(data, MIN_TEMP_C, MAX_TEMP_C)
    data[unreadable] = data[~unreadable].min()

    notes = []
    if unreadable.any():
        notes.append(f"{unreadable.sum()} unreadable cell(s) set to the frame minimum")
    if out_of_range.any():
        notes.append(
            f"{out_of_range.sum()} value(s) clipped to "
            f"{MIN_TEMP_C}..{MAX_TEMP_C:.1f} °C"
        )
    return data, f" ({'; '.join(notes)})" if notes else ""


class SnapshotFrame(CardFrame):
    """
    Snapshot plugin UI component. Provides tools for saving the current raw thermal 
    frame to disk, exporting PNG images, and loading frozen files for offline processing.
    """
    def __init__(self, parent, context, **kwargs):
        super().__init__(parent, **kwargs)
        self.context = context
        self.last_frame_data = None
        params = self.context.state.setdefault('params', {})
        params.setdefault('png_include_overlays', True)
        self.include_overlays_var = tk.BooleanVar(value=bool(params['png_include_overlays']))
        
        self.context.event_bus.subscribe('FRAME_READY', self._on_frame_ready)
        self.context.event_bus.subscribe('LOAD_SNAPSHOT_REQUEST', self._on_load_request)
        self.context.event_bus.subscribe('SAVE_SNAPSHOT_REQUEST', self._on_save_request)
        self.context.event_bus.subscribe('SAVE_PNG_REQUEST', self._on_save_png_request)
        self.context.event_bus.subscribe('CAMERA_STATE_CHANGED', self._on_camera_state_changed)
        self.context.event_bus.subscribe('PLAYBACK_STOPPED', self._on_playback_stopped)
        self.context.event_bus.subscribe('RESUME_LIVE_REQUEST', self._on_resume_live_request)
        
        self._build_ui()
        
    def cleanup(self):
        """Unsubscribe from events when destroyed or unloaded."""
        self.context.event_bus.unsubscribe('FRAME_READY', self._on_frame_ready)
        self.context.event_bus.unsubscribe('LOAD_SNAPSHOT_REQUEST', self._on_load_request)
        self.context.event_bus.unsubscribe('SAVE_SNAPSHOT_REQUEST', self._on_save_request)
        self.context.event_bus.unsubscribe('SAVE_PNG_REQUEST', self._on_save_png_request)
        self.context.event_bus.unsubscribe('CAMERA_STATE_CHANGED', self._on_camera_state_changed)
        self.context.event_bus.unsubscribe('PLAYBACK_STOPPED', self._on_playback_stopped)
        self.context.event_bus.unsubscribe('RESUME_LIVE_REQUEST', self._on_resume_live_request)
        
    def _build_ui(self):
        self.add_header(0, "Snapshot & Freeze", icon="camera")

        tools_frame = Frame(self, style="CardInner.TFrame")
        tools_frame.grid(row=1, column=0, sticky=tk.EW)

        self.btn_snap = Button(
            tools_frame,
            text="Take Snapshot",
            variant="secondary",
            icon="camera",
            command=self._take_snapshot,
            state=tk.DISABLED,
        )
        self.btn_snap.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))
        
        self.btn_load = Button(
            tools_frame,
            text="Load Snapshot",
            variant="secondary",
            icon="folder",
            command=self._load_snapshot,
        )
        self.btn_load.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))
        
        self.btn_resume = Button(
            tools_frame,
            text="Resume Live",
            variant="secondary",
            icon="play",
            command=self._resume_live,
            state=tk.DISABLED,
        )
        self.btn_resume.pack(side=tk.TOP, fill=tk.X, pady=0)

        tk.Frame(
            tools_frame,
            height=1,
            bg=SIDEBAR_PALETTE["DIVIDER"],
            bd=0,
            highlightthickness=0,
        ).pack(fill=tk.X, pady=(8, 8))

        self.btn_save_png = Button(
            tools_frame,
            text="Save as PNG",
            variant="secondary",
            icon="image",
            command=self._save_png,
        )
        self.btn_save_png.pack(side=tk.TOP, fill=tk.X, pady=(0, 4))

        self.chk_include_overlays = Checkbox(
            tools_frame,
            text="Include overlays",
            variable=self.include_overlays_var,
            command=self._on_include_overlays_toggled,
        )
        self.chk_include_overlays.pack(side=tk.TOP, anchor=tk.W, pady=(0, 0))

    def _on_include_overlays_toggled(self):
        self.context.state.setdefault('params', {})['png_include_overlays'] = bool(
            self.include_overlays_var.get()
        )

    def _set_snap_enabled(self, enabled: bool):
        if self.winfo_exists():
            self.btn_snap.config(state=tk.NORMAL if enabled else tk.DISABLED)

    @staticmethod
    def _has_valid_frame(frame_data) -> bool:
        return isinstance(frame_data, dict) and frame_data.get('frame') is not None

    def _get_live_frame(self):
        if not self.context.state.get('camera_connected', False):
            return None
        if not hasattr(self.context, 'get_service'):
            return None
        camera = self.context.get_service('camera')
        if camera is None or not getattr(camera, 'is_connected', True):
            return None
        return camera.get_latest_frame()

    def _apply_loaded_snapshot(self, frozen_data: dict, log_message: str):
        self.context.event_bus.publish('STOP_PLAYBACK_REQUEST')
        self.context.state['frozen_frame_data'] = frozen_data
        self.last_frame_data = frozen_data
        if self.winfo_exists():
            self.btn_resume.config(state=tk.NORMAL)
            self._set_snap_enabled(True)
        self.context.event_bus.publish('LOG_MESSAGE', log_message)

    def _on_frame_ready(self, frame_data):
        if not self._has_valid_frame(frame_data):
            return
        frozen = self.context.state.get('frozen_frame_data')
        if isinstance(frozen, dict) and frozen.get('source') == 'playback':
            if self.winfo_exists() and str(self.btn_resume.cget('state')) != tk.DISABLED:
                self.btn_resume.config(state=tk.DISABLED)
        self.last_frame_data = frame_data
        self._set_snap_enabled(True)

    def _on_camera_state_changed(self, connected):
        if not connected and self.context.state.get('frozen_frame_data') is None:
            self.last_frame_data = None
            self._set_snap_enabled(False)

    def _on_playback_stopped(self, _data=None):
        if self.context.state.get('frozen_frame_data') is None:
            live = self._get_live_frame()
            self.last_frame_data = live
            self._set_snap_enabled(self._has_valid_frame(live))

    def _on_save_request(self, data=None):
        self._take_snapshot()
        
    def _on_load_request(self, filepath=None):
        if filepath:
            self._load_file(filepath)
        else:
            self._load_snapshot()

    def _on_save_png_request(self, data=None):
        self._save_png()

    def _on_resume_live_request(self, _data=None):
        if self.context.state.get('frozen_frame_data') is not None:
            self._resume_live()

    def _get_snapshot_dir(self):
        initial_dir = os.path.expanduser("~/Pictures/TC001_Snapshots")
        if not os.path.exists(initial_dir):
            try:
                os.makedirs(initial_dir)
            except OSError:
                initial_dir = os.path.expanduser("~")
        return initial_dir

    def _save_png(self):
        include_overlays = bool(self.include_overlays_var.get())
        export_img = render_export_image(self.context, include_overlays=include_overlays)
        if export_img is None:
            self.context.event_bus.publish(
                'LOG_MESSAGE', "Error: No rendered frame available to save as PNG."
            )
            return

        initial_dir = self._get_snapshot_dir()
        timestamp_str = time.strftime("%Y%m%d_%H%M%S")
        default_name = f"tc001_thermal_{timestamp_str}.png"

        filepath = filedialog.asksaveasfilename(
            initialdir=initial_dir,
            title="Save as PNG",
            initialfile=default_name,
            defaultextension=".png",
            filetypes=(("PNG Images", "*.png"), ("All Files", "*.*"))
        )

        if filepath:
            try:
                export_img.save(filepath, format="PNG")
                self.context.event_bus.publish(
                    'LOG_MESSAGE', f"Saved PNG to: {os.path.basename(filepath)}"
                )
            except OSError as e:
                self.context.event_bus.publish('LOG_MESSAGE', f"Failed to save PNG: {e}")

    def _take_snapshot(self):
        # Keep the clicked frame: the event loop keeps running while the dialog is open.
        frame = self.last_frame_data
        if not frame:
            self.context.event_bus.publish('LOG_MESSAGE', "Error: No frame data available to snapshot.")
            return

        initial_dir = self._get_snapshot_dir()

        timestamp_str = time.strftime("%Y%m%d_%H%M%S")
        default_name = f"tc001_snap_{timestamp_str}.npz"

        filepath = filedialog.asksaveasfilename(
            initialdir=initial_dir,
            title="Save Snapshot",
            initialfile=default_name,
            defaultextension=".npz",
            filetypes=(("Numpy Zipped Files", "*.npz"), ("All Files", "*.*"))
        )

        if filepath:
            try:
                # Save the raw data and metadata
                np.savez_compressed(
                    filepath,
                    frame=frame['frame'],
                    width=frame['width'],
                    height=frame['height'],
                    stride=frame['stride'],
                    timestamp=frame.get('recorded_timestamp', frame['timestamp']),
                )
                self.context.event_bus.publish('LOG_MESSAGE', f"Snapshot saved to: {os.path.basename(filepath)}")
            except Exception as e:
                self.context.event_bus.publish('LOG_MESSAGE', f"Failed to save snapshot: {e}")

    def _load_snapshot(self):
        initial_dir = os.path.expanduser("~/Pictures/TC001_Snapshots")
        if not os.path.exists(initial_dir):
             initial_dir = os.path.expanduser("~")

        filepath = filedialog.askopenfilename(
            initialdir=initial_dir,
            title="Load Snapshot",
            filetypes=(
                ("All Supported Files", "*.npz *.csv *.xlsx"),
                ("Numpy Zipped Files", "*.npz"),
                ("CSV Files", "*.csv"),
                ("Excel Files", "*.xlsx"),
                ("All Files", "*.*")
            )
        )

        if filepath:
            self._load_file(filepath)

    def _load_file(self, filepath):
        ext = os.path.splitext(filepath)[1].lower()
        if ext == '.npz':
            self._load_npz(filepath)
        elif ext == '.csv':
            self._load_csv(filepath)
        elif ext == '.xlsx':
            self._load_excel(filepath)
        else:
            self.context.event_bus.publish('LOG_MESSAGE', f"Unsupported file type: {ext}")

    def _load_npz(self, filepath):
        """Load a compressed ``.npz`` snapshot and freeze it as the active frame."""
        try:
            with np.load(filepath) as data:
                frozen_data = {
                    'frame': data['frame'],
                    'width': int(data['width']),
                    'height': int(data['height']),
                    'stride': int(data['stride']),
                    # Load time: the renderer uses it to detect new frames.
                    'timestamp': time.time()
                }
                if 'timestamp' in data.files:
                    frozen_data['recorded_timestamp'] = float(data['timestamp'])

            size = frozen_data['frame'].size
            expected = frozen_data['height'] * frozen_data['stride']
            if size != expected:
                self.context.event_bus.publish(
                    'LOG_MESSAGE',
                    f"Failed to load snapshot: frame has {size} bytes, "
                    f"expected {expected} (height x stride).",
                )
                return

            self._apply_loaded_snapshot(
                frozen_data, f"Loaded snapshot: {os.path.basename(filepath)}"
            )
            
        except Exception as e:
            self.context.event_bus.publish('LOG_MESSAGE', f"Failed to load snapshot: {e}")

    def _create_raw_buffer(self, temperature_celsius_2d):
        """Pack a 2D Celsius array into a synthetic TC001 dual-half YUY2 frame dict.

        Temperatures are converted to little-endian ``uint16`` raw counts
        (``(T + 273.15) * 64``) and placed in the bottom radiometric half.
        """
        thermal_h, thermal_w = temperature_celsius_2d.shape
        
        raw_16bit = (temperature_celsius_2d + 273.15) * 64.0
        raw_16bit = np.ascontiguousarray(np.round(raw_16bit).astype('<u2'))
        
        height = thermal_h * 2
        width = thermal_w
        stride = width * 2
        
        frame_packed = np.zeros((height, width, 2), dtype=np.uint8)
        thdata = raw_16bit.view(np.uint8).reshape(thermal_h, thermal_w, 2)
        frame_packed[thermal_h:, :, :] = thdata
        
        raw_flat_buffer = frame_packed.flatten()
        
        return {
            'frame': raw_flat_buffer,
            'width': width,
            'height': height,
            'stride': stride,
            'timestamp': time.time(),
            # Already final temperatures: must not be spatially calibrated.
            'source': 'import',
        }

    def _load_csv(self, filepath):
        try:
            with open(filepath, encoding='utf-8-sig', newline='') as fh:
                data = parse_csv_text(fh.read())
            data, note = clean_temperatures(data)
            frozen_data = self._create_raw_buffer(data)
            
            self._apply_loaded_snapshot(
                frozen_data, f"Loaded CSV snapshot: {os.path.basename(filepath)}{note}"
            )
        except Exception as e:
            self.context.event_bus.publish('LOG_MESSAGE', f"Failed to load CSV: {e}")

    def _load_excel(self, filepath):
        try:
            data, note = clean_temperatures(read_xlsx(filepath))
            frozen_data = self._create_raw_buffer(data)

            self._apply_loaded_snapshot(
                frozen_data, f"Loaded Excel snapshot: {os.path.basename(filepath)}{note}"
            )
        except ImportError:
            self.context.event_bus.publish(
                'LOG_MESSAGE', "Error: openpyxl is required to load .xlsx files."
            )
        except Exception as e:
            self.context.event_bus.publish('LOG_MESSAGE', f"Failed to load Excel: {e}")

    def _resume_live(self):
        frozen = self.context.state.get('frozen_frame_data')
        if isinstance(frozen, dict) and frozen.get('source') == 'playback':
            self.context.event_bus.publish('STOP_PLAYBACK_REQUEST')
        self.context.state['frozen_frame_data'] = None
        if self.winfo_exists():
            self.btn_resume.config(state=tk.DISABLED)
        live = self._get_live_frame()
        self.last_frame_data = live
        self._set_snap_enabled(self._has_valid_frame(live))
        self.context.event_bus.publish('LOG_MESSAGE', "Resumed live feed.")

class PluginClass(SystemComponent):
    """Snapshot plugin for taking and loading still frames."""
    
    def on_load(self, context):
        self.context = context
        self.ui_components = []
        
    def get_ui(self, parent_widget, zone):
        if zone == 'left_sidebar':
            ui = SnapshotFrame(parent_widget, self.context)
            self.ui_components.append(ui)
            return ui
        return None

    def on_unload(self, context):
        for ui in self.ui_components:
            if hasattr(ui, 'cleanup'):
                ui.cleanup()
        self.ui_components.clear()

"""Sidebar UI card for the Calibration System."""
from __future__ import annotations

import os
import time
import tkinter as tk
from tkinter import filedialog
from typing import Callable, Optional

from src.core.components.calibration.model import (
    CalibrationProfile,
    fit_plane_to_frame,
    get_calibrations_dir,
    list_profile_paths,
)
from src.core.components.controls.base import BaseControlFrame
from src.gui.components import Button, Checkbox, Combobox, Frame, Label

MODE_LABELS = {
    "gradient": "Gradient",
    "flat_field": "Flat-Field",
}
LABEL_TO_MODE = {v: k for k, v in MODE_LABELS.items()}


class CalibrationFrame(BaseControlFrame):
    """Sidebar control card for radiometric spatial calibration."""

    def __init__(
        self,
        parent,
        context,
        profile: CalibrationProfile,
        on_profile_changed: Callable[[], None],
        on_toggle_canvas_edit: Callable[[bool], None],
        on_live_sample_changed: Callable[[bool], None],
        on_request_flat_field_capture: Callable[[], None],
        get_latest_uncalibrated: Callable[[], Optional[object]],
        on_cancel_flat_field_capture: Optional[Callable[[], None]] = None,
        **kwargs,
    ) -> None:
        super().__init__(parent, context=context, **kwargs)
        self.profile = profile
        self._on_profile_changed = on_profile_changed
        self._on_toggle_canvas_edit = on_toggle_canvas_edit
        self._on_live_sample_changed = on_live_sample_changed
        self._on_request_flat_field_capture = on_request_flat_field_capture
        self._get_latest_uncalibrated = get_latest_uncalibrated
        self._on_cancel_flat_field_capture = on_cancel_flat_field_capture

        self._syncing = False
        self._editing_canvas = False
        self._profile_paths: list[str] = []  # same order as the dropdown entries

        self._build_ui()
        self.sync_from_profile()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        row = 0
        self.enabled_var = tk.BooleanVar(value=self.profile.enabled)
        self.add_section_header(
            row,
            "Calibration",
            icon="sliders",
            right_widget=lambda h: Checkbox(
                h,
                text="Enable",
                variable=self.enabled_var,
                command=self._on_enabled_toggled,
            ),
            divider=True,
        )
        row += 1

        # Profile file + mode. The file row is shown and hidden inside this frame, so
        # that it never appears while the card is collapsed.
        selectors = Frame(self, style="CardInner.TFrame")
        selectors.grid(row=row, column=0, sticky=tk.EW, pady=(2, 6))
        selectors.columnconfigure(1, weight=1)
        row += 1

        self._file_caption = Label(selectors, text="File:", style="Card.TLabel", anchor=tk.W)
        self._file_caption.grid(row=0, column=0, sticky=tk.W, padx=(0, 8), pady=(0, 6))
        # width=1: a long file name must not widen the sidebar
        self.profile_lbl = Label(
            selectors, text="", style="CardMuted.TLabel", anchor=tk.W, width=1
        )
        self.profile_lbl.grid(row=0, column=1, sticky=tk.EW, pady=(0, 6))
        self.profile_combo = Combobox(
            selectors, state="readonly", postcommand=self._refresh_profiles
        )
        self.profile_combo.grid(row=0, column=1, sticky=tk.EW, pady=(0, 6))
        self.profile_combo.bind("<<ComboboxSelected>>", self._on_profile_selected)

        Label(selectors, text="Mode:", style="Card.TLabel", anchor=tk.W).grid(
            row=1, column=0, sticky=tk.W, padx=(0, 8)
        )
        self.mode_var = tk.StringVar(value=MODE_LABELS.get(self.profile.mode, "Gradient"))
        self.mode_combo = Combobox(
            selectors,
            textvariable=self.mode_var,
            values=tuple(MODE_LABELS.values()),
            state="readonly",
        )
        self.mode_combo.grid(row=1, column=1, sticky=tk.EW)
        self.mode_combo.bind("<<ComboboxSelected>>", self._on_mode_changed)

        # Mode-specific container
        self._mode_container = Frame(self, style="CardInner.TFrame")
        self._mode_container.grid(row=row, column=0, sticky=tk.EW, pady=(0, 6))
        self._mode_container.columnconfigure(0, weight=1)
        row += 1

        self._build_gradient_panel()
        self._build_flat_field_panel()

        # Persistence & reset row
        actions_row = Frame(self, style="CardInner.TFrame")
        actions_row.grid(row=row, column=0, sticky=tk.EW, pady=(2, 0))
        actions_row.columnconfigure(0, weight=1)
        actions_row.columnconfigure(1, weight=1)
        actions_row.columnconfigure(2, weight=1)

        Button(
            actions_row,
            text="Save",
            variant="secondary",
            command=self._on_save,
        ).grid(row=0, column=0, sticky=tk.EW, padx=(0, 4))

        Button(
            actions_row,
            text="Load",
            variant="secondary",
            command=self._on_load,
        ).grid(row=0, column=1, sticky=tk.EW, padx=2)

        Button(
            actions_row,
            text="Reset",
            variant="secondary",
            command=self._on_reset,
        ).grid(row=0, column=2, sticky=tk.EW, padx=(4, 0))

    def _build_gradient_panel(self) -> None:
        self._gradient_frame = Frame(self._mode_container, style="CardInner.TFrame")
        self._gradient_frame.columnconfigure(0, weight=1)

        btn_row = Frame(self._gradient_frame, style="CardInner.TFrame")
        btn_row.grid(row=0, column=0, sticky=tk.EW, pady=(0, 6))
        btn_row.columnconfigure(0, weight=1)
        btn_row.columnconfigure(1, weight=1)

        self.btn_canvas_edit = Button(
            btn_row,
            text="Calibrate on Canvas",
            variant="secondary",
            command=self._on_canvas_edit_clicked,
        )
        self.btn_canvas_edit.grid(row=0, column=0, sticky=tk.EW, padx=(0, 4))

        Button(
            btn_row,
            text="Auto-Fit Plane",
            variant="secondary",
            command=self._on_auto_fit_plane,
        ).grid(row=0, column=1, sticky=tk.EW, padx=(4, 0))

        self.live_sample_var = tk.BooleanVar(value=True)
        Checkbox(
            self._gradient_frame,
            text="Live sample A/B while dragging",
            variable=self.live_sample_var,
            command=self._on_live_sample_toggled,
        ).grid(row=1, column=0, sticky=tk.W, pady=(0, 4))

        self.delta_c_var = tk.DoubleVar(value=self.profile.delta_c)
        slider_row = Frame(self._gradient_frame, style="CardInner.TFrame")
        slider_row.grid(row=2, column=0, sticky=tk.EW, pady=(0, 2))
        slider_row.columnconfigure(1, weight=1)
        Label(slider_row, text="Gradient ΔT (°C):", style="Card.TLabel", anchor=tk.W).grid(
            row=0, column=0, sticky=tk.W, padx=(0, 6)
        )
        from src.gui.components import LabelSlider

        self.delta_slider = LabelSlider(
            slider_row,
            variable=self.delta_c_var,
            from_=-10.0,
            to=10.0,
            resolution=0.05,
            command=self._on_delta_c_changed,
        )
        self.delta_slider.grid(row=0, column=1, sticky=tk.EW)

    def _build_flat_field_panel(self) -> None:
        self._flat_field_frame = Frame(self._mode_container, style="CardInner.TFrame")
        self._flat_field_frame.columnconfigure(0, weight=1)

        self.btn_capture_ff = Button(
            self._flat_field_frame,
            text="Capture Uniform Frame",
            variant="primary",
            command=self._on_capture_ff_clicked,
        )
        self.btn_capture_ff.grid(row=0, column=0, sticky=tk.EW, pady=(0, 6))

        self.sigma_var = tk.DoubleVar(value=self.profile.flat_field_sigma)
        slider_row = Frame(self._flat_field_frame, style="CardInner.TFrame")
        slider_row.grid(row=1, column=0, sticky=tk.EW, pady=(0, 4))
        slider_row.columnconfigure(1, weight=1)
        Label(slider_row, text="Smoothing (σ):", style="Card.TLabel", anchor=tk.W).grid(
            row=0, column=0, sticky=tk.W, padx=(0, 6)
        )
        from src.gui.components import LabelSlider

        self.sigma_slider = LabelSlider(
            slider_row,
            variable=self.sigma_var,
            from_=0.0,
            to=20.0,
            resolution=0.5,
            command=self._on_sigma_changed,
        )
        self.sigma_slider.grid(row=0, column=1, sticky=tk.EW)

        self.ff_status_lbl = Label(
            self._flat_field_frame,
            text="No uniform reference captured",
            style="CardMuted.TLabel",
            anchor=tk.W,
        )
        self.ff_status_lbl.grid(row=2, column=0, sticky=tk.EW)

    # ------------------------------------------------------------------
    # Synchronization helpers
    # ------------------------------------------------------------------

    def sync_from_profile(self) -> None:
        """Refresh all UI widgets to reflect ``self.profile``."""
        self._syncing = True
        try:
            self.enabled_var.set(bool(self.profile.enabled))
            self.mode_var.set(MODE_LABELS.get(self.profile.mode, "Gradient"))
            self.delta_c_var.set(round(float(self.profile.delta_c), 2))
            self.sigma_var.set(round(float(self.profile.flat_field_sigma), 1))

            self._refresh_profiles()

            span_c = self.profile.flat_field_half_span_c()
            if span_c is None:
                self.ff_status_lbl.configure(text="No uniform reference captured")
            else:
                self.ff_status_lbl.configure(text=f"Reference ready (±{span_c:.2f} °C)")

            self._show_active_mode_panel()
        finally:
            self._syncing = False

    def _refresh_profiles(self) -> None:
        """Show the active file: a dropdown if there are several to choose from, else a label."""
        active = self.profile.active_filepath
        paths = list_profile_paths()
        if active and active not in paths:
            paths.insert(0, active)  # loaded from another folder
        self._profile_paths = paths

        self.profile_combo.configure(values=[os.path.basename(path) for path in paths])
        if active:
            self.profile_combo.current(paths.index(active))
        else:
            self.profile_combo.set("Select a file...")
        self.profile_lbl.configure(text=os.path.basename(active) if active else "")

        several = len(paths) > 1
        for widget, shown in (
            (self._file_caption, several or bool(active)),
            (self.profile_combo, several),
            (self.profile_lbl, not several and bool(active)),
        ):
            if shown:
                widget.grid()
            else:
                widget.grid_remove()

    def set_capture_progress(self, collected: int, total: int) -> None:
        """Update flat-field capture button text during multi-frame averaging."""
        if collected < total:
            self.btn_capture_ff.configure(text=f"Capturing ({collected}/{total})...", state=tk.DISABLED)
        else:
            self.btn_capture_ff.configure(text="Capture Uniform Frame", state=tk.NORMAL)
            self.sync_from_profile()

    def _show_active_mode_panel(self) -> None:
        if self.profile.mode == "flat_field":
            self._gradient_frame.grid_forget()
            self._flat_field_frame.grid(row=0, column=0, sticky=tk.EW)
            if self._editing_canvas:
                self._set_canvas_edit_state(False)
        else:
            self._flat_field_frame.grid_forget()
            self._gradient_frame.grid(row=0, column=0, sticky=tk.EW)

    def set_canvas_edit_state(self, active: bool) -> None:
        """Enable or disable interactive canvas calibration mode and update button text."""
        self._editing_canvas = bool(active)
        self.btn_canvas_edit.configure(
            text="Done Calibrating" if self._editing_canvas else "Calibrate on Canvas",
        )
        self._on_toggle_canvas_edit(self._editing_canvas)

    def _set_canvas_edit_state(self, active: bool) -> None:
        self.set_canvas_edit_state(active)

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_enabled_toggled(self) -> None:
        if self._syncing:
            return
        self.profile.enabled = bool(self.enabled_var.get())
        self._on_profile_changed()

    def _on_profile_selected(self, _event=None) -> None:
        index = self.profile_combo.current()
        self.profile_combo.selection_clear()
        if 0 <= index < len(self._profile_paths):
            self._load_profile(self._profile_paths[index])

    def _on_mode_changed(self, _event=None) -> None:
        if self._syncing:
            return
        self.profile.mode = LABEL_TO_MODE.get(self.mode_var.get(), "gradient")
        self._show_active_mode_panel()
        self._on_profile_changed()

    def _on_canvas_edit_clicked(self) -> None:
        self._set_canvas_edit_state(not self._editing_canvas)

    def _on_live_sample_toggled(self) -> None:
        self._on_live_sample_changed(bool(self.live_sample_var.get()))

    def _on_delta_c_changed(self, _event=None) -> None:
        if self._syncing:
            return
        self.profile.delta_c = round(float(self.delta_c_var.get()), 2)
        self._on_profile_changed()

    def _on_auto_fit_plane(self) -> None:
        uncal = self._get_latest_uncalibrated()
        if uncal is None:
            self.context.event_bus.publish(
                "LOG_MESSAGE", "Calibration: No sensor frame available for Auto-Fit Plane."
            )
            return
        pa, pb, delta_c = fit_plane_to_frame(uncal)
        self.profile.mode = "gradient"
        self.profile.point_a = pa
        self.profile.point_b = pb
        self.profile.delta_c = delta_c
        self.profile.enabled = True
        self.sync_from_profile()
        self._on_profile_changed()
        self.context.event_bus.publish(
            "LOG_MESSAGE", f"Calibration: Auto-fit plane ΔT = {delta_c:+.2f} °C."
        )

    def _on_capture_ff_clicked(self) -> None:
        self._on_request_flat_field_capture()

    def _on_sigma_changed(self, _event=None) -> None:
        if self._syncing:
            return
        self.profile.flat_field_sigma = round(float(self.sigma_var.get()), 1)
        self.sync_from_profile()
        self._on_profile_changed()

    def _on_save(self) -> None:
        cal_dir = get_calibrations_dir(ensure_exists=True)
        default_name = f"calibration_{time.strftime('%Y%m%d_%H%M%S')}.npz"
        filepath = filedialog.asksaveasfilename(
            initialdir=cal_dir,
            title="Save Calibration Profile",
            initialfile=default_name,
            defaultextension=".npz",
            filetypes=(("Calibration Files", "*.npz"), ("All Files", "*.*")),
        )
        if not filepath:
            return
        try:
            saved = self.profile.save(filepath, set_as_default=True)
            self.sync_from_profile()
            self.context.event_bus.publish(
                "LOG_MESSAGE", f"Calibration saved: {os.path.basename(saved)}"
            )
        except Exception as e:
            self.context.event_bus.publish("LOG_MESSAGE", f"Failed to save calibration: {e}")

    def _on_load(self) -> None:
        cal_dir = get_calibrations_dir(ensure_exists=True)
        filepath = filedialog.askopenfilename(
            initialdir=cal_dir,
            title="Load Calibration Profile",
            filetypes=(("Calibration Files", "*.npz"), ("All Files", "*.*")),
        )
        if filepath:
            self._load_profile(filepath)

    def _load_profile(self, filepath: str) -> None:
        # A capture that ends after the load would overwrite the loaded profile.
        if self._on_cancel_flat_field_capture is not None:
            self._on_cancel_flat_field_capture()
        try:
            loaded = self.profile.load(filepath, set_as_default=True)
            self.sync_from_profile()
            self._on_profile_changed()
            self.context.event_bus.publish(
                "LOG_MESSAGE", f"Calibration loaded: {os.path.basename(loaded)}"
            )
        except Exception as e:
            self.sync_from_profile()
            self.context.event_bus.publish("LOG_MESSAGE", f"Failed to load calibration: {e}")

    def _on_reset(self) -> None:
        if self._on_cancel_flat_field_capture is not None:
            self._on_cancel_flat_field_capture()
        self.profile.reset()
        if self._editing_canvas:
            self._set_canvas_edit_state(False)
        self.sync_from_profile()
        self._on_profile_changed()
        self.context.event_bus.publish("LOG_MESSAGE", "Calibration reset.")

"""Composite slider + synchronized spinbox control."""

from __future__ import annotations

import tkinter as tk

from src.gui.components.frame import Frame
from src.gui.components.slider import Slider
from src.gui.components.spinbox import Spinbox
from src.gui.theme import PADDING


class LabelSlider(Frame):
    """A composite widget providing a standardized parameter slider.

    Combines a horizontal Scale and a Spinbox that stay synchronized.
    Provides a consistent visual API for all threshold and tuning controls.
    """

    def __init__(self, parent, variable, from_, to, resolution=1.0, command=None, **kwargs):
        kwargs.setdefault("style", "CardInner.TFrame")
        super().__init__(parent, **kwargs)
        self.variable = variable
        self.command = command
        self.resolution = resolution
        self._is_int_var = isinstance(variable, tk.IntVar)
        self._decimals = self._compute_decimals(resolution)

        # Configure layout
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=0)

        # Keep spinbox text cleanly formatted with an internal display StringVar
        self._display_var = tk.StringVar(value=self._format_value(self._safe_get()))
        self._updating_display = False

        # Build components using centralized wrappers
        self.scale = Slider(
            self,
            variable=self.variable,
            from_=from_,
            to=to,
            style="Card.Horizontal.TScale",
            command=self._round_value,
        )

        self.spinbox = Spinbox(
            self,
            textvariable=self._display_var,
            from_=from_,
            to=to,
            increment=resolution,
            width=5,
            style="Card.TSpinbox",
            command=self._on_spinbox_btn,
        )

        self._from = float(from_)
        self._to = float(to)

        # Layout
        self.scale.grid(row=0, column=0, sticky=tk.EW, padx=PADDING["slider_gap"])
        self.spinbox.grid(row=0, column=1, sticky=tk.E)

        # Keep display string synchronized when variable changes externally
        try:
            self._trace_id = self.variable.trace_add("write", self._on_var_write)
            self.bind("<Destroy>", self._on_destroy, add="+")
        except (AttributeError, tk.TclError):
            self._trace_id = None

        # Force sync on focus loss/return to ensure typed values are committed
        self.spinbox.bind("<Return>", self._on_return)
        self.spinbox.bind("<KP_Enter>", self._on_return)
        self.spinbox.bind("<FocusOut>", lambda e: self._sync_var())

    def _on_destroy(self, event: tk.Event) -> None:
        if event.widget is self and self._trace_id is not None:
            try:
                self.variable.trace_remove("write", self._trace_id)
            except (AttributeError, tk.TclError):
                pass
            self._trace_id = None

    @staticmethod
    def _compute_decimals(resolution: float) -> int:
        res_str = f"{float(resolution):.10f}".rstrip("0")
        if "." in res_str:
            return len(res_str.split(".")[-1])
        return 0

    def _safe_get(self) -> float:
        try:
            return float(self.variable.get())
        except (ValueError, tk.TclError):
            return 0.0

    def _format_value(self, val: float) -> str:
        if self._is_int_var:
            return str(int(round(val)))
        if self._decimals == 0:
            return f"{val:.1f}"
        return f"{val:.{self._decimals}f}"

    def _on_var_write(self, *_args) -> None:
        if self._updating_display or not self.winfo_exists():
            return
        try:
            val = self._safe_get()
            self._updating_display = True
            self._display_var.set(self._format_value(val))
        finally:
            self._updating_display = False

    def _round_value(self, value) -> None:
        try:
            val = self._apply_resolution_rounding(float(value))
            self._set_variable(val)
            if self.command:
                self.command(val)
        except ValueError:
            pass

    def _on_spinbox_btn(self, *args) -> None:
        self._sync_var()

    def _on_return(self, event=None) -> None:
        self._sync_var()
        self.focus_set()

    def _apply_resolution_rounding(self, val: float) -> float:
        val = max(self._from, min(self._to, val))
        if self.resolution > 0:
            val = round(val / self.resolution) * self.resolution
            val = round(val, self._decimals)
        if self._is_int_var:
            return int(round(val))
        return val

    def _set_variable(self, val) -> None:
        self._updating_display = True
        try:
            if self._is_int_var:
                ival = int(round(val))
                self.variable.set(ival)
                self._display_var.set(str(ival))
            else:
                self.variable.set(val)
                self._display_var.set(self._format_value(float(val)))
        finally:
            self._updating_display = False

    def _sync_var(self) -> None:
        try:
            raw = self.spinbox.get()
            val = self._apply_resolution_rounding(float(raw))
            self._set_variable(val)
            if self.command:
                self.command(val)
        except ValueError:
            # Revert invalid typed text to current variable value
            self._display_var.set(self._format_value(self._safe_get()))

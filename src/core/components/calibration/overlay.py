"""Interactive canvas overlay for dragging gradient calibration handles A and B."""
from __future__ import annotations

import math
import tkinter as tk
from typing import Callable, Optional, Tuple

import numpy as np

from src.core.components.calibration.model import (
    CalibrationProfile,
    sample_patch_delta_c,
    sample_patch_temp_c,
)
from src.utils.hud import HUDEngine, LAYER_TOP

HANDLE_A_COLOR = "#38BDF8"   # sky cyan
HANDLE_B_COLOR = "#FB923C"   # warm orange
LINE_COLOR     = "#F8FAFC"   # crisp white
LABEL_BG       = (15, 23, 42, 185)
LABEL_FONT     = ("Helvetica", 10, "bold")
HANDLE_RADIUS  = 8           # visual radius in canvas px
HIT_RADIUS     = 16          # hit-test radius in canvas px


class CalibrationOverlay:
    """Renders draggable A -> B gradient handles on the thermal canvas."""

    def __init__(
        self,
        context,
        profile: CalibrationProfile,
        on_profile_changed: Callable[[], None],
    ) -> None:
        self.context = context
        self.profile = profile
        self._on_profile_changed = on_profile_changed

        self.editing: bool = False
        self.live_sample: bool = True

        self._canvas: Optional[tk.Canvas] = None
        self._hud: Optional[HUDEngine] = None
        self._bind_ids: list[tuple[str, str]] = []
        self._overlay_ids: list[int] = []
        self._dragging: Optional[str] = None  # 'a' | 'b' | None

        self._uncalibrated_16bit: Optional[np.ndarray] = None
        self._bbox: Optional[Tuple[int, int, int, int]] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_editing(self, enabled: bool) -> None:
        """Toggle interactive calibration mode on the canvas."""
        enabled = bool(enabled)
        if self.editing == enabled:
            return
        self.editing = enabled
        self._dragging = None

        if enabled:
            self.context.state["canvas_interaction_owner"] = "calibration"
            self.redraw()
        else:
            if self.context.state.get("canvas_interaction_owner") == "calibration":
                self.context.state["canvas_interaction_owner"] = None
            self.clear()

    def on_hud_draw(self, hud_context: dict) -> None:
        """Called by HUD_DRAW after each frame is placed on the canvas."""
        canvas = hud_context.get("canvas")
        bbox = hud_context.get("bbox")
        raw_payload = hud_context.get("raw_payload")

        if canvas is None or bbox is None or raw_payload is None:
            return

        uncal = raw_payload.get("uncalibrated_16bit")
        if uncal is None:
            uncal = raw_payload.get("16bit")
        if uncal is None:
            return

        self._uncalibrated_16bit = uncal
        self._bbox = bbox

        if self._hud is None or self._hud.canvas is not canvas:
            self._hud = HUDEngine(canvas)
        self._bind_canvas(canvas)
        self._hud.set_sensor_mapping(bbox, uncal.shape)

        if self.editing and self.profile.mode == "gradient":
            self.redraw()
        else:
            self.clear()

    def clear(self) -> None:
        """Remove all calibration overlay items from the canvas."""
        if self._canvas is not None:
            for item_id in self._overlay_ids:
                try:
                    self._canvas.delete(item_id)
                except tk.TclError:
                    pass
        self._overlay_ids.clear()
        if self._hud is not None:
            self._hud.clear(layer=LAYER_TOP)

    def cleanup(self) -> None:
        """Unbind canvas events and release interaction ownership."""
        self.set_editing(False)
        self._unbind_canvas()

    # ------------------------------------------------------------------
    # Canvas binding
    # ------------------------------------------------------------------

    def _bind_canvas(self, canvas: tk.Canvas) -> None:
        if self._canvas is canvas:
            return
        self._unbind_canvas()
        self._canvas = canvas
        self._bind_ids = [
            ("<ButtonPress-1>",   canvas.bind("<ButtonPress-1>",   self._on_press,   add="+")),
            ("<B1-Motion>",       canvas.bind("<B1-Motion>",       self._on_drag,    add="+")),
            ("<ButtonRelease-1>", canvas.bind("<ButtonRelease-1>", self._on_release, add="+")),
        ]

    def _unbind_canvas(self) -> None:
        if self._canvas is None:
            return
        for seq, funcid in self._bind_ids:
            try:
                self._canvas.unbind(seq, funcid)
            except tk.TclError:
                pass
        self._bind_ids = []
        self._canvas = None

    # ------------------------------------------------------------------
    # Coordinate helpers
    # ------------------------------------------------------------------

    def _canvas_to_clamped_sensor(self, cx: float, cy: float) -> Optional[Tuple[float, float]]:
        """Map canvas coords to sensor coords, clamped to valid sensor bounds."""
        if self._hud is None or self._uncalibrated_16bit is None:
            return None
        mapper = self._hud.mapper
        if not mapper.image_bbox or not mapper.sensor_shape:
            return None
        x1, y1, _, _ = mapper.image_bbox
        h, w = mapper.sensor_shape
        sx = (cx - x1) / max(mapper.scale_x, 1e-6) - 0.5
        sy = (cy - y1) / max(mapper.scale_y, 1e-6) - 0.5
        sx = max(0.0, min(sx, float(w - 1)))
        sy = max(0.0, min(sy, float(h - 1)))
        return sx, sy

    # ------------------------------------------------------------------
    # Mouse handlers
    # ------------------------------------------------------------------

    def _on_press(self, event: tk.Event) -> None:
        if not self.editing or self.profile.mode != "gradient" or self._hud is None:
            return
        mapper = self._hud.mapper
        if not mapper.image_bbox:
            return

        ax, ay = mapper.sensor_to_canvas(*self.profile.point_a)
        bx, by = mapper.sensor_to_canvas(*self.profile.point_b)
        da = math.hypot(event.x - ax, event.y - ay)
        db = math.hypot(event.x - bx, event.y - by)

        if da <= HIT_RADIUS and da <= db:
            self._dragging = "a"
            return
        if db <= HIT_RADIUS:
            self._dragging = "b"
            return

        # Clicking anywhere inside the image starts a fresh A -> B drag
        x1, y1, x2, y2 = mapper.image_bbox
        if x1 <= event.x <= x2 and y1 <= event.y <= y2:
            pt = self._canvas_to_clamped_sensor(event.x, event.y)
            if pt is not None:
                self.profile.point_a = pt
                self.profile.point_b = pt
                self._dragging = "b"
                self.redraw()

    def _on_drag(self, event: tk.Event) -> None:
        if not self.editing or self._dragging is None:
            return
        pt = self._canvas_to_clamped_sensor(event.x, event.y)
        if pt is None:
            return

        if self._dragging == "a":
            self.profile.point_a = pt
        else:
            self.profile.point_b = pt

        if self.live_sample and self._uncalibrated_16bit is not None:
            pa = self.profile.point_a
            pb = self.profile.point_b
            if math.hypot(pb[0] - pa[0], pb[1] - pa[1]) >= 2.0:
                self.profile.delta_c = sample_patch_delta_c(self._uncalibrated_16bit, pa, pb)
                self.profile.enabled = True

        self._on_profile_changed()
        self.redraw()

    def _on_release(self, _event: tk.Event) -> None:
        self._dragging = None

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def redraw(self) -> None:
        """Draw the A -> B gradient line, handles, and temperature readouts."""
        self.clear()
        if not self.editing or self.profile.mode != "gradient":
            return
        if self._canvas is None or self._hud is None or not self._hud.mapper.image_bbox:
            return

        canvas = self._canvas
        hud = self._hud
        pa = self.profile.point_a
        pb = self.profile.point_b
        ax, ay = hud.sensor_to_canvas(*pa)
        bx, by = hud.sensor_to_canvas(*pb)

        # Dark backing line for contrast on bright colormaps
        self._overlay_ids.append(
            canvas.create_line(ax, ay, bx, by, fill="#0F172A", width=4, capstyle=tk.ROUND)
        )
        self._overlay_ids.append(
            canvas.create_line(
                ax, ay, bx, by,
                fill=LINE_COLOR,
                width=2,
                dash=(6, 4),
                arrow=tk.LAST,
                arrowshape=(10, 12, 5),
            )
        )

        # Midpoint tick (zero-offset reference)
        mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
        self._overlay_ids.append(
            canvas.create_oval(
                mx - 3, my - 3, mx + 3, my + 3,
                fill=LINE_COLOR,
                outline="#0F172A",
                width=1,
            )
        )

        # Circular handles A and B
        r = HANDLE_RADIUS
        for cx, cy, color, tag in ((ax, ay, HANDLE_A_COLOR, "A"), (bx, by, HANDLE_B_COLOR, "B")):
            self._overlay_ids.append(
                canvas.create_oval(
                    cx - r, cy - r, cx + r, cy + r,
                    fill=color,
                    outline="#0F172A",
                    width=2,
                )
            )
            self._overlay_ids.append(
                canvas.create_text(
                    cx, cy,
                    text=tag,
                    fill="#0F172A",
                    font=("Helvetica", 8, "bold"),
                )
            )

        # Smart labels with uncalibrated patch temperatures
        if self._uncalibrated_16bit is not None:
            t_a = sample_patch_temp_c(self._uncalibrated_16bit, pa)
            t_b = sample_patch_temp_c(self._uncalibrated_16bit, pb)
            text_a = f"A: {t_a:.1f} °C"
            text_b = f"B: {t_b:.1f} °C (Δ {self.profile.delta_c:+.2f} °C)"
        else:
            text_a = "A"
            text_b = f"B (Δ {self.profile.delta_c:+.2f} °C)"

        hud.draw_sensor_smart_text(
            int(round(pa[0])), int(round(pa[1])),
            text=text_a,
            color=HANDLE_A_COLOR,
            font=LABEL_FONT,
            bg_color=LABEL_BG,
            offset=14,
            layer=LAYER_TOP,
        )
        hud.draw_sensor_smart_text(
            int(round(pb[0])), int(round(pb[1])),
            text=text_b,
            color=HANDLE_B_COLOR,
            font=LABEL_FONT,
            bg_color=LABEL_BG,
            offset=14,
            layer=LAYER_TOP,
        )

        # Keep vector handles raised above other canvas items
        for item_id in self._overlay_ids:
            try:
                canvas.tag_raise(item_id)
            except tk.TclError:
                pass

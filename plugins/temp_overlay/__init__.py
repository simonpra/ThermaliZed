import cv2
import tkinter as tk
from typing import Callable, Optional

from src.core.components.controls.base import BaseControlFrame
from src.core.plugin_base import SystemComponent
from src.gui.components import Checkbox
from src.utils.functions import to_degrees_c
from src.utils.hud import HUDEngine, LAYER_MAIN


PARAM_VISIBLE_KEY = "overlay_minmax_visible"


class TempOverlayControls(BaseControlFrame):
    """Sidebar control card for toggling the min/max temperature overlay."""

    def __init__(
        self,
        parent,
        context,
        on_toggle: Optional[Callable[[], None]] = None,
        **kwargs,
    ):
        super().__init__(parent, context=context, **kwargs)
        self._on_toggle = on_toggle

        if PARAM_VISIBLE_KEY not in self.params:
            self.params[PARAM_VISIBLE_KEY] = True

        self.visible_var = tk.BooleanVar(value=bool(self.params[PARAM_VISIBLE_KEY]))

        self.add_section_header(
            0,
            "Min / Max",
            icon="layers",
            right_widget=lambda h: Checkbox(
                h,
                text="Show",
                variable=self.visible_var,
                command=self._on_visibility_toggled,
            ),
            divider=False,
            collapsible=False,
        )

    def _on_visibility_toggled(self) -> None:
        self.params[PARAM_VISIBLE_KEY] = bool(self.visible_var.get())
        if self._on_toggle is not None:
            self._on_toggle()


class PluginClass(SystemComponent):
    """
    Temperature-overlay plugin.

    Draws crosshairs and smart labels at the MIN / MAX temperature spots
    using HUDEngine so labels never bleed off the canvas edge and memory is
    managed automatically.
    """

    def __init__(self):
        super().__init__()
        self.context = None
        self.ui: Optional[TempOverlayControls] = None
        # HUDEngine instance — created once the canvas is available.
        self._hud: Optional[HUDEngine] = None
        # Keep a snapshot of the last draw args so update() can redraw.
        self._last_draw_args = None

    def on_load(self, context):
        self.context = context
        params = self.context.state.get('params')
        if isinstance(params, dict) and PARAM_VISIBLE_KEY not in params:
            params[PARAM_VISIBLE_KEY] = True
        if hasattr(self.context, 'event_bus'):
            # Draw HUD after the canvas image has been placed at its final position
            self.context.event_bus.subscribe('HUD_DRAW', self._on_hud_draw)

    def on_unload(self, context):
        if hasattr(context, 'event_bus'):
            context.event_bus.unsubscribe('HUD_DRAW', self._on_hud_draw)
        if self._hud is not None:
            self._hud.clear(layer=LAYER_MAIN)

    def get_ui(self, parent_widget, zone):
        if zone == 'left_sidebar':
            self.ui = TempOverlayControls(
                parent_widget,
                self.context,
                on_toggle=self.update,
            )
            return self.ui
        return None

    def _is_visible(self) -> bool:
        if self.context is None:
            return True
        params = self.context.state.get('params', {})
        return bool(params.get(PARAM_VISIBLE_KEY, True))

    # ------------------------------------------------------------------
    # Pipeline callback
    # ------------------------------------------------------------------

    def _on_hud_draw(self, hud_context: dict):
        """
        HUD_DRAW callback — fired by the renderer *after* the canvas
        image is placed/repositioned.

        Parameters
        ----------
        hud_context : dict
            Contains ``'canvas'``, ``'bbox'``, and ``'raw_payload'``.
        """
        canvas      = hud_context.get('canvas')
        bbox        = hud_context.get('bbox')
        raw_payload = hud_context.get('raw_payload')

        if not canvas or not bbox or not raw_payload:
            return

        raw_16bit = raw_payload.get('16bit')
        if raw_16bit is None:
            return

        self._last_draw_args = (canvas, bbox, raw_16bit)
        self._draw(*self._last_draw_args)

    # ------------------------------------------------------------------
    # Update hook — re-draws the last frame
    # ------------------------------------------------------------------

    def update(self):
        """Trigger a redraw using the most recently cached args."""
        if self._last_draw_args is not None:
            self._draw(*self._last_draw_args)
        elif self._hud is not None and not self._is_visible():
            self._hud.clear(layer=LAYER_MAIN)

    # ------------------------------------------------------------------
    # Internal drawing implementation
    # ------------------------------------------------------------------

    def _draw(self, canvas: tk.Canvas, bbox: tuple, raw_16bit) -> None:
        """Perform the full HUD draw pass for one frame."""

        # Lazy-init or re-init the HUDEngine if the canvas changed
        if self._hud is None or self._hud.canvas is not canvas:
            self._hud = HUDEngine(canvas)
            # Register update() as the draw-fn so resize triggers a redraw
            self._hud.finalize(self.update)

        hud = self._hud
        hud.clear(layer=LAYER_MAIN)

        if not self._is_visible():
            return

        # Configure sensor mapping from the image bounding box
        hud.set_sensor_mapping(bbox, raw_16bit.shape)

        # Compute min / max temperature values
        min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(raw_16bit)
        min_temp_c = to_degrees_c(min_val)
        max_temp_c = to_degrees_c(max_val)

        # Draw MAX hotspot — red crosshair + smart label
        hud.draw_sensor_crosshair(max_loc[0], max_loc[1], color="red", layer=LAYER_MAIN)
        hud.draw_sensor_smart_text(
            max_loc[0], max_loc[1],
            text=f"MAX: {max_temp_c:.1f} °C",
            color="red",
            bg_color="black",
            layer=LAYER_MAIN,
        )

        # Draw MIN coldspot — cyan crosshair + smart label
        hud.draw_sensor_crosshair(min_loc[0], min_loc[1], color="#00FFFF", layer=LAYER_MAIN)
        hud.draw_sensor_smart_text(
            min_loc[0], min_loc[1],
            text=f"MIN: {min_temp_c:.1f} °C",
            color="#00FFFF",
            bg_color="black",
            layer=LAYER_MAIN,
        )

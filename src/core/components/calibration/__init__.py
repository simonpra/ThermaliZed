"""Built-in radiometric calibration component.

Auto-discovered by ``AppContext._load_core_components()``.
Subscribes to ``CALIBRATION_PIPELINE`` (upstream of normalization & temperature
readouts) and ``HUD_DRAW`` (for interactive gradient handles on the canvas).
"""
from __future__ import annotations

import os
import tkinter as tk
from typing import Optional

import numpy as np

from src.core.components.calibration.model import CalibrationProfile
from src.core.components.calibration.overlay import CalibrationOverlay
from src.core.components.calibration.ui import CalibrationFrame
from src.core.plugin_base import SystemComponent

FLAT_FIELD_LIVE_FRAMES = 8
FLAT_FIELD_TIMEOUT_MS = 5000


class PluginClass(SystemComponent):
    """Core calibration component (Gradient & Flat-Field)."""

    ui_order = 100  # Mount at the bottom of the sidebar after other cards

    def __init__(self) -> None:
        super().__init__()
        self.context = None
        self.profile = CalibrationProfile()
        self.overlay: Optional[CalibrationOverlay] = None
        self.ui: Optional[CalibrationFrame] = None

        self._latest_uncalibrated: Optional[np.ndarray] = None
        self._ff_capture_target: int = 0
        self._ff_capture_buffer: list[np.ndarray] = []
        self._ff_timeout_id = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def on_load(self, context) -> None:
        self.context = context
        self.overlay = CalibrationOverlay(
            context=context,
            profile=self.profile,
            on_profile_changed=self._notify_profile_changed,
        )

        # Auto-load last saved/loaded calibration from <app_root>/calibrations/
        loaded = self.profile.auto_load_default()
        if loaded is not None:
            self._bump_revision()
            context.event_bus.publish(
                "LOG_MESSAGE",
                f"Calibration auto-loaded: {os.path.basename(loaded)}",
            )

        context.register_service("calibration", self)
        context.event_bus.subscribe("CALIBRATION_PIPELINE", self._on_calibration_pipeline)
        context.event_bus.subscribe("HUD_DRAW", self._on_hud_draw)
        context.event_bus.subscribe(
            "EXIT_CALIBRATION_MODE_REQUEST", self._on_exit_calibration_mode_request
        )
        context.event_bus.subscribe("CAMERA_STATE_CHANGED", self._on_camera_state_changed)

    def on_unload(self, context) -> None:
        context.event_bus.unsubscribe("CALIBRATION_PIPELINE", self._on_calibration_pipeline)
        context.event_bus.unsubscribe("HUD_DRAW", self._on_hud_draw)
        context.event_bus.unsubscribe(
            "EXIT_CALIBRATION_MODE_REQUEST", self._on_exit_calibration_mode_request
        )
        context.event_bus.unsubscribe("CAMERA_STATE_CHANGED", self._on_camera_state_changed)
        self._cancel_flat_field_capture()
        if self.overlay is not None:
            self.overlay.cleanup()
            self.overlay = None

    def get_ui(self, parent_widget, zone):
        if zone == "left_sidebar":
            self.ui = CalibrationFrame(
                parent_widget,
                context=self.context,
                profile=self.profile,
                on_profile_changed=self._notify_profile_changed,
                on_toggle_canvas_edit=self._on_toggle_canvas_edit,
                on_live_sample_changed=self._on_live_sample_changed,
                on_request_flat_field_capture=self._request_flat_field_capture,
                on_cancel_flat_field_capture=self._cancel_flat_field_capture,
                get_latest_uncalibrated=self._get_latest_uncalibrated,
            )
            return self.ui
        return None

    # ------------------------------------------------------------------
    # Pipeline & HUD callbacks
    # ------------------------------------------------------------------

    def _on_calibration_pipeline(
        self,
        raw_thermal_16bit: np.ndarray,
        raw: Optional[np.ndarray] = None,
    ) -> Optional[np.ndarray]:
        uncal = raw if raw is not None else raw_thermal_16bit
        self._latest_uncalibrated = uncal

        # Handle ongoing multi-frame flat-field capture
        if self._ff_capture_target > 0 and self._is_frozen():
            # A snapshot / recording frame must never be mixed into a live capture
            self._cancel_flat_field_capture("a frozen frame was loaded")
        elif self._ff_capture_target > 0:
            self._ff_capture_buffer.append(uncal.copy())
            collected = len(self._ff_capture_buffer)
            target = self._ff_capture_target
            if collected >= target:
                frames = self._ff_capture_buffer
                self._ff_capture_buffer = []
                self._ff_capture_target = 0
                self._cancel_capture_timer()
                self._finalize_flat_field(frames)
            elif self.ui is not None:
                self.ui.set_capture_progress(collected, target)

        if not self.profile.enabled:
            return None
        return self.profile.apply(raw_thermal_16bit)

    def _on_hud_draw(self, hud_context: dict) -> None:
        if self.overlay is not None:
            self.overlay.on_hud_draw(hud_context)

    # ------------------------------------------------------------------
    # Coordination helpers
    # ------------------------------------------------------------------

    def _bump_revision(self) -> None:
        if self.context is None:
            return
        params = self.context.state.get("params")
        if isinstance(params, dict):
            params["calibration_rev"] = int(params.get("calibration_rev", 0)) + 1

    def _notify_profile_changed(self) -> None:
        self._bump_revision()
        if self.ui is not None:
            self.ui.sync_from_profile()
        if self.overlay is not None and self.overlay.editing:
            self.overlay.redraw()

    def _on_toggle_canvas_edit(self, active: bool) -> None:
        if self.overlay is not None:
            self.overlay.set_editing(active)

    def _on_exit_calibration_mode_request(self, _data=None) -> None:
        if self.ui is not None and self.ui.winfo_exists():
            self.ui.set_canvas_edit_state(False)
        elif self.overlay is not None:
            self.overlay.set_editing(False)

    def _on_live_sample_changed(self, enabled: bool) -> None:
        if self.overlay is not None:
            self.overlay.live_sample = bool(enabled)

    def _is_frozen(self) -> bool:
        return (
            self.context is not None
            and self.context.state.get("frozen_frame_data") is not None
        )

    def _get_latest_uncalibrated(self) -> Optional[np.ndarray]:
        """The displayed sensor frame, or ``None``.

        Imported CSV/Excel files skip the calibration pipeline, so the cached frame would
        be the one shown before the import.
        """
        frozen = self.context.state.get("frozen_frame_data")
        if isinstance(frozen, dict) and frozen.get("source") == "import":
            return None
        return self._latest_uncalibrated

    def _has_live_frame(self) -> bool:
        if not self.context.state.get("camera_connected", False):
            return False
        camera = self.context.get_service("camera")
        return camera is not None and camera.get_latest_frame() is not None

    def _request_flat_field_capture(self) -> None:
        if self.context is None:
            return
        if self._is_frozen():
            self._cancel_flat_field_capture()
            uncalibrated = self._get_latest_uncalibrated()
            if uncalibrated is None:
                self.context.event_bus.publish(
                    "LOG_MESSAGE", "Calibration: No sensor frame available to capture."
                )
                return
            self._finalize_flat_field([uncalibrated.copy()])
            return

        if not self._has_live_frame():
            self.context.event_bus.publish(
                "LOG_MESSAGE", "Calibration: No live frame available to capture."
            )
            return

        # Live camera: average FLAT_FIELD_LIVE_FRAMES consecutive frames
        self._cancel_capture_timer()
        self._ff_capture_buffer = []
        self._ff_capture_target = FLAT_FIELD_LIVE_FRAMES
        if self.ui is not None:
            self.ui.set_capture_progress(0, FLAT_FIELD_LIVE_FRAMES)
        root = getattr(self.context, "root", None)
        if root is not None:
            self._ff_timeout_id = root.after(FLAT_FIELD_TIMEOUT_MS, self._on_capture_timeout)

    def _on_capture_timeout(self) -> None:
        self._ff_timeout_id = None
        self._cancel_flat_field_capture("timed out waiting for frames")

    def _on_camera_state_changed(self, connected: bool) -> None:
        if not connected:
            self._cancel_flat_field_capture("camera disconnected")

    def _cancel_capture_timer(self) -> None:
        if self._ff_timeout_id is None:
            return
        try:
            self.context.root.after_cancel(self._ff_timeout_id)
        except tk.TclError:
            pass
        self._ff_timeout_id = None

    def _cancel_flat_field_capture(self, reason: Optional[str] = None) -> None:
        """Abort a running live capture and restore the capture button."""
        self._cancel_capture_timer()
        if self._ff_capture_target == 0:
            return
        self._ff_capture_buffer = []
        self._ff_capture_target = 0
        if self.ui is not None and self.ui.winfo_exists():
            self.ui.set_capture_progress(FLAT_FIELD_LIVE_FRAMES, FLAT_FIELD_LIVE_FRAMES)
        if reason:
            self.context.event_bus.publish(
                "LOG_MESSAGE", f"Calibration: Capture cancelled ({reason})."
            )

    def _finalize_flat_field(self, frames: list[np.ndarray]) -> None:
        self.profile.capture_flat_field(frames)
        self.profile.mode = "flat_field"
        self.profile.enabled = True
        self._bump_revision()
        if self.ui is not None:
            self.ui.set_capture_progress(len(frames), len(frames))
        span_c = self.profile.flat_field_half_span_c()
        span_str = f" (±{span_c:.2f} °C)" if span_c is not None else ""
        self.context.event_bus.publish(
            "LOG_MESSAGE",
            f"Calibration: Captured flat-field from {len(frames)} frame(s){span_str}.",
        )

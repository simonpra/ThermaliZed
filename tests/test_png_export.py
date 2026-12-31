"""Unit tests for core Save as PNG export and canvas overlay compositing."""

from __future__ import annotations

import os
import tempfile
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageTk

from src.core.components.hud import HudOverlay
from src.core.components.overlay.gradient_overlay import GradientOverlay
from src.core.components.recorder.ui import PlaybackOverlay
from src.core.components.snapshot import SnapshotFrame
from src.core.components.snapshot.png_export import render_export_image
from src.core.events import EventBus
from src.gui.theme import apply_theme
from src.utils.hud import HUDEngine, LAYER_MAIN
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


class _MiniContext:
    def __init__(self, canvas: tk.Canvas | None = None):
        self.event_bus = EventBus()
        self.state: dict = {"params": {"colormap_index": 0, "gamma": 1.0, "alpha": 1.0}}
        self._services: dict = {}
        if canvas is not None:
            self._services["renderer_canvas"] = canvas

    def get_service(self, name: str):
        return self._services.get(name)


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestPngExport(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry("420x320+0+0")
        apply_theme(self.root)
        self.canvas = tk.Canvas(self.root, width=400, height=300, bg="black", highlightthickness=0)
        self.canvas.pack()
        self.root.update_idletasks()
        self.root.update()
        self.ctx = _MiniContext(canvas=self.canvas)
        self._photos: list = []

    def tearDown(self):
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def _put_base_heatmap(self, rgb: np.ndarray, cx: int = 200, cy: int = 150) -> tuple[int, tuple[int, int, int, int]]:
        photo = ImageTk.PhotoImage(Image.fromarray(rgb, mode="RGB"), master=self.canvas)
        self._photos.append(photo)
        image_id = self.canvas.create_image(cx, cy, image=photo, anchor=tk.CENTER)
        self.root.update_idletasks()
        bbox = self.canvas.bbox(image_id)
        self.ctx.state["rendered_frame"] = {
            "rgb": rgb,
            "bbox": bbox,
            "image_id": image_id,
        }
        return image_id, bbox

    def test_returns_none_when_no_rendered_frame(self):
        self.assertIsNone(render_export_image(self.ctx, include_overlays=False))
        self.assertIsNone(render_export_image(self.ctx, include_overlays=True))

    def test_clean_export_matches_rendered_rgb_and_ignores_overlays(self):
        # Solid blue 320x240 heatmap centered in 400x300 canvas
        rgb = np.zeros((240, 320, 3), dtype=np.uint8)
        rgb[:, :] = (20, 80, 200)
        self._put_base_heatmap(rgb)

        # Add a bright red rectangle directly over the center of the canvas
        self.canvas.create_rectangle(150, 100, 250, 200, fill="red", outline="yellow", width=2)

        img = render_export_image(self.ctx, include_overlays=False)
        self.assertIsNotNone(img)
        self.assertEqual(img.mode, "RGB")
        self.assertEqual(img.size, (320, 240))
        arr = np.array(img)
        np.testing.assert_array_equal(arr, rgb)

    def test_overlay_export_composites_hud_engine_items_and_crops_in_bounds(self):
        # Solid dark slate 320x240 heatmap centered in 400x300 canvas -> bbox (40, 30, 360, 270)
        rgb = np.full((240, 320, 3), (10, 20, 30), dtype=np.uint8)
        _, bbox = self._put_base_heatmap(rgb)

        hud = HUDEngine(self.canvas)
        hud.set_sensor_mapping(bbox, (192, 256))
        # Draw a bright red crosshair and label near the center (all inside bbox)
        hud.draw_sensor_crosshair(128, 96, color="#FF0000", gap=3, arm=15, width=3, layer=LAYER_MAIN)
        hud.draw_sensor_smart_text(
            128, 96,
            text="MAX: 42.0 °C",
            color="#00FF00",
            bg_color=(0, 0, 0, 200),
            layer=LAYER_MAIN,
        )
        # Also draw a dashed arrow line + oval inside bbox (calibration-style)
        self.canvas.create_line(
            80, 80, 160, 120,
            fill="#FFFFFF", width=2, dash=(6, 4), arrow=tk.LAST, arrowshape=(10, 12, 5)
        )
        self.canvas.create_oval(74, 74, 86, 86, fill="#38BDF8", outline="#0F172A", width=2)
        self.root.update_idletasks()

        img = render_export_image(self.ctx, include_overlays=True)
        self.assertIsNotNone(img)
        # Because all overlays are inside bbox, output crops cleanly to (320, 240)
        self.assertEqual(img.size, (320, 240))

        arr = np.array(img)
        # Crosshair arm pixels (red) must be present in exported image
        red_mask = (arr[:, :, 0] > 220) & (arr[:, :, 1] < 30) & (arr[:, :, 2] < 30)
        self.assertGreater(int(red_mask.sum()), 20)
        # Handle oval (sky cyan #38BDF8 -> RGB 56, 189, 248) must be present
        cyan_mask = (arr[:, :, 2] > 220) & (arr[:, :, 1] > 160) & (arr[:, :, 0] < 90)
        self.assertGreater(int(cyan_mask.sum()), 20)

    def test_overlay_export_keeps_full_canvas_when_gradient_overlay_extends_outside_bbox(self):
        # Centered 320x240 heatmap in 400x300 canvas -> bbox (40, 30, 360, 270)
        rgb = np.full((240, 320, 3), (40, 60, 80), dtype=np.uint8)
        self._put_base_heatmap(rgb)

        # GradientOverlay sits at (x=12, y=12, anchor='ne') -> right edge 388 > 360 & top 12 < 30
        ov = GradientOverlay(context=self.ctx, x=12, y=12, anchor="ne")
        ov.show(self.canvas)
        self.root.update_idletasks()

        img = render_export_image(self.ctx, include_overlays=True)
        self.assertIsNotNone(img)
        # Full canvas preserved so GradientOverlay is not clipped
        self.assertEqual(img.size, (400, 300))

        arr = np.array(img)
        # GradientOverlay card area (top-right inside canvas, e.g. x=280..380, y=20..220)
        # should be non-black because it contains the rendered color bar and tinted glass.
        card_region = arr[18:230, 280:384]
        self.assertGreater(int(card_region.max()), 150)

    def test_overlay_export_renders_hud_window_and_excludes_playback_controls(self):
        # Show HudOverlay BEFORE creating the base heatmap to verify embedded
        # Tk windows always composite above canvas image items.
        hud_ov = HudOverlay()
        hud_ov.show(self.canvas)
        hud_ov.update({"fps": 29.5, "colormap_name": "Inferno", "min_c": 20.0, "max_c": 35.0})

        rgb = np.full((240, 320, 3), (15, 25, 45), dtype=np.uint8)
        self._put_base_heatmap(rgb)

        # Show PlaybackOverlay at bottom-right (must be excluded)
        dummy_ctrl = SimpleNamespace(player=None)
        playback_ov = PlaybackOverlay(dummy_ctrl)
        playback_ov.show(self.canvas)
        self.root.update_idletasks()

        try:
            img = render_export_image(self.ctx, include_overlays=True)
            self.assertIsNotNone(img)
            arr = np.array(img)

            # Top-left HUD area overlapping the heatmap (y=40..100, x=45..140)
            # must contain bright white HUD text rendered above the base heatmap.
            hud_over_heatmap = arr[40:100, 45:140]
            self.assertGreater(int((hud_over_heatmap > 200).sum()), 20)

            # Bottom-right corner outside bbox (e.g. x=365..395, y=275..295) should stay pure black
            # because PlaybackOverlay is excluded from PNG export
            br_corner = arr[275:295, 365:395]
            self.assertEqual(int(br_corner.max()), 0)
        finally:
            playback_ov.hide()
            hud_ov.hide()

    def test_snapshot_frame_save_png_button_checkbox_and_event(self):
        logs: list[str] = []
        self.ctx.event_bus.subscribe("LOG_MESSAGE", logs.append)

        panel = SnapshotFrame(self.root, self.ctx)
        panel.pack()
        self.root.update_idletasks()

        try:
            # Default checkbox state syncs to params
            self.assertTrue(panel.include_overlays_var.get())
            self.assertTrue(self.ctx.state["params"]["png_include_overlays"])

            # Toggle checkbox off
            panel.include_overlays_var.set(False)
            panel._on_include_overlays_toggled()
            self.assertFalse(self.ctx.state["params"]["png_include_overlays"])

            # Attempt export with no frame -> logs error cleanly
            panel._save_png()
            self.assertTrue(any("No rendered frame" in msg for msg in logs))

            # Render a frozen frame and export via SAVE_PNG_REQUEST
            rgb = np.zeros((192, 256, 3), dtype=np.uint8)
            rgb[:, :] = (12, 180, 90)
            self.ctx.state["frozen_frame_data"] = {"frame": None, "width": 256, "height": 384, "stride": 512, "timestamp": 1.0}
            self._put_base_heatmap(rgb)

            with tempfile.TemporaryDirectory() as tmpdir:
                out_path = os.path.join(tmpdir, "exported.png")
                with patch("src.core.components.snapshot.filedialog.asksaveasfilename", return_value=out_path):
                    self.ctx.event_bus.publish("SAVE_PNG_REQUEST")

                self.assertTrue(os.path.exists(out_path))
                with Image.open(out_path) as saved:
                    self.assertEqual(saved.format, "PNG")
                    self.assertEqual(saved.size, (256, 192))
                    self.assertEqual(saved.getpixel((10, 10)), (12, 180, 90))
                self.assertTrue(any("Saved PNG" in msg for msg in logs))
        finally:
            panel.cleanup()
            # Ensure unsubscribed after cleanup
            with patch("src.core.components.snapshot.filedialog.asksaveasfilename") as mock_dlg:
                self.ctx.event_bus.publish("SAVE_PNG_REQUEST")
                mock_dlg.assert_not_called()


if __name__ == "__main__":
    unittest.main()

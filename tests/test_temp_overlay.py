"""Unit tests for the min/max temperature overlay plugin and visibility checkbox."""

from __future__ import annotations

import tkinter as tk
import unittest
from types import SimpleNamespace

import numpy as np

from plugins.temp_overlay import (
    PARAM_VISIBLE_KEY,
    PluginClass as TempOverlayPlugin,
    TempOverlayControls,
)
from src.core.events import EventBus
from src.gui.theme import apply_theme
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


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestTempOverlayPlugin(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        apply_theme(self.root)
        self.canvas = tk.Canvas(self.root, width=320, height=240)
        self.context = SimpleNamespace(
            event_bus=EventBus(),
            state={"params": {}},
        )
        self.plugin = TempOverlayPlugin()
        self.plugin.on_load(self.context)

        self.raw_16bit = np.full((192, 256), 19000, dtype=np.uint16)
        self.raw_16bit[10, 20] = 18000  # min
        self.raw_16bit[100, 150] = 21000  # max

    def tearDown(self):
        self.plugin.on_unload(self.context)
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def _emit_hud_draw(self):
        self.context.event_bus.publish(
            "HUD_DRAW",
            {
                "canvas": self.canvas,
                "bbox": (10, 10, 266, 202),
                "raw_payload": {"16bit": self.raw_16bit},
            },
        )

    def test_defaults_visible_and_creates_sidebar_controls(self):
        self.assertTrue(self.context.state["params"][PARAM_VISIBLE_KEY])
        self.assertIsNone(self.plugin.get_ui(self.root, "main_content"))

        ui = self.plugin.get_ui(self.root, "left_sidebar")
        self.assertIsInstance(ui, TempOverlayControls)
        self.assertTrue(ui.visible_var.get())

    def test_checkbox_toggles_overlay_visibility_immediately(self):
        ui = self.plugin.get_ui(self.root, "left_sidebar")

        # Initial draw renders min/max crosshairs + labels
        self._emit_hud_draw()
        drawn_count = len(self.canvas.find_all())
        self.assertGreater(drawn_count, 0)

        # Uncheck -> clears immediately without needing a new frame
        ui.visible_var.set(False)
        ui._on_visibility_toggled()
        self.assertFalse(self.context.state["params"][PARAM_VISIBLE_KEY])
        self.assertEqual(len(self.canvas.find_all()), 0)

        # Subsequent frames while unchecked remain hidden
        self._emit_hud_draw()
        self.assertEqual(len(self.canvas.find_all()), 0)

        # Re-check -> redraws immediately from cached frame
        ui.visible_var.set(True)
        ui._on_visibility_toggled()
        self.assertTrue(self.context.state["params"][PARAM_VISIBLE_KEY])
        self.assertEqual(len(self.canvas.find_all()), drawn_count)

    def test_on_unload_clears_and_unsubscribes(self):
        self._emit_hud_draw()
        self.assertGreater(len(self.canvas.find_all()), 0)

        self.plugin.on_unload(self.context)
        self.assertEqual(len(self.canvas.find_all()), 0)

        # Publishing HUD_DRAW after unload should not draw anything
        self._emit_hud_draw()
        self.assertEqual(len(self.canvas.find_all()), 0)


if __name__ == "__main__":
    unittest.main()

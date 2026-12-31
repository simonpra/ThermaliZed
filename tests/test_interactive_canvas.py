import tkinter as tk
import unittest
from types import SimpleNamespace

import numpy as np

from plugins.interactive_canvas import PluginClass
from src.core.events import EventBus
import tests._headless  # noqa: F401


class InteractiveCanvasSizeChangeTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.canvas = tk.Canvas(self.root, width=320, height=240)
        self.context = SimpleNamespace(event_bus=EventBus(), state={"params": {}})
        self.plugin = PluginClass()
        self.plugin.on_load(self.context)

    def tearDown(self):
        self.plugin.on_unload(self.context)
        self.root.destroy()

    def _draw(self, height, width):
        # Call the handler directly: EventBus would swallow an IndexError
        self.plugin._on_hud_draw({
            "canvas": self.canvas,
            "bbox": (0, 0, 256, 192),
            "raw_payload": {"16bit": np.full((height, width), 19000, dtype=np.uint16)},
        })

    def test_smaller_image_drops_out_of_range_pins_and_hover(self):
        self._draw(192, 256)
        self.plugin._selected = ((10, 10), (200, 20), (20, 150))
        self.plugin._hovered = (255, 191)
        self.plugin._redraw_hover(self.canvas)
        hover_item = self.plugin._hover_item_id

        self._draw(96, 128)

        self.assertEqual(self.plugin._selected, ((10, 10),))
        self.assertIsNone(self.plugin._hovered)
        self.assertNotIn(hover_item, self.canvas.find_all())


if __name__ == "__main__":
    unittest.main()

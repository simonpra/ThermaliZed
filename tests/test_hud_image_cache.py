"""HUDEngine must release image references along with their canvas items."""

from __future__ import annotations

import tkinter as tk
import unittest

from src.utils.hud import HUDEngine, LAYER_INTERACTION, LAYER_MAIN
import tests._headless  # noqa: F401

_FILL = (0, 0, 0, 128)


class TestHudImageCache(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk display not available")
        self.addCleanup(self.root.destroy)
        self.canvas = tk.Canvas(self.root, width=400, height=300)
        self.canvas.pack()
        self.hud = HUDEngine(self.canvas)

    def _assert_images_referenced(self):
        referenced = {str(photo) for photo in self.hud.image_cache.values()}
        alive = set(self.root.tk.call('image', 'names'))
        for item in self.canvas.find_all():
            if self.canvas.type(item) == 'image':
                name = self.canvas.itemcget(item, 'image')
                self.assertIn(name, referenced)
                self.assertIn(name, alive)

    def test_moving_labels_keep_cache_bounded(self):
        for frame in range(300):
            self.hud.clear(layer=LAYER_MAIN)
            self.hud.draw_text_rect(20 + frame, 50, "36.5", "white", _FILL)
            self.hud.draw_text_rect(20, 60 + frame, "21.0", "white", _FILL)
        self.assertEqual(len(self.hud.image_cache), 2)
        self._assert_images_referenced()

    def test_clearing_one_layer_keeps_the_other(self):
        item = self.hud.draw_rounded_rect(10, 10, 60, 30, 5, _FILL, layer=LAYER_INTERACTION)
        for frame in range(10):
            self.hud.clear(layer=LAYER_MAIN)
            self.hud.draw_rounded_rect(frame, 50, frame + 40, 70, 5, _FILL)
        self.assertIn(item, self.canvas.find_all())
        self.assertEqual(len(self.hud.image_cache), 2)
        self._assert_images_referenced()

        self.hud.clear(layer=LAYER_INTERACTION)
        self.hud.clear(layer=LAYER_MAIN)
        self.assertEqual(self.hud.image_cache, {})

    def test_images_survive_rect_cache_flush(self):
        for width in range(10, 210):
            self.hud.draw_rounded_rect(0, 0, width, 20, 5, _FILL)
        self.assertLessEqual(len(self.hud._rect_cache), 128)
        self.assertEqual(len(self.canvas.find_all()), 200)
        self._assert_images_referenced()


if __name__ == '__main__':
    unittest.main()

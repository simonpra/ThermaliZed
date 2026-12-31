"""Renderer canvas image handling."""

from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace
import unittest

import numpy as np
from PIL import ImageTk

from src.core.components.renderer import PluginClass, ThermalViewFrame
from src.core.events import EventBus
import tests._headless  # noqa: F401


def _frame(timestamp: float, thermal: np.ndarray) -> dict:
    """Synthetic TC001 frame with *thermal* (192x256 uint16) as its lower half."""
    buf = np.zeros((384, 512), dtype=np.uint8)
    buf[192:] = thermal.astype('<u2').view(np.uint8)
    return {'frame': buf.ravel(), 'width': 256, 'height': 384,
            'stride': 512, 'timestamp': timestamp}


def _ramp(reverse: bool = False) -> np.ndarray:
    values = np.linspace(18000, 20000, 192 * 256)
    return (values[::-1] if reverse else values).reshape(192, 256)


class _RendererTestCase(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk display not available")
        self.addCleanup(self.root.destroy)
        self.root.geometry("400x300")
        self.context = SimpleNamespace(
            state={'params': {}},
            event_bus=EventBus(),
            register_service=lambda name, service: None,
        )
        self.draws = []
        self.context.event_bus.subscribe('HUD_DRAW', self.draws.append)
        self.view = ThermalViewFrame(self.root, self.context)
        self.view.pack(fill=tk.BOTH, expand=True)
        self.canvas = self.view.canvas
        self.root.update()

    def _shown_pixels(self) -> np.ndarray:
        name = self.canvas.itemcget(self.view._image_id, 'image')
        self.assertEqual(name, str(self.view._photo_image))
        return np.asarray(ImageTk.getimage(self.view._photo_image).convert('RGB'))


class TestPhotoImageReuse(_RendererTestCase):
    def test_reused_until_the_size_changes(self):
        self.view.on_frame_ready(_frame(1.0, _ramp()))
        first = self.view._photo_image
        self.view.on_frame_ready(_frame(2.0, _ramp(reverse=True)))
        self.assertIs(self.view._photo_image, first)

        rendered = self.context.state['rendered_frame']
        np.testing.assert_array_equal(self._shown_pixels(), rendered['rgb'])
        self.assertEqual(rendered['image_id'], self.view._image_id)
        self.assertEqual(rendered['bbox'], self.canvas.bbox(self.view._image_id))
        self.assertIs(self.draws[-1]['rendered_rgb'], rendered['rgb'])
        self.assertEqual(self.draws[-1]['bbox'], rendered['bbox'])

        self.root.geometry("600x450")
        self.root.update()
        self.view.on_frame_ready(_frame(3.0, _ramp()))
        self.assertIsNot(self.view._photo_image, first)
        np.testing.assert_array_equal(
            self._shown_pixels(), self.context.state['rendered_frame']['rgb'])

class TestCalibratingNotice(_RendererTestCase):
    PLACEHOLDER = np.full((192, 256), 0x8000, dtype=np.uint16)

    def _notices(self) -> list:
        return [item for item in self.canvas.find_all()
                if self.canvas.type(item) == 'text'
                and self.canvas.itemcget(item, 'text') == "Sensor calibrating..."]

    def _assert_centred(self):
        notice, = self._notices()
        self.assertEqual(
            self.canvas.coords(notice),
            [self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2])

    def test_shown_recentred_and_removed_by_a_real_frame(self):
        self.view.on_frame_ready(_frame(1.0, self.PLACEHOLDER))
        self.view.on_frame_ready(_frame(2.0, self.PLACEHOLDER))
        self._assert_centred()
        self.assertEqual(self.draws, [])

        self.root.geometry("600x450")
        self.root.update()
        self._assert_centred()

        self.view.on_frame_ready(_frame(3.0, _ramp()))
        self.assertEqual(self._notices(), [])
        self.assertEqual(len(self.draws), 1)

    def test_old_image_is_hidden_then_restored(self):
        self.view.on_frame_ready(_frame(1.0, _ramp()))
        image = self.view._image_id
        rendered = self.context.state['rendered_frame']

        self.view.on_frame_ready(_frame(2.0, self.PLACEHOLDER))
        self.assertEqual(self.canvas.itemcget(image, 'state'), 'hidden')
        self.assertIs(self.context.state['rendered_frame'], rendered)
        self.assertEqual(len(self.draws), 1)

        self.view.on_frame_ready(_frame(3.0, _ramp()))
        self.assertEqual(self.canvas.itemcget(image, 'state'), 'normal')
        self.assertEqual(self._notices(), [])

    def test_removed_when_the_camera_disconnects(self):
        plugin = PluginClass()
        plugin.on_load(self.context)
        plugin.view = self.view
        self.view.on_frame_ready(_frame(1.0, self.PLACEHOLDER))
        self.context.event_bus.publish('CAMERA_STATE_CHANGED', False)
        self.assertEqual(self._notices(), [])
        plugin.on_unload(self.context)


if __name__ == '__main__':
    unittest.main()

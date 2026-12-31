"""The gradient scale must redraw once per renderer frame, not twice."""

from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from src.core.components.overlay.gradient_overlay import GradientOverlay
from src.core.components.renderer import ThermalViewFrame
from src.core.events import EventBus
from src.utils.functions import to_degrees_c
import tests._headless  # noqa: F401


def _frame(timestamp: float, low: int, high: int) -> dict:
    """Synthetic TC001 frame whose thermal half ramps from *low* to *high*."""
    buf = np.zeros((384, 512), dtype=np.uint8)
    thermal = np.linspace(low, high, 192 * 256).astype('<u2').reshape(192, 256)
    buf[192:] = thermal.view(np.uint8)
    return {'frame': buf.ravel(), 'width': 256, 'height': 384,
            'stride': 512, 'timestamp': timestamp}


class TestGradientOverlayRedraw(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk display not available")
        self.addCleanup(self.root.destroy)
        self.context = SimpleNamespace(
            state={'params': {}},
            event_bus=EventBus(),
            register_service=lambda name, service: None,
        )
        self.view = ThermalViewFrame(self.root, self.context)
        self.view.pack()
        self.overlay = GradientOverlay(context=self.context)
        self.root.update()
        self.overlay.show(self.view.canvas)

    def test_one_redraw_per_frame_with_that_frames_labels(self):
        for timestamp, low, high in ((1.0, 18000, 19000), (2.0, 19500, 21000)):
            with patch.object(self.overlay, 'render_overlay_image',
                              wraps=self.overlay.render_overlay_image) as render:
                self.view.on_frame_ready(_frame(timestamp, low, high))
            self.assertEqual(render.call_count, 1)

            infos = self.context.state['infos']
            labels = self.overlay._fg_cache_key[-1]
            self.assertEqual(labels[0], f"{to_degrees_c(infos['norm_max']):.1f}°C")
            self.assertEqual(labels[-1], f"{to_degrees_c(infos['norm_min']):.1f}°C")

    def test_colormap_change_still_redraws(self):
        with patch.object(self.overlay, 'render_overlay_image',
                          wraps=self.overlay.render_overlay_image) as render:
            self.context.event_bus.publish('COLORMAP_CHANGED', 2)
        self.assertEqual(render.call_count, 1)


if __name__ == '__main__':
    unittest.main()

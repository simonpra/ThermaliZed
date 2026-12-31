"""Unit tests for HUD metadata publication and gamma ('Texture') display."""

from __future__ import annotations

import tkinter as tk
import unittest
from types import SimpleNamespace

import numpy as np

from src.core.components.hud import HudOverlay
from src.core.components.renderer import ThermalViewFrame
from src.core.events import EventBus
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


def _make_context(params: dict | None = None) -> SimpleNamespace:
    event_bus = EventBus()
    services = {}
    return SimpleNamespace(
        state={'params': dict(params) if params is not None else {}},
        event_bus=event_bus,
        register_service=lambda name, svc: services.__setitem__(name, svc),
        get_service=lambda name, default=None: services.get(name, default),
    )


def _make_frame_data(timestamp: float = 1.0) -> dict:
    width, height, stride = 256, 384, 512
    raw_buffer = np.zeros(height * stride, dtype=np.uint8)
    return {
        'frame': raw_buffer,
        'width': width,
        'height': height,
        'stride': stride,
        'timestamp': timestamp,
    }


@unittest.skipUnless(_HAS_TK_DISPLAY, "Tk display not available")
class TestHudMetadata(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()

    def tearDown(self):
        self.root.destroy()

    def test_on_frame_ready_publishes_default_gamma(self):
        context = _make_context()
        received = []
        context.event_bus.subscribe('METADATA_READY', received.append)

        view = ThermalViewFrame(self.root, context)
        view.on_frame_ready(_make_frame_data(timestamp=10.0))

        self.assertEqual(len(received), 1)
        self.assertIn('gamma', received[0])
        self.assertEqual(received[0]['gamma'], 1.0)
        self.assertEqual(context.state['infos']['gamma'], 1.0)

    def test_on_frame_ready_publishes_custom_gamma_and_republishes_on_change(self):
        context = _make_context({'gamma': 1.5})
        received = []
        context.event_bus.subscribe('METADATA_READY', received.append)

        view = ThermalViewFrame(self.root, context)
        frame = _make_frame_data(timestamp=20.0)
        view.on_frame_ready(frame)

        self.assertEqual(len(received), 1)
        self.assertEqual(received[0]['gamma'], 1.5)
        self.assertEqual(context.state['infos']['gamma'], 1.5)

        # Updating gamma on the exact same frame timestamp must trigger re-render & re-publish
        context.state['params']['gamma'] = 2.2
        view.on_frame_ready(frame)

        self.assertEqual(len(received), 2)
        self.assertEqual(received[1]['gamma'], 2.2)
        self.assertEqual(context.state['infos']['gamma'], 2.2)

    def test_hud_overlay_updates_gamma_label(self):
        canvas = tk.Canvas(self.root, width=320, height=240)
        canvas.pack()

        overlay = HudOverlay()
        overlay.show(canvas)

        self.assertEqual(overlay._labels['gamma'].cget('text'), "Texture: —")

        overlay.update({'gamma': 1.5})
        self.assertEqual(overlay._labels['gamma'].cget('text'), "Texture: 1.5")


if __name__ == '__main__':
    unittest.main()

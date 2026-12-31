"""Unit and smoke tests for lifecycle teardown, EventBus cleanup, and hygiene."""

from __future__ import annotations

import threading
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from plugins.image_enhancement import PluginClass as ImageEnhancementPlugin
from plugins.interactive_canvas import PluginClass as InteractiveCanvasPlugin
from src.core.app_context import AppContext
from src.core.components.console import PluginClass as ConsolePlugin
from src.core.components.controls import control_leveling
from src.core.components.overlay import PluginClass as OverlayPlugin
from src.core.components.overlay.canvas_overlay import CanvasOverlay
from src.core.components.renderer import PluginClass as RendererPlugin
from src.core.events import EventBus
from src.gui.app import ThermalApp
from src.gui.theme import apply_theme
from src.utils.constants import DEFAULT_PARAMS
from src.utils.hud import LAYER_INTERACTION
import tests._headless  # noqa: F401
from tests._isolation import use_temp_data_dir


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
        state={
            'params': dict(DEFAULT_PARAMS) if params is None else dict(params),
            'devices': [],
            'camera_connected': False,
        },
        event_bus=event_bus,
        register_service=lambda name, svc: services.__setitem__(name, svc),
        get_service=lambda name, default=None: services.get(name, default),
    )


def _total_listeners(event_bus: EventBus) -> int:
    return sum(len(callbacks) for callbacks in event_bus._listeners.values())


def _remaining_for_owners(event_bus: EventBus, owner_types: tuple[type, ...]) -> list[tuple[str, object]]:
    leftover = []
    for event_name, callbacks in event_bus._listeners.items():
        for cb in callbacks:
            owner = getattr(cb, '__self__', None)
            if owner is not None and isinstance(owner, owner_types):
                leftover.append((event_name, cb))
    return leftover


class _FakeRoot:
    def __init__(self):
        self.scheduled: dict[str, tuple[int, object]] = {}
        self.cancelled: list[str] = []
        self._counter = 0

    def after(self, ms, func):
        self._counter += 1
        job_id = f"after#{self._counter}"
        self.scheduled[job_id] = (ms, func)
        return job_id

    def after_cancel(self, job_id):
        self.cancelled.append(job_id)
        if job_id not in self.scheduled:
            raise tk.TclError(f'invalid after id "{job_id}"')
        del self.scheduled[job_id]


class TestAppContextStop(unittest.TestCase):
    def test_stop_cancels_loop_and_prevents_publish_or_reschedule(self):
        fake_root = _FakeRoot()
        fake_camera = MagicMock()
        fake_camera.get_latest_frame.return_value = {'frame': b'x', 'timestamp': 1.0}

        with patch('src.core.app_context.ThermalDeviceManager', return_value=fake_camera), \
             patch.object(AppContext, '_load_core_components'), \
             patch.object(AppContext, '_load_external_plugins'):
            ctx = AppContext(fake_root)

        initial_id = ctx._update_loop_id
        self.assertIsNotNone(initial_id)
        self.assertIn(initial_id, fake_root.scheduled)

        received = []
        ctx.event_bus.subscribe('FRAME_READY', received.append)

        ctx.stop()

        self.assertTrue(ctx._stopped)
        self.assertIsNone(ctx._update_loop_id)
        self.assertEqual(fake_root.cancelled, [initial_id])
        self.assertEqual(fake_root.scheduled, {})

        # Calling _update_loop directly after stop() must be a no-op
        ctx._update_loop()
        self.assertEqual(received, [])
        self.assertIsNone(ctx._update_loop_id)
        self.assertEqual(fake_root.scheduled, {})
        fake_camera.get_latest_frame.assert_not_called()

    def _make_context(self, root):
        with patch('src.core.app_context.ThermalDeviceManager', return_value=MagicMock()), \
             patch.object(AppContext, '_load_core_components'), \
             patch.object(AppContext, '_load_external_plugins'):
            return AppContext(root)

    def test_posted_events_are_delivered_by_the_main_loop_in_order(self):
        ctx = self._make_context(_FakeRoot())
        received = []
        ctx.event_bus.subscribe('LOG_MESSAGE', lambda m: received.append((m, threading.current_thread())))
        worker = threading.Thread(target=lambda: [ctx.post('LOG_MESSAGE', i) for i in range(3)])
        worker.start()
        worker.join()
        self.assertEqual(received, [])
        ctx._update_loop()
        self.assertEqual(received, [(i, threading.main_thread()) for i in range(3)])

    def test_loop_delay_absorbs_processing_time(self):
        root = _FakeRoot()
        ctx = self._make_context(root)
        ctx._next_tick = 100.0
        with patch('src.core.app_context.time.monotonic', return_value=100.020):
            self.assertEqual(ctx._next_delay_ms(), 13)   # 33 ms period, 20 ms already spent
        with patch('src.core.app_context.time.monotonic', return_value=105.0):
            self.assertEqual(ctx._next_delay_ms(), 5)    # late: catch up without a burst
        self.assertAlmostEqual(ctx._next_tick, 105.0)

    def test_stop_tolerates_tcl_error_on_after_cancel(self):
        fake_root = _FakeRoot()
        fake_camera = MagicMock()

        with patch('src.core.app_context.ThermalDeviceManager', return_value=fake_camera), \
             patch.object(AppContext, '_load_core_components'), \
             patch.object(AppContext, '_load_external_plugins'):
            ctx = AppContext(fake_root)

        fake_root.scheduled.clear()
        ctx.stop()

        self.assertTrue(ctx._stopped)
        self.assertIsNone(ctx._update_loop_id)


class TestHygiene(unittest.TestCase):
    def test_control_leveling_does_not_expose_simpledialog(self):
        self.assertFalse(hasattr(control_leveling, 'simpledialog'))


@unittest.skipUnless(_HAS_TK_DISPLAY, "Tk display not available")
class TestPluginLifecycleCleanup(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        apply_theme(self.root)

    def tearDown(self):
        if self.root.winfo_exists():
            self.root.destroy()

    def test_renderer_on_unload_clears_listeners(self):
        context = _make_context()
        plugin = RendererPlugin()
        plugin.on_load(context)
        plugin.get_ui(self.root, 'main_content')
        self.assertEqual(_total_listeners(context.event_bus), 3)

        plugin.on_unload(context)
        self.assertEqual(_total_listeners(context.event_bus), 0)

    def test_overlay_on_unload_clears_plugin_and_gradient_listeners(self):
        context = _make_context()
        plugin = OverlayPlugin()
        plugin.on_load(context)
        ui = plugin.get_ui(self.root, 'left_sidebar')
        # 1 RAW_FRAME_PIPELINE + 3 GradientOverlay subscriptions
        self.assertEqual(_total_listeners(context.event_bus), 4)
        self.assertEqual(len(context.event_bus._listeners.get('COLORMAP_CHANGED', [])), 1)
        self.assertEqual(len(context.event_bus._listeners.get('METADATA_READY', [])), 1)
        self.assertEqual(len(context.event_bus._listeners.get('HUD_DRAW', [])), 1)

        ui._init_idle_id = ui.after_idle(ui._toggle_overlay)
        plugin.on_unload(context)
        self.assertIsNone(ui._init_idle_id)
        self.assertEqual(_total_listeners(context.event_bus), 0)

    def test_canvas_overlay_hide_guards_destroyed_widgets(self):
        canvas = tk.Canvas(self.root)
        overlay = CanvasOverlay()
        overlay.show(canvas)
        self.assertIsNotNone(overlay._window_id)
        canvas.destroy()
        overlay.hide()  # must not raise tk.TclError
        self.assertIsNone(overlay._window_id)
        self.assertIsNone(overlay.overlay_frame)

    def test_console_on_unload_clears_listeners_and_guards_destroyed_log(self):
        context = _make_context()
        plugin = ConsolePlugin()
        plugin.on_load(context)
        console = plugin.get_ui(self.root, 'bottom_bar')
        self.assertEqual(_total_listeners(context.event_bus), 1)

        console.destroy()
        # Before unload, _on_log must ignore destroyed widget cleanly
        context.event_bus.publish('LOG_MESSAGE', 'after destroy')

        plugin.on_unload(context)
        self.assertEqual(_total_listeners(context.event_bus), 0)

    def test_interactive_canvas_on_unload_cleans_up_resources(self):
        context = _make_context()
        plugin = InteractiveCanvasPlugin()
        plugin.on_load(context)
        self.assertEqual(_total_listeners(context.event_bus), 1)

        canvas = tk.Canvas(self.root, width=100, height=100)
        tick = MagicMock()
        hud = MagicMock()
        hover_id = canvas.create_rectangle(0, 0, 10, 10)

        plugin._bind_canvas(canvas)
        plugin._tick = tick
        plugin._hud = hud
        plugin._hover_item_id = hover_id

        plugin.on_unload(context)

        self.assertEqual(_total_listeners(context.event_bus), 0)
        tick.stop.assert_called_once()
        self.assertIsNone(plugin._hover_item_id)
        self.assertNotIn(hover_id, canvas.find_all())
        hud.clear.assert_called_once_with(layer=LAYER_INTERACTION)
        self.assertIsNone(plugin._canvas)
        self.assertEqual(plugin._bind_ids, [])

    def test_image_enhancement_on_unload_clears_listeners(self):
        context = _make_context()
        plugin = ImageEnhancementPlugin()
        plugin.on_load(context)
        self.assertEqual(_total_listeners(context.event_bus), 1)

        plugin.on_unload(context)
        self.assertEqual(_total_listeners(context.event_bus), 0)

    def test_thermal_app_closing_stops_context_and_clears_all_listeners(self):
        use_temp_data_dir(self)
        app = ThermalApp(simulate=True)
        closed = False
        try:
            app.withdraw()
            app.update_idletasks()
            context = app.context
            self.assertFalse(context._stopped)
            self.assertIsNotNone(context._update_loop_id)
            self.assertGreater(_total_listeners(context.event_bus), 0)

            app._on_closing()
            closed = True

            self.assertTrue(context._stopped)
            self.assertIsNone(context._update_loop_id)
            leftover = {
                event_name: cbs
                for event_name, cbs in context.event_bus._listeners.items()
                if cbs
            }
            self.assertEqual(leftover, {})
        finally:
            if not closed:
                try:
                    app.destroy()
                except tk.TclError:
                    pass


if __name__ == '__main__':
    unittest.main()

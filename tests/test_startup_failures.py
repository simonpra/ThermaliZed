"""A faulty plugin or a failed start must be visible, and must not go further than needed."""
from __future__ import annotations

import logging
import os
import sys
import threading
import tkinter as tk
import unittest
from unittest.mock import patch

import main as entry_point
from src.core.app_context import AppContext
from src.core.plugin_base import SystemComponent
from src.gui.app import ThermalApp
from src.gui.smoke_test import run_smoke_test
from src.utils.log import RepeatFilter, get_log_path, setup_logging
import tests._headless  # noqa: F401
from tests._isolation import use_temp_data_dir


def _has_tk_display() -> bool:
    try:
        probe = tk.Tk()
        probe.withdraw()  # without it, Tk 9.1 on macOS crashes when the next window opens
        probe.destroy()
        return True
    except tk.TclError:
        return False


_HAS_TK_DISPLAY = _has_tk_display()


class FaultyUI(SystemComponent):
    """Mounts a widget, then fails on the next zone."""

    unloaded = False

    def get_ui(self, parent_widget, zone):
        label = tk.Label(parent_widget, text="faulty")
        if zone == 'main_content':
            raise RuntimeError("broken layout")
        return label

    def on_unload(self, context):
        self.unloaded = True


def _with_plugin(plugin):
    return patch.object(
        AppContext, '_load_external_plugins', lambda context: context.plugins.append(plugin)
    )


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class FaultyPluginTests(unittest.TestCase):
    def setUp(self):
        use_temp_data_dir(self)

    def test_app_starts_without_the_faulty_plugin(self):
        plugin = FaultyUI()
        with _with_plugin(plugin), self.assertLogs('src.core.app_context', 'ERROR'):
            app = ThermalApp(simulate=True)
        self.addCleanup(app.destroy)
        self.addCleanup(app.context.stop)
        app.withdraw()

        self.assertEqual(app.context.failed_plugins, ['test_startup_failures'])
        self.assertTrue(plugin.unloaded)
        self.assertNotIn(plugin, app.context.plugins)
        self.assertIsNotNone(app.context.get_service('renderer_canvas'))
        labels = [
            widget for zone in app.zones.values()
            for widget in getattr(zone, 'scrollable_content', zone).winfo_children()
            if isinstance(widget, tk.Label) and widget.cget('text') == "faulty"
        ]
        self.assertEqual(labels, [])

        console = next(
            widget for widget in app.zones['bottom_bar'].winfo_children()
            if hasattr(widget, 'text_area')
        )
        text = console.text_area.get('1.0', tk.END)
        self.assertIn("System Started", text)  # sent before the console existed
        self.assertIn("Plugin 'test_startup_failures' could not start", text)
        app.context.unload_plugins()

    def test_callback_error_is_logged_and_shown(self):
        app = ThermalApp(simulate=True)
        self.addCleanup(app._on_closing)
        app.withdraw()
        messages = []
        app.context.event_bus.subscribe('LOG_MESSAGE', messages.append)

        def fail():
            raise ValueError("bad click")

        app.after(0, fail)
        with self.assertLogs('src.gui.app', 'ERROR') as logs:
            app.update()
        self.assertIn("bad click", logs.output[0])
        self.assertTrue(any("bad click" in message for message in messages))

    def test_smoke_test_result(self):
        with self.assertLogs(level='INFO'):
            self.assertEqual(run_smoke_test(run_s=0.2), 0)
        with _with_plugin(FaultyUI()), self.assertLogs(level='ERROR') as logs:
            self.assertEqual(run_smoke_test(run_s=0.2), 1)
        self.assertIn("Smoke test failed: Plugin 'test_startup_failures'", logs.output[-1])


class EntryPointTests(unittest.TestCase):
    def setUp(self):
        use_temp_data_dir(self)

    def _main(self, *args):
        with patch.object(sys, 'argv', ['main.py', *args]), \
             patch('main.setup_logging') as setup, \
             patch('tkinter.messagebox.showerror') as dialog:
            return entry_point.main(), setup, dialog

    def test_startup_failure_is_shown_and_returns_1(self):
        with patch('src.gui.app.ThermalApp', side_effect=RuntimeError("no display")), \
             self.assertLogs('src.main', 'CRITICAL'):
            code, _, dialog = self._main()
        self.assertEqual(code, 1)
        text = dialog.call_args.args[1]
        self.assertIn("no display", text)
        self.assertIn(get_log_path(), text)

    def test_smoke_test_failure_opens_no_dialog(self):
        with patch('src.gui.smoke_test.ThermalApp', side_effect=RuntimeError("no display")), \
             self.assertLogs('src.main', 'CRITICAL'):
            code, _, dialog = self._main('--smoke-test')
        self.assertEqual(code, 1)
        dialog.assert_not_called()

    def test_options_reach_the_app(self):
        with patch('src.gui.app.ThermalApp') as app:
            code, setup, _ = self._main('--debug', '--simulate')
        self.assertEqual(code, 0)
        setup.assert_called_once_with(debug=True)
        app.assert_called_once_with(simulate=True)


class LoggingTests(unittest.TestCase):
    def setUp(self):
        self.folder = use_temp_data_dir(self)
        root = logging.getLogger()
        saved = (root.level, list(root.handlers), sys.excepthook, threading.excepthook)
        levels = {name: logging.getLogger(name).level for name in ('src', 'plugins')}

        def restore():
            for handler in list(root.handlers):
                if handler not in saved[1]:
                    root.removeHandler(handler)
                    handler.close()
            root.setLevel(saved[0])
            sys.excepthook, threading.excepthook = saved[2:]
            for name, level in levels.items():
                logging.getLogger(name).setLevel(level)

        self.addCleanup(restore)

    def _log_text(self):
        with open(get_log_path(), encoding='utf-8') as log:
            return log.read()

    def test_log_file_works_without_a_console(self):
        with patch.object(sys, 'stderr', None):  # the packaged Windows app
            setup_logging()
            logging.getLogger('src.x').info("23.5 °C")
            logging.getLogger('src.x').debug("detail")
        text = self._log_text()
        self.assertIn("23.5 °C", text)
        self.assertNotIn("detail", text)

    def test_debug_and_thread_errors_are_logged(self):
        with patch.object(sys, 'stderr', None):
            setup_logging(debug=True)
            logging.getLogger('src.x').debug("detail")
            thread = threading.Thread(target=lambda: 1 / 0)
            thread.start()
            thread.join()
        text = self._log_text()
        self.assertIn("detail", text)
        self.assertIn("ZeroDivisionError", text)

    def test_app_starts_when_the_log_file_cannot_be_written(self):
        with open(os.path.join(self.folder, 'logs'), 'w'):  # a file where the folder goes
            pass
        with patch.object(sys, 'stderr', None):
            setup_logging()

    def test_repeated_errors_are_logged_once(self):
        def record(level, message):
            return logging.LogRecord('src.x', level, 'x.py', 1, message, (), None)

        repeats = RepeatFilter()
        self.assertTrue(repeats.filter(record(logging.ERROR, "a")))
        self.assertFalse(repeats.filter(record(logging.ERROR, "a")))
        self.assertTrue(repeats.filter(record(logging.ERROR, "b")))
        self.assertTrue(repeats.filter(record(logging.INFO, "c")))
        self.assertTrue(repeats.filter(record(logging.INFO, "c")))


if __name__ == '__main__':
    unittest.main()

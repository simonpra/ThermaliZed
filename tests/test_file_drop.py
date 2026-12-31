"""Files dropped on the thermal image."""
from __future__ import annotations

import csv
import importlib.util
import os
import platform
import sys
import tempfile
import time
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from src.core.components.recorder.engine import RecordingEngine
from src.core.events import EventBus
from src.gui.app import ThermalApp
from src.gui.file_drop import enable_file_drop, open_dropped_files
import tests._headless  # noqa: F401
from tests._isolation import use_temp_data_dir

HAS_DND = importlib.util.find_spec('tkinterdnd2') is not None
# tkinterdnd2 has no library for Tcl 9 on Intel Macs
if sys.platform == 'darwin' and platform.machine() == 'x86_64' and tk.TkVersion >= 9:
    HAS_DND = False


class OpenDroppedFilesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.events = []
        bus = EventBus()
        for name in ('LOAD_SNAPSHOT_REQUEST', 'LOAD_RECORDING_REQUEST', 'LOG_MESSAGE'):
            bus.subscribe(name, lambda data, name=name: self.events.append((name, data)))
        self.context = SimpleNamespace(event_bus=bus)

    def _file(self, name):
        path = os.path.join(self.folder, name)
        with open(path, 'w'):
            pass
        return path

    def test_each_type_goes_to_its_loader(self):
        for name, event in (
            ('a.npz', 'LOAD_SNAPSHOT_REQUEST'), ('B.CSV', 'LOAD_SNAPSHOT_REQUEST'),
            ('my file.xlsx', 'LOAD_SNAPSHOT_REQUEST'), ('é.trv', 'LOAD_RECORDING_REQUEST'),
        ):
            with self.subTest(name):
                self.events.clear()
                path = self._file(name)
                open_dropped_files(self.context, (path,))
                self.assertEqual(self.events, [(event, path)])

    def test_first_supported_file_is_opened(self):
        path = self._file('a.npz')
        open_dropped_files(self.context, (self._file('x.txt'), path, self._file('b.trv')))
        self.assertEqual(self.events[0], ('LOAD_SNAPSHOT_REQUEST', path))
        self.assertIn("Opened only a.npz", self.events[1][1])

    def test_unsupported_or_missing_files_and_folders_are_explained(self):
        folder = os.path.join(self.folder, 'folder.npz')
        os.mkdir(folder)
        for paths in ((self._file('x.txt'),), (folder,), ('/missing/a.npz',), ()):
            with self.subTest(paths):
                self.events.clear()
                open_dropped_files(self.context, paths)
                self.assertEqual([name for name, _ in self.events], ['LOG_MESSAGE'])


class AppDropTests(unittest.TestCase):
    def setUp(self):
        self.folder = use_temp_data_dir(self)
        self.app = ThermalApp(simulate=True)
        self.addCleanup(self.app._on_closing)
        self.canvas = self.app.context.get_service('renderer_canvas')

    def test_a_csv_and_a_recording_are_shown(self):
        path = os.path.join(self.folder, 'frame.csv')
        with open(path, 'w', newline='') as file:
            csv.writer(file).writerows([[20, 21], [22, 23]])
        open_dropped_files(self.app.context, (path,))
        state = self.app.context.state
        self.assertEqual(state['frozen_frame_data']['source'], 'import')

        path = os.path.join(self.folder, 'video.trv')
        engine = RecordingEngine(path, 4, 4, fps=25)
        engine.start_recording()
        for index in range(3):
            engine.enqueue_frame({
                'frame': np.full(32, index + 1, np.uint8), 'width': 4, 'height': 4,
                'stride': 8, 'timestamp': 1.0 + index,
            })
        engine.stop_recording()
        open_dropped_files(self.app.context, (path,))
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            frozen = state.get('frozen_frame_data')
            if frozen and frozen.get('source') == 'playback':
                break
            time.sleep(0.01)
        self.assertEqual(state['frozen_frame_data']['source'], 'playback')

    @unittest.skipUnless(HAS_DND, "tkinterdnd2 is not available")
    def test_drop_event_reaches_the_loader(self):
        self.assertTrue(self.canvas.dnd_bind('<<Drop>>'))
        self.assertTrue(enable_file_drop(self.canvas, self.app.context))
        with patch('src.gui.file_drop.open_dropped_files') as opened, \
             patch.object(self.canvas, 'dnd_bind') as bind:
            enable_file_drop(self.canvas, self.app.context)
            on_drop = bind.call_args.args[1]
            action = on_drop(SimpleNamespace(data='{/a folder/x.npz} /b.csv'))
            opened.assert_not_called()  # the file manager gets its answer first
            self.app.update()
        self.assertEqual(action, 'copy')
        opened.assert_called_once_with(self.app.context, ('/a folder/x.npz', '/b.csv'))

    def test_app_works_without_the_package(self):
        with patch.dict(sys.modules, {'tkinterdnd2': None}):
            self.assertFalse(enable_file_drop(self.canvas, self.app.context))


if __name__ == '__main__':
    unittest.main()

"""Plugins dropped in the user data folder."""
from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

import plugins
from src.core.app_context import AppContext
from src.utils.paths import get_source_root, get_user_plugins_dir
from tests._isolation import use_temp_data_dir

PLUGIN = """
from src.core.plugin_base import SystemComponent
from .helper import NAME

class PluginClass(SystemComponent):
    def on_load(self, context):
        context.state['user_plugin'] = NAME
"""


class UserPluginsTests(unittest.TestCase):
    def setUp(self):
        use_temp_data_dir(self)
        paths = patch.object(plugins, '__path__', list(plugins.__path__))
        paths.start()
        self.addCleanup(paths.stop)
        before = set(sys.modules)
        self.addCleanup(lambda: [
            sys.modules.pop(name) for name in set(sys.modules) - before if name.startswith('plugins.')
        ])

    def _write(self, name, source, helper="NAME = 'mine'\n"):
        folder = os.path.join(get_user_plugins_dir(), name)
        os.makedirs(folder)
        for filename, text in (('__init__.py', source), ('helper.py', helper)):
            with open(os.path.join(folder, filename), 'w', encoding='utf-8') as file:
                file.write(text)

    def _load(self):
        with patch('src.core.app_context.ThermalDeviceManager'), \
             patch.object(AppContext, '_load_core_components'):
            return AppContext(MagicMock())

    def _loaded(self, context):
        return [type(plugin).__module__ for plugin in context.plugins]

    def test_plugin_with_a_helper_module_is_loaded(self):
        self._write('user_demo', PLUGIN)
        context = self._load()
        self.assertEqual(context.state['user_plugin'], 'mine')
        self.assertIn('plugins.user_demo', self._loaded(context))
        self.assertIn('plugins.image_enhancement', self._loaded(context))
        self.assertEqual(context.failed_plugins, [])

    def test_folder_is_created_and_can_be_empty(self):
        context = self._load()
        self.assertTrue(os.path.isdir(get_user_plugins_dir()))
        self.assertEqual(context.failed_plugins, [])

    def test_shipped_plugin_wins_over_the_same_name(self):
        self._write('image_enhancement', PLUGIN)
        context = self._load()
        self.assertNotIn('user_plugin', context.state)
        self.assertEqual(self._loaded(context).count('plugins.image_enhancement'), 1)
        self.assertTrue(any("'image_enhancement' was ignored" in m for m in context.log_history))

    def test_broken_plugin_is_reported(self):
        self._write('user_broken', "import module_that_does_not_exist\n")
        with self.assertLogs('src.core.app_context', 'ERROR'):
            context = self._load()
        self.assertEqual(context.failed_plugins, ['user_broken'])

    def test_unwritable_data_folder_is_not_fatal(self):
        with open(get_user_plugins_dir(), 'w'):  # a file where the folder goes
            pass
        with self.assertLogs('src.core.app_context', 'WARNING'):
            context = self._load()
        self.assertIn('plugins.image_enhancement', self._loaded(context))

    def test_portable_source_checkout_loads_each_plugin_once(self):
        with patch.dict(os.environ, {'THERMALIZED_DATA_DIR': get_source_root()}):
            context = self._load()
        self.assertEqual(self._loaded(context).count('plugins.image_enhancement'), 1)
        self.assertFalse(any("ignored" in message for message in context.log_history))


if __name__ == '__main__':
    unittest.main()

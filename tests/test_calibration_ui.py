import gc
import os
import tkinter as tk
import unittest
from types import SimpleNamespace

import tests._headless  # noqa: F401
from tests._isolation import use_temp_data_dir
from src.core.components.calibration import PluginClass
from src.core.components.calibration.model import (
    CalibrationProfile,
    get_calibrations_dir,
    resolve_default_profile_path,
)
from src.core.events import EventBus
from src.gui.theme import apply_theme


class CalibrationFileSelectorTests(unittest.TestCase):
    def setUp(self):
        use_temp_data_dir(self)
        # Tk objects freed later by another test's worker thread would deadlock it.
        self.addCleanup(gc.collect)
        self.addCleanup(self.__dict__.pop, "ui", None)
        self.addCleanup(self.__dict__.pop, "plugin", None)
        self.tk_root = tk.Tk()
        self.addCleanup(self.tk_root.destroy)
        self.tk_root.withdraw()
        apply_theme(self.tk_root)

    def _write(self, name, delta_c, folder=None):
        profile = CalibrationProfile()
        profile.delta_c = delta_c
        profile.enabled = True
        path = os.path.join(folder or get_calibrations_dir(), name)
        return profile.save(path, set_as_default=False)

    def _make_ui(self):
        self.logs = []
        context = SimpleNamespace(
            event_bus=EventBus(),
            state={"params": {}, "camera_connected": False, "frozen_frame_data": None},
            root=self.tk_root,
            get_service=lambda name: None,
            register_service=lambda name, service: None,
        )
        context.event_bus.subscribe("LOG_MESSAGE", self.logs.append)
        self.plugin = PluginClass()
        self.plugin.on_load(context)
        self.addCleanup(self.plugin.on_unload, context)
        self.ui = self.plugin.get_ui(self.tk_root, "left_sidebar")
        self.ui.pack()
        self.tk_root.update_idletasks()
        return self.ui

    def _select(self, name):
        self.ui.profile_combo.current(list(self.ui.profile_combo["values"]).index(name))
        self.ui.profile_combo.event_generate("<<ComboboxSelected>>")
        self.tk_root.update()

    def _shown(self):
        return [name for name in ("_file_caption", "profile_combo", "profile_lbl")
                if getattr(self.ui, name).winfo_manager()]

    def test_no_file_hides_the_row(self):
        self._make_ui()
        self.assertEqual(self._shown(), [])

    def test_one_file_is_a_label(self):
        self._write("only.npz", 1.0)
        self._make_ui()
        self.assertEqual(self._shown(), ["_file_caption", "profile_lbl"])
        self.assertEqual(self.ui.profile_lbl.cget("text"), "only.npz")

    def test_selecting_a_file_loads_it_and_makes_it_the_default(self):
        self._write("a.npz", 1.0)
        b = self._write("b.npz", 2.0)
        self._make_ui()
        self.assertEqual(self._shown(), ["_file_caption", "profile_combo"])
        self._select("a.npz")
        self.assertEqual(self.plugin.profile.delta_c, 1.0)
        self._select("b.npz")
        self.assertEqual(self.plugin.profile.delta_c, 2.0)
        self.assertEqual(self.ui.delta_c_var.get(), 2.0)
        self.assertEqual(resolve_default_profile_path(), b)

    def test_same_name_in_another_folder(self):
        self._write("a.npz", 1.0)
        other = self._write("a.npz", 5.0, folder=os.path.join(get_calibrations_dir(), "other"))
        self._make_ui()
        self.ui._load_profile(other)
        self.assertEqual(self.ui.profile_combo.current(), 0)
        self.ui.profile_combo.current(1)
        self.ui._on_profile_selected()
        self.assertEqual(self.plugin.profile.delta_c, 1.0)

    def test_unreadable_file_keeps_the_active_one_selected(self):
        self._write("a.npz", 1.0)
        self._make_ui()
        with open(os.path.join(get_calibrations_dir(), "bad.npz"), "wb") as fh:
            fh.write(b"not a profile")
        self.ui._refresh_profiles()  # as when the dropdown opens
        self._select("bad.npz")
        self.assertEqual(self.ui.profile_combo.get(), "a.npz")
        self.assertEqual(self.plugin.profile.delta_c, 1.0)
        self.assertIn("Failed to load", self.logs[-1])

    def test_reset_leaves_no_file_selected(self):
        self._write("a.npz", 1.0)
        self._write("b.npz", 2.0)
        self._make_ui()
        self.ui._on_reset()
        self.assertEqual(self.ui.profile_combo.current(), -1)
        self.assertEqual(self._shown(), ["_file_caption", "profile_combo"])

    def test_header_checkbox_works_while_collapsed(self):
        self._write("a.npz", 1.0)
        self._make_ui()
        self.ui.set_expanded(False)
        self.ui.enabled_var.set(False)
        self.ui._on_enabled_toggled()
        self.assertFalse(self.plugin.profile.enabled)
        self._write("b.npz", 2.0)
        self.ui.sync_from_profile()
        self.tk_root.update_idletasks()
        self.assertFalse(self.ui.profile_combo.winfo_ismapped())
        self.assertFalse(self.ui.is_expanded)


if __name__ == "__main__":
    unittest.main()

import tkinter as tk
import unittest
from types import SimpleNamespace

from src.core.components.controls.control_leveling import ControlLevelingFrame
from src.gui.components import LabelSlider
from src.gui.theme import apply_theme
from src.utils.constants import DEFAULT_PARAMS
from src.utils.functions import to_raw
import tests._headless  # noqa: F401


class LevelingSliderTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        apply_theme(self.root)
        self.params = DEFAULT_PARAMS.copy()
        parent = tk.Frame(self.root)
        parent.context = SimpleNamespace(state={"params": self.params})
        parent.add_control_frame = lambda frame: None
        self.ui = ControlLevelingFrame(parent)
        self.min_slider, self.max_slider = self._sliders(self.ui)

    def tearDown(self):
        self.root.destroy()

    def _sliders(self, widget):
        found = []
        for child in widget.winfo_children():
            if isinstance(child, LabelSlider):
                found.append(child)
            else:
                found.extend(self._sliders(child))
        return found

    def _assert_levels(self, low, high):
        self.assertEqual((self.ui.min_c.get(), self.ui.max_c.get()), (low, high))
        self.assertEqual(self.params["manual_min_raw"], to_raw(low))
        self.assertEqual(self.params["manual_max_raw"], to_raw(high))
        self.assertEqual(self.min_slider.spinbox.get(), f"{low:.1f}")
        self.assertEqual(self.max_slider.spinbox.get(), f"{high:.1f}")

    def test_range_reaches_550(self):
        self.min_slider._round_value(300)
        self.max_slider._round_value(9999)
        self._assert_levels(300.0, 550.0)

    def test_min_pushes_max(self):
        self.max_slider._round_value(40)
        self.min_slider._round_value(60)
        self._assert_levels(60.0, 60.5)

    def test_max_pushes_min(self):
        self.min_slider._round_value(30)
        self.max_slider._round_value(10)
        self._assert_levels(9.5, 10.0)

    def test_stays_in_range_at_both_ends(self):
        self.min_slider._round_value(550)
        self._assert_levels(549.5, 550.0)
        self.max_slider._round_value(-20)
        self._assert_levels(-20.0, -19.5)


if __name__ == "__main__":
    unittest.main()

import tkinter as tk
import unittest
from types import SimpleNamespace

from plugins.image_enhancement import ImageEnhancementFrame
from src.core.events import EventBus
from src.gui.components import Button
from src.gui.theme import apply_theme
from src.utils.constants import DEFAULT_PARAMS
import tests._headless  # noqa: F401


class ResetTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        apply_theme(self.root)

    def test_reset_restores_the_sliders_and_only_its_own_params(self):
        params = {**DEFAULT_PARAMS, 'alpha': 2.0, 'gamma': 0.5, 'blur': 4, 'colormap_index': 3}
        context = SimpleNamespace(state={'params': params}, event_bus=EventBus())
        frame = ImageEnhancementFrame(self.root, context)
        button = next(w for w in frame.winfo_children() if isinstance(w, Button))
        self.assertEqual(button.cget('text'), "Reset to Defaults")

        button.invoke()

        self.assertEqual(params, {**DEFAULT_PARAMS, 'colormap_index': 3})
        self.assertEqual(
            (frame.alpha_var.get(), frame.gamma_var.get(), frame.blur_var.get()), (1.0, 1.0, 0)
        )


if __name__ == '__main__':
    unittest.main()

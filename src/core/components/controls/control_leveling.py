import tkinter as tk
from src.core.components.controls.base import BaseControlFrame
from src.utils.functions import to_degrees_c, to_raw
from src.gui.components import Checkbox

LEVEL_MIN_C = -20.0
LEVEL_MAX_C = 550.0  # TC001 upper measuring range
LEVEL_STEP_C = 0.5

class ControlLevelingFrame(BaseControlFrame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        
        row = 0
        self.add_section_header(row, "Leveling", icon="sliders", divider=True)
        row += 1
        
        self.manual_var = tk.BooleanVar(value=self.params['manual_leveling'])
        Checkbox(self, text="Manual Leveling", variable=self.manual_var, command=self._on_manual_toggled).grid(row=row, column=0, sticky=tk.W, pady=(2, 6)); row += 1
        
        self.min_c = tk.DoubleVar(value=to_degrees_c(self.params['manual_min_raw']))
        self.add_label_slider(row, "Min °C:", self.min_c, LEVEL_MIN_C, LEVEL_MAX_C, LEVEL_STEP_C, self._on_min_changed, inline=True, label_width=8)
        row += 2
        
        self.max_c = tk.DoubleVar(value=to_degrees_c(self.params['manual_max_raw']))
        self.add_label_slider(row, "Max °C:", self.max_c, LEVEL_MIN_C, LEVEL_MAX_C, LEVEL_STEP_C, self._on_max_changed, inline=True, label_width=8)
        row += 2
        
        # Add to parent
        self.parent.add_control_frame(self)
        
    def _on_manual_toggled(self):
        self.params['manual_leveling'] = self.manual_var.get()
        
    def _on_min_changed(self, event=None):
        low = self.min_c.get()
        if self.max_c.get() - low < LEVEL_STEP_C:
            high = min(low + LEVEL_STEP_C, LEVEL_MAX_C)
            self._set_level(self.max_c, 'manual_max_raw', high)
            low = min(low, high - LEVEL_STEP_C)
        self._set_level(self.min_c, 'manual_min_raw', low)

    def _on_max_changed(self, event=None):
        high = self.max_c.get()
        if high - self.min_c.get() < LEVEL_STEP_C:
            low = max(high - LEVEL_STEP_C, LEVEL_MIN_C)
            self._set_level(self.min_c, 'manual_min_raw', low)
            high = max(high, low + LEVEL_STEP_C)
        self._set_level(self.max_c, 'manual_max_raw', high)

    def _set_level(self, variable, param_key, deg):
        # Setting the variable does not fire the slider command, so no recursion
        variable.set(deg)
        self.params[param_key] = to_raw(deg)

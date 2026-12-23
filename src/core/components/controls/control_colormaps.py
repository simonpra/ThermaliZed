import tkinter as tk
from src.core.components.controls.base import BaseControlFrame
from src.utils.constants import COLORMAPS
from src.gui.components import Combobox


class ControlColormapsFrame(BaseControlFrame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)

        colormap_names = [name for _, name in COLORMAPS]
        self.cmap_var = tk.StringVar(value=colormap_names[self.params['colormap_index']])

        def _make_combo(header):
            self.cmap_combo = Combobox(header, textvariable=self.cmap_var, values=colormap_names, width=9)
            self.cmap_combo.bind("<<ComboboxSelected>>", self._on_cmap_changed)
            return self.cmap_combo

        self.add_section_header(
            0,
            "Color",
            icon="palette",
            right_widget=_make_combo,
            divider=False,
            collapsible=False,
        )

        # Add to parent
        self.parent.add_control_frame(self)
        
    def _on_cmap_changed(self, event):
        idx = self.cmap_combo.current()
        if idx >= 0:
            self.params['colormap_index'] = idx
            self.context.event_bus.publish('COLORMAP_CHANGED', COLORMAPS[idx][0])
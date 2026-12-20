import tkinter as tk
from src.core.components.controls.base import BaseControlFrame
from src.utils.constants import COLORMAPS
from src.gui.components import Combobox, Label
from src.gui.icons import get_icon
from src.gui.theme import SIDEBAR_PALETTE

class ControlColormapsFrame(BaseControlFrame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)

        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=0)

        icon_img = get_icon(self, "palette", size=16, color=SIDEBAR_PALETTE["TEXT_PRIMARY"])
        title_lbl = Label(
            self,
            style="CardTitle.TLabel",
            image=icon_img,
            compound=tk.LEFT,
            text="  Colormap Visualization",
        )
        title_lbl._card_icon = icon_img
        title_lbl.grid(row=0, column=0, sticky=tk.W)

        colormap_names = [name for _, name in COLORMAPS]
        self.cmap_var = tk.StringVar(value=colormap_names[self.params['colormap_index']])
        self.cmap_combo = Combobox(self, textvariable=self.cmap_var, values=colormap_names, width=9)
        self.cmap_combo.bind("<<ComboboxSelected>>", self._on_cmap_changed)
        self.cmap_combo.grid(row=0, column=1, sticky=tk.E, padx=(8, 0))

        # Add to parent
        self.parent.add_control_frame(self)
        
    def _on_cmap_changed(self, event):
        idx = self.cmap_combo.current()
        if idx >= 0:
            self.params['colormap_index'] = idx
            self.context.event_bus.publish('COLORMAP_CHANGED', COLORMAPS[idx][0])
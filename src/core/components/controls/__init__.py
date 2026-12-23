import tkinter as tk
from tkinter import ttk
from src.core.plugin_base import SystemComponent
from src.gui.theme import PADDING

### CONTROLS ######################
from src.core.components.controls.control_device import ControlDeviceFrame
from src.core.components.controls.control_colormaps import ControlColormapsFrame
from src.core.components.controls.control_leveling import ControlLevelingFrame
from src.core.components.controls.control_display import ControlDisplayFrame

class ControlPanelFrame(ttk.Frame):
    def __init__(self, parent, context, **kwargs):
        kwargs.setdefault('style', 'Sidebar.TFrame')
        super().__init__(parent, **kwargs)
        self.context = context
        self._frames = []
        self._explicit_pady_frames = set()

        ### INIT sub-components
        ### They will add themselves to the control panel
        ControlDeviceFrame(self)
        ControlColormapsFrame(self)
        ControlLevelingFrame(self)
        # ControlDisplayFrame(self)

    def add_control_frame(self, frame_instance, **pack_options):
        """Add a control frame to the control panel."""
        explicit_pady = 'pady' in pack_options
        # Default options
        options = {'fill': tk.X, 'pady': 0, 'padx': 0}
        options.update(pack_options)
        if self._frames and self._frames[-1] not in self._explicit_pady_frames:
            self._frames[-1].pack_configure(pady=PADDING["sidebar_card_gap"])
        frame_instance.pack(**options)
        self._frames.append(frame_instance)
        if explicit_pady:
            self._explicit_pady_frames.add(frame_instance)

class PluginClass(SystemComponent):
    """Core control panel plugin."""
    def on_load(self, context):
        self.context = context

    def get_ui(self, parent_widget, zone):
        if zone == 'left_sidebar':
            self.panel = ControlPanelFrame(parent_widget, self.context)
            return self.panel
        return None

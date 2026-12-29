import ctypes
import os
import sys
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
from src.gui.components import Frame, PanedWindow, ScrollableFrame
from src.gui.theme import PADDING, SIDEBAR_WIDTH, apply_theme
from src.core.app_context import AppContext

class ThermalApp(tk.Tk):
    """Main window for the Tkinter TC001 Thermal Camera application."""
    
    def __init__(self, simulate: bool = False):
        super().__init__()
        
        self._app_icons = []
        self._set_app_icon()
        
        self.version = self._load_version()
        self.title(f"ThermaliZed v{self.version} — Thermal Camera Viewer")
        self.geometry("1120x780")
        self.minsize(880, 600)
        
        # Apply the system appearance before building any widgets
        apply_theme(self)
        
        # Build UI Zones FIRST before initializing context because plugins might need to attach immediately
        self.zones = {}
        self._build_dynamic_zones()
        
        # Initialize context (loads plugins and binds them to zones automatically if they request it)
        self.context = AppContext(self, simulate=simulate)
        self._mount_plugins()
        
        # Setup application menu
        from src.gui.menu import ApplicationMenu
        self.app_menu = ApplicationMenu(self)
        
        # Close handler
        self.protocol("WM_DELETE_WINDOW", self._on_closing)

    def _get_base_dir(self):
        """Returns the application root directory (source checkout or PyInstaller bundle)."""
        if getattr(sys, 'frozen', False):
            return sys._MEIPASS
        return os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

    def _set_app_icon(self):
        """Sets the window bar and taskbar/app icon from thermalized.png."""
        if sys.platform == 'win32':
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('com.simonpra.thermalized')
            except (AttributeError, OSError):
                pass

        icon_path = os.path.join(self._get_base_dir(), 'thermalized.png')
        if not os.path.exists(icon_path):
            return

        try:
            with Image.open(icon_path) as img:
                rgba = img.convert('RGBA')
                sizes = (128, 64, 32, 16)
                self._app_icons = [
                    ImageTk.PhotoImage(
                        rgba.resize((s, s), Image.Resampling.LANCZOS),
                        master=self,
                    )
                    for s in sizes
                ]
            if self._app_icons:
                self.iconphoto(True, *self._app_icons)
        except (OSError, tk.TclError) as e:
            print(f"Error loading app icon: {e}")

    def _load_version(self):
        """Reads the application version from the VERSION file in the root."""
        version_path = os.path.join(self._get_base_dir(), 'VERSION')
        try:
            if os.path.exists(version_path):
                with open(version_path, 'r') as f:
                    return f.read().strip()
        except Exception as e:
            print(f"Error reading VERSION file: {e}")
        return "0.0.0-unknown"

    def _build_dynamic_zones(self):
        """
        Constructs the primary layout regions (zones) of the application.
        These abstract zones allow components to attach themselves to UI regions.
        """
        # --- Horizontal Layout: Fixed Sidebar + Main Area ---
        
        # Left Sidebar: Scrollable and fixed width (no sash/not resizable)
        self.zones['left_sidebar'] = ScrollableFrame(self, width=SIDEBAR_WIDTH)
        self.zones['left_sidebar'].grid_propagate(False) # Keep fixed width regardless of content
        self.zones['left_sidebar'].pack(side=tk.LEFT, fill=tk.Y, expand=False)
        
        # Right container for the main content and console
        self.right_container = Frame(self, borderwidth=0, padding=0)
        self.right_container.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        
        # --- Vertical Layout in Right Area: Content (Top) vs Console (Bottom) ---
        
        self.vertical_paned = PanedWindow(self.right_container, orient=tk.VERTICAL)
        self.vertical_paned.pack(fill=tk.BOTH, expand=True)
        
        # Main Content Zone (Video/Camera Preview)
        self.zones['main_content'] = Frame(self.vertical_paned, relief=tk.FLAT, borderwidth=0, padding=0)
        self.vertical_paned.add(self.zones['main_content'], weight=1)
        
        # Bottom Console Zone (Logs/Status)
        self.zones['bottom_bar'] = Frame(self.vertical_paned, relief=tk.FLAT, borderwidth=0, padding=0)
        self.vertical_paned.add(self.zones['bottom_bar'], weight=0)
        
    def _mount_plugins(self):
        """
        Iterates over discovered plugins within the AppContext and asks each
        plugin to voluntarily inject UI components into available layout zones.
        """
        ordered_plugins = sorted(
            self.context.plugins,
            key=lambda p: getattr(p, 'ui_order', 0),
        )
        for plugin in ordered_plugins:
            for zone_name, zone_frame in self.zones.items():
                
                # If this zone is a ScrollableFrame, plugins must attach to its inner content frame
                target_parent = zone_frame
                if hasattr(zone_frame, 'scrollable_content'):
                    target_parent = zone_frame.scrollable_content
                    
                ui_component = plugin.get_ui(target_parent, zone_name)
                if ui_component:
                    if zone_name == 'left_sidebar':
                        ui_component.pack(fill=tk.X, expand=False, pady=PADDING["sidebar_card_gap"])
                    else:
                        ui_component.pack(fill=tk.BOTH, expand=True)

        # Ensure sidebar is wide enough for DPI-scaled fonts without clipping
        self.update_idletasks()
        sidebar = self.zones.get('left_sidebar')
        if sidebar is not None and hasattr(sidebar, 'scrollable_content'):
            req_w = sidebar.scrollable_content.winfo_reqwidth() + 14
            target_w = max(SIDEBAR_WIDTH, min(540, req_w))
            sidebar.configure(width=target_w)

    def _on_closing(self):
        """
        Application shutdown handler. Cleans up camera resources and notifies
        plugins to safely unmount and save state.
        """
        self.context.stop()

        app_menu = getattr(self, 'app_menu', None)
        if app_menu is not None and hasattr(app_menu, 'cleanup'):
            app_menu.cleanup()

        # Notify plugins of unload
        for plugin in self.context.plugins:
            try:
                plugin.on_unload(self.context)
            except Exception as e:
                print(f"Error unloading plugin: {e}")

        camera = self.context.get_service('camera')
        if camera:
            camera.stop()
        self.destroy()

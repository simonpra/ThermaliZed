import ctypes
import logging
import os
import sys
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
from src.gui.components import Frame, PanedWindow, ScrollableFrame
from src.gui.file_drop import enable_file_drop
from src.gui.theme import PADDING, SIDEBAR_WIDTH, apply_theme
from src.core.app_context import AppContext

logger = logging.getLogger(__name__)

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

        canvas = self.context.get_service('renderer_canvas')
        if canvas is not None:
            enable_file_drop(canvas, self.context)

        # Setup application menu
        from src.gui.menu import ApplicationMenu
        self.app_menu = ApplicationMenu(self)
        
        # Close handler
        self.protocol("WM_DELETE_WINDOW", self._on_closing)

    def report_callback_exception(self, exc, val, tb):
        """Tk calls this for an error in a button, timer or key handler."""
        logger.error("Error in a UI callback", exc_info=(exc, val, tb))
        context = getattr(self, 'context', None)
        if context is not None:
            context.event_bus.publish(
                'LOG_MESSAGE', f"Unexpected error: {val}. See the log file for details."
            )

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
            logger.warning("Could not load the app icon: %s", e)

    def _load_version(self):
        """Reads the application version from the VERSION file in the root."""
        version_path = os.path.join(self._get_base_dir(), 'VERSION')
        try:
            if os.path.exists(version_path):
                with open(version_path, 'r') as f:
                    return f.read().strip()
        except OSError as e:
            logger.warning("Could not read the VERSION file: %s", e)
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
            try:
                self._mount_plugin(plugin)
            except Exception:
                name = type(plugin).__module__.rpartition('.')[2]
                self.context.report_plugin_failure(name, 'get_ui')
                self.context.unload_plugin(plugin)

        # Ensure sidebar is wide enough for DPI-scaled fonts without clipping
        self.update_idletasks()
        sidebar = self.zones.get('left_sidebar')
        if sidebar is not None and hasattr(sidebar, 'scrollable_content'):
            req_w = sidebar.scrollable_content.winfo_reqwidth() + 14
            target_w = max(SIDEBAR_WIDTH, min(540, req_w))
            sidebar.configure(width=target_w)

    def _mount_plugin(self, plugin):
        """Pack the widgets of one plugin. If a zone fails, no widget of the plugin is left."""
        created = []
        try:
            for zone_name, zone_frame in self.zones.items():
                # Plugins attach to the inner content frame of a ScrollableFrame
                parent = getattr(zone_frame, 'scrollable_content', zone_frame)
                existing = set(parent.winfo_children())
                try:
                    ui_component = plugin.get_ui(parent, zone_name)
                finally:
                    created += [w for w in parent.winfo_children() if w not in existing]
                if ui_component:
                    if zone_name == 'left_sidebar':
                        ui_component.pack(fill=tk.X, expand=False, pady=PADDING["sidebar_card_gap"])
                    else:
                        ui_component.pack(fill=tk.BOTH, expand=True)
        except Exception:
            for widget in created:
                widget.destroy()
            raise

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
        self.context.unload_plugins()

        camera = self.context.get_service('camera')
        if camera:
            camera.stop()
        self.destroy()

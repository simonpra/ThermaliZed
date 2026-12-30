import collections
import importlib
import logging
import queue
import time
import pkgutil
import sys
import os
import tkinter as tk

from src.core.events import EventBus
from src.core.device_manager import ThermalDeviceManager
from src.utils.constants import DEFAULT_PARAMS
from src.utils.paths import get_user_plugins_dir

logger = logging.getLogger(__name__)

class AppContext:
    """
    Central context manager for the Thermal Viewer application.
    
    This class serves as the single source of truth for the application's global
    state. It holds references to registered services, globally shared parameters,
    discovered plugins, and the central EventBus for decoupled communication.
    """
    def __init__(self, root_window, simulate: bool = False):
        """
        Initialize the application context.
        
        Args:
            root_window: The main Tkinter root window instance.
            simulate: Use the simulated camera instead of a real one.
        """
        self.root = root_window
        self.event_bus = EventBus()
        self.state = {
            'params': DEFAULT_PARAMS.copy(),
            'devices': [],
            'camera_connected': False
        }
        self.services = {}
        self.plugins = []
        self.failed_plugins = []  # names of the plugins that raised while starting
        self._inbox = queue.SimpleQueue()

        # Kept so that the console, mounted last, can show the startup messages
        self.log_history = collections.deque(maxlen=200)
        self.event_bus.subscribe('LOG_MESSAGE', self._keep_log_message)
        
        self.camera = ThermalDeviceManager(simulate=simulate)
        self.register_service('camera', self.camera)
        
        # Load components immediately so they can subscribe to events
        self._load_core_components()
        self._load_external_plugins()
        
        # Start camera loop
        self._stopped = False
        self._update_loop_id = None
        self.update_interval = int(1000 / 30) # 30 FPS
        self._next_tick = time.monotonic()
        self._update_loop_id = self.root.after(self.update_interval, self._update_loop)

        self.event_bus.publish('LOG_MESSAGE', "System Started. Plugins Loaded.")

    def stop(self) -> None:
        """Stop the periodic frame dispatch loop and cancel any pending callback."""
        self._stopped = True
        if self._update_loop_id is not None:
            try:
                self.root.after_cancel(self._update_loop_id)
            except tk.TclError:
                pass
            self._update_loop_id = None

    def _update_loop(self):
        """
        Main application loop running at a fixed interval (e.g., 30 FPS).
        Fetches the latest frame from the camera service or shared state and 
        broadcasts it to all components via the EventBus 'FRAME_READY' event.
        """
        self._update_loop_id = None
        if self._stopped:
            return

        self._deliver_posted()

        # Check if we have a frozen frame loaded
        if 'frozen_frame_data' in self.state and self.state['frozen_frame_data'] is not None:
            frame_data = self.state['frozen_frame_data']
            self.event_bus.publish('FRAME_READY', frame_data)
        else:
            # Fetch latest frame
            frame_data = self.camera.get_latest_frame()
            if frame_data:
                self.event_bus.publish('FRAME_READY', frame_data)

        if not self._stopped:
            self._update_loop_id = self.root.after(self._next_delay_ms(), self._update_loop)

    def _next_delay_ms(self) -> int:
        """Time left until the next 30 Hz tick, so that processing time does not slow the loop."""
        interval = self.update_interval / 1000
        now = time.monotonic()
        self._next_tick = max(self._next_tick + interval, now)
        return max(5, round((self._next_tick - now) * 1000))

    def post(self, event_name, data=None):
        """
        Thread-safe publish: the event is delivered on the main thread at the next tick.

        Worker threads must use this instead of ``event_bus.publish`` or ``root.after``.
        """
        self._inbox.put((event_name, data))

    def _keep_log_message(self, message):
        self.log_history.append(str(message))
        logger.info("%s", message)

    def report_plugin_failure(self, name, stage):
        """Record a plugin that raised while starting. Call it from an ``except`` block."""
        logger.exception("Plugin '%s' failed (%s)", name, stage)
        self.failed_plugins.append(name)
        self.event_bus.publish(
            'LOG_MESSAGE', f"Plugin '{name}' could not start. See the log file for details."
        )

    def unload_plugin(self, plugin):
        """Call ``on_unload`` and forget the plugin, whatever state it is in."""
        try:
            plugin.on_unload(self)
        except Exception:
            logger.exception("Error while unloading %r", plugin)
        if plugin in self.plugins:
            self.plugins.remove(plugin)

    def unload_plugins(self):
        """Unload every plugin at shutdown."""
        for plugin in list(self.plugins):
            self.unload_plugin(plugin)
        self.event_bus.unsubscribe('LOG_MESSAGE', self._keep_log_message)

    def _deliver_posted(self):
        while not self._inbox.empty():
            self.event_bus.publish(*self._inbox.get())
        
    def register_service(self, name, service):
        """
        Register a global service (e.g., the camera object) so other plugins 
        and components can retrieve it.
        """
        self.services[name] = service
        self.event_bus.publish('LOG_MESSAGE', f"Registered Service: '{name}'")
        
    def get_service(self, name):
        """Retrieve a registered global service by name."""
        return self.services.get(name)

    def _load_core_components(self):
        """
        Automatically discovers and loads built-in plugins from `src.core.components`.
        These are essential features like basic controls and the main renderer.
        """
        import src.core.components as core_components
        self._load_from_package(core_components)
        
    def _load_external_plugins(self):
        """
        Automatically discovers and loads third-party plugins from the `plugins/` 
        directory in the project root. Fallbacks safely if no plugins are found.
        """
        if getattr(sys, 'frozen', False):
            # Running in a PyInstaller bundle
            base_dir = sys._MEIPASS
        else:
            # Running in a normal Python environment
            base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
            
        plugins_dir = os.path.join(base_dir, 'plugins')
        if not os.path.exists(plugins_dir):
            os.makedirs(plugins_dir)
            
        if plugins_dir not in sys.path:
            sys.path.insert(0, plugins_dir)

        # Force Python to recognize it as a package if not exists
        init_file = os.path.join(plugins_dir, '__init__.py')
        if not os.path.exists(init_file):
            try:
                with open(init_file, 'w') as f:
                    f.write('')
            except OSError:
                pass # Ignore if running in a read-only PyInstaller MEIPASS bundle
                
        try:
            import plugins
            self._load_from_package(plugins)
            self._load_user_plugins(plugins)
        except ImportError:
            logger.exception("Could not load the external plugins folder")

    def _load_user_plugins(self, package):
        """
        Load the plugins that the user put in their data folder. They are imported as
        `plugins.<name>`, like the shipped ones, which win when a name is used twice.
        """
        folder = get_user_plugins_dir()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            logger.warning("No user plugins folder: %s", e)
            return
        shipped = os.path.dirname(package.__file__)
        if os.path.realpath(folder) == os.path.realpath(shipped):
            return  # portable mode in a source checkout: same folder

        if folder not in package.__path__:
            package.__path__.append(folder)
        names = {module.name for module in pkgutil.iter_modules([shipped])}
        self._load_from_package(package, search_path=[folder], reserved=names)

    def _load_from_package(self, package, search_path=None, reserved=()):
        """
        Internal reflection logic to iterate through a module package and instantiate
        any `PluginClass` object found within child modules.
        
        Args:
            package: The imported Python package module to search through.
            search_path: Folders to look in, if not all those of the package.
            reserved: Names that are already taken.
        """
        for _, module_name, is_pkg in pkgutil.iter_modules(search_path or package.__path__):
            if is_pkg:
                if module_name in reserved:
                    self.event_bus.publish(
                        'LOG_MESSAGE',
                        f"Your plugin '{module_name}' was ignored: a plugin with this name "
                        "ships with the app. Rename its folder.",
                    )
                    continue
                full_module_name = f"{package.__name__}.{module_name}"
                try:
                    module = importlib.import_module(full_module_name)
                    # We expect a PluginClass inside the __init__.py of the module folder
                    if hasattr(module, 'PluginClass'):
                        # Allow plugins to be disabled with a class attribute
                        if not getattr(module.PluginClass, 'enabled', True):
                            logger.info("Skipped plugin: %s", module_name)
                            continue

                        plugin_instance = module.PluginClass()
                        try:
                            plugin_instance.on_load(self)
                            self.plugins.append(plugin_instance)
                            logger.info("Loaded plugin: %s", module_name)
                        except Exception:
                            self.report_plugin_failure(module_name, 'on_load')
                            self.unload_plugin(plugin_instance)
                except Exception:
                    self.report_plugin_failure(module_name, 'import')

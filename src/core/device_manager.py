import logging
import sys

logger = logging.getLogger(__name__)

class ThermalDeviceManager:
    """
    Cross-platform coordinator for thermal camera devices.
    Determines the current operating system and loads the appropriate device backend.
    
    This acts as the main bridge between the application's internal state and the
    hardware capture pipelines.
    """
    def __init__(self, simulate: bool = False):
        self._backend = self._init_simulator() if simulate else self._init_backend()

    def _init_simulator(self):
        from src.core.device.platforms.simulator import SimulatorBackend
        return SimulatorBackend()

    def _init_backend(self):
        platform = sys.platform
        
        if platform == 'darwin':
            logger.info("Loading the macOS AVFoundation backend")
            from src.core.device.platforms.macos import MacOSDeviceBackend
            return MacOSDeviceBackend()
        else:
            logger.info("Loading the OpenCV backend for platform %s", platform)
            from src.core.device.platforms.opencv_backend import OpenCVDeviceBackend
            return OpenCVDeviceBackend()

    def get_device_names(self):
        """Request a list of available video devices from the active backend."""
        return self._backend.get_device_names()

    def start(self, device_index: int):
        """Start the active backend's capture pipeline."""
        return self._backend.start(device_index)

    def stop(self):
        """Stop the active backend's capture session."""
        return self._backend.stop()

    @property
    def is_connected(self) -> bool:
        """Return True when the active backend is connected and capturing."""
        return bool(getattr(self._backend, 'is_connected', False))

    @property
    def is_simulated(self) -> bool:
        """Return True when frames come from the simulator (``--simulate``)."""
        return getattr(self._backend, 'is_simulated', False) is True

    @property
    def status(self) -> str:
        """``'stopped'``, ``'connecting'``, ``'streaming'`` or ``'lost'``."""
        return self._backend.status

    @property
    def error(self) -> str | None:
        """Why the camera was lost, in words for the user."""
        return self._backend.error

    def add_frame_listener(self, callback):
        """Call ``callback(frame_data)`` for every captured frame, in the capture thread."""
        self._backend.add_frame_listener(callback)

    def remove_frame_listener(self, callback):
        self._backend.remove_frame_listener(callback)

    def get_latest_frame(self) -> dict | None:
        """Safely retrieve the most recent frame data from the active backend."""
        return self._backend.get_latest_frame()

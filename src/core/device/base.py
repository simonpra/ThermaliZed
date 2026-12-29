import abc
import logging
import threading
import time

logger = logging.getLogger(__name__)


class CaptureError(Exception):
    """Capture cannot start or continue. The message is shown to the user."""


class BaseDeviceBackend(abc.ABC):
    """
    Base class for all camera backends.

    A backend implements ``get_device_names()`` and ``_capture_loop()``. This class
    owns the capture thread, the latest frame, the frame listeners and the status.
    """

    CONNECT_TIMEOUT_S = 10.0  # opening the device and receiving the first frame
    FRAME_TIMEOUT_S = 3.0     # longest silence before the camera counts as lost

    def __init__(self):
        self.frame_lock = threading.Lock()
        self.capture_thread = None
        self.session_active = False
        self.error: str | None = None
        self._stop_event = threading.Event()
        self._latest_frame: dict | None = None
        self._last_activity = 0.0
        self._listeners: list = []

    # -- to implement ------------------------------------------------------
    @abc.abstractmethod
    def get_device_names(self) -> list:
        """Return the available video devices (identifiers or names)."""

    @abc.abstractmethod
    def _capture_loop(self, device_index: int, stop_event: threading.Event) -> None:
        """
        Capture until ``stop_event`` is set. Runs in the capture thread.

        Pass every frame to ``_publish_frame()``. Raise ``CaptureError`` with a
        readable reason when the device cannot be opened or stops working.
        """

    # -- session -----------------------------------------------------------
    def start(self, device_index: int) -> None:
        """Start capturing from the selected device."""
        if self.session_active:
            return
        self._latest_frame = None
        self.error = None
        self._last_activity = time.monotonic()
        self._stop_event = threading.Event()  # one per session: an old thread cannot revive
        self.session_active = True
        self.capture_thread = threading.Thread(
            target=self._run, args=(device_index, self._stop_event), daemon=True
        )
        self.capture_thread.start()

    def stop(self) -> None:
        """Stop capturing and forget the last frame."""
        self._stop_event.set()
        self.session_active = False
        if self.capture_thread:
            self.capture_thread.join(timeout=2.0)
            self.capture_thread = None
        with self.frame_lock:
            self._latest_frame = None
            self.error = None

    def _run(self, device_index: int, stop_event: threading.Event) -> None:
        reason = None
        try:
            self._capture_loop(device_index, stop_event)
            if not stop_event.is_set():
                reason = "Capture stopped unexpectedly"
        except CaptureError as e:
            reason = str(e)
        except Exception as e:
            logger.exception("Capture failed")
            reason = f"Capture failed: {e}"
        if stop_event.is_set():
            return
        stop_event.set()
        with self.frame_lock:
            self.error = reason
            self.session_active = False
            self._latest_frame = None

    @property
    def is_connected(self) -> bool:
        """True while a capture session is active."""
        return self.session_active

    @property
    def status(self) -> str:
        """``'stopped'``, ``'connecting'``, ``'streaming'`` or ``'lost'`` (see ``error``)."""
        with self.frame_lock:
            if self.error is not None:
                return "lost"
            if not self.session_active:
                return "stopped"
            silence = time.monotonic() - self._last_activity
            if self._latest_frame is None:
                if silence <= self.CONNECT_TIMEOUT_S:
                    return "connecting"
                self.error = "The camera sends no image"
                return "lost"
            if silence <= self.FRAME_TIMEOUT_S:
                return "streaming"
            self.error = "The camera stopped sending images"
            return "lost"

    # -- frames ------------------------------------------------------------
    def add_frame_listener(self, callback) -> None:
        """Call ``callback(frame_data)`` for every captured frame, in the capture thread."""
        with self.frame_lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_frame_listener(self, callback) -> None:
        with self.frame_lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def _publish_frame(self, stop_event, frame, width: int, height: int, stride: int) -> None:
        """Store a frame (flat uint8 array owned by the caller's session) and notify listeners."""
        data = {
            'frame': frame,
            'width': width,
            'height': height,
            'stride': stride,
            'timestamp': time.time(),
        }
        with self.frame_lock:
            if stop_event.is_set():
                return
            self._latest_frame = data
            self._last_activity = time.monotonic()
            listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback(dict(data))
            except Exception:
                logger.exception("Frame listener failed")

    def get_latest_frame(self) -> dict | None:
        """
        Return the most recent frame, or None.

        Keys: 'frame', 'width', 'height', 'stride' and 'timestamp'.
        """
        with self.frame_lock:
            return dict(self._latest_frame) if self._latest_frame is not None else None

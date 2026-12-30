import logging
import math
import queue
import struct
import threading
import time
import zlib

import numpy as np

logger = logging.getLogger(__name__)


class RecordingEngine(threading.Thread):
    """
    Background engine that compresses and writes thermal frames to a .trv file.
    Runs in its own thread to prevent UI blocking during compression/IO.
    """

    def __init__(self, filepath, width, height, fps=30.0, on_error=None, max_queue_size=120):
        super().__init__(daemon=True)
        if not isinstance(width, int) or isinstance(width, bool) or width <= 0:
            raise ValueError(f"Invalid width: {width}")
        if not isinstance(height, int) or isinstance(height, bool) or height <= 0:
            raise ValueError(f"Invalid height: {height}")
        fps_val = float(fps)
        if not math.isfinite(fps_val) or fps_val <= 0:
            raise ValueError(f"Invalid fps: {fps}")

        self.filepath = filepath
        self.width = width
        self.height = height
        self.fps = fps_val
        self._on_error = on_error

        self._lock = threading.Lock()
        self.queue = queue.Queue(maxsize=max_queue_size)
        self._stop_event = threading.Event()
        self.is_recording = False

        self.frames_written = 0
        self.bytes_written = 0
        self.dropped_frames = 0
        self.calibration_frames_skipped = 0
        self.error = None
        self.start_time = 0.0

        self._last_timestamp = None

        self._expected_stride = self.width * 2
        self._expected_size = self.height * self._expected_stride

    def start_recording(self):
        """Starts the background thread."""
        with self._lock:
            self.is_recording = True
            self.start_time = time.time()
        self.start()

    def stop_recording(self, timeout=5.0):
        """Signals the thread to stop, drains queued frames, and waits for exit."""
        with self._lock:
            self.is_recording = False
            self._stop_event.set()
            try:
                self.queue.put_nowait(None)
            except queue.Full:
                pass
        if self.is_alive():
            self.join(timeout=timeout)
        return not self.is_alive()

    def _normalize_frame(self, frame_data_dict):
        """Return a contiguous tightly packed uint8 1D copy, or None if invalid/calibrating."""
        if not isinstance(frame_data_dict, dict):
            return None
        raw = frame_data_dict.get('frame')
        if raw is None:
            return None

        if isinstance(raw, np.ndarray):
            buf = np.ascontiguousarray(raw.reshape(-1), dtype=np.uint8).copy()
        elif isinstance(raw, (bytes, bytearray, memoryview)):
            buf = np.frombuffer(raw, dtype=np.uint8).copy()
        else:
            return None

        stride = int(frame_data_dict.get('stride', self._expected_stride))
        if stride > self._expected_stride and buf.size == self.height * stride:
            buf = buf.reshape((self.height, stride))[:, :self._expected_stride].copy().ravel()
        elif buf.size != self._expected_size:
            return None

        if self.height >= 2:
            th = buf.reshape((self.height, self.width, 2))[self.height // 2:, :, :].view('<u2')
            if np.all(th == 0x8000):
                with self._lock:
                    self.calibration_frames_skipped += 1
                return None

        return buf

    def enqueue_frame(self, frame_data_dict):
        """
        Adds a frame to the recording queue.
        frame_data_dict should contain 'frame' (the packed raw buffer) and optionally
        'timestamp' and 'stride'. Called from the capture thread, one caller at a time.
        """
        with self._lock:
            if not self.is_recording or self._stop_event.is_set():
                return

        timestamp = float(frame_data_dict.get('timestamp', time.time()))
        if timestamp == self._last_timestamp:
            return  # same camera frame delivered twice
        self._last_timestamp = timestamp

        buf = self._normalize_frame(frame_data_dict)
        if buf is None:
            return

        payload = {'frame': buf, 'timestamp': timestamp}

        with self._lock:
            if not self.is_recording or self._stop_event.is_set():
                return
            try:
                self.queue.put_nowait(payload)
            except queue.Full:
                self.dropped_frames += 1

    def run(self):
        try:
            with open(self.filepath, 'wb') as f:
                # Write Header
                # Magic 'TRV1' (4 bytes), Width (uint32), Height (uint32), FPS (float32)
                header = struct.pack('<4sIIf', b'TRV1', self.width, self.height, self.fps)
                f.write(header)
                self.bytes_written += len(header)

                frames_since_flush = 0
                while not self._stop_event.is_set() or not self.queue.empty():
                    try:
                        item = self.queue.get(timeout=0.1)
                    except queue.Empty:
                        continue

                    if item is None:
                        self.queue.task_done()
                        break

                    raw_buffer = item['frame']
                    timestamp = float(item['timestamp'])

                    # Compress the raw buffer
                    compressed_payload = zlib.compress(raw_buffer.tobytes(), level=1)

                    # Write Frame Block
                    # Marker 'FRME' (4 bytes), Timestamp (float64), Payload Size (uint32)
                    payload_size = len(compressed_payload)
                    block_header = struct.pack('<4sdI', b'FRME', timestamp, payload_size)

                    f.write(block_header)
                    f.write(compressed_payload)

                    self.bytes_written += len(block_header) + payload_size
                    self.frames_written += 1
                    frames_since_flush += 1
                    if frames_since_flush >= 10:
                        f.flush()
                        frames_since_flush = 0

                    self.queue.task_done()

                f.flush()

        except (OSError, struct.error, zlib.error) as e:
            self.error = e
            logger.error("Could not write %s: %s", self.filepath, e)
            if self._on_error is not None:
                try:
                    self._on_error(e)
                except Exception:
                    logger.exception("on_error callback failed")
        finally:
            with self._lock:
                self.is_recording = False

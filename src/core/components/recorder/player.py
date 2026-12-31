import math
import os
import statistics
import struct
import threading
import time
import zlib

import numpy as np

MAX_PAYLOAD_SIZE = 32 * 1024 * 1024
TIMELAPSE_MIN_INTERVAL_S = 0.5  # cameras send at least 5 fps, timelapses 1 frame/s or less
TIMELAPSE_PLAYBACK_FPS = 10.0


class RecordingPlayer(threading.Thread):
    """
    Reads a .trv file and pushes frames to the application context state
    to simulate a live camera feed. Supports pause, stepping, and seeking.
    """

    def __init__(self, filepath, context):
        super().__init__(daemon=True)
        self.filepath = filepath
        self.context = context
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._wakeup = threading.Condition(self._lock)

        self.is_playing = False
        self.is_paused = False
        self._step_request = 0
        self._force_read = False

        self.width = 0
        self.height = 0
        self.fps = 30.0

        self.frame_offsets = []
        self.frame_timestamps = []
        self.current_frame_idx = 0
        self.error = None

        self._scan_file()

        # Median: one long gap in a normal recording does not make it a timelapse.
        gaps = [b - a for a, b in zip(self.frame_timestamps, self.frame_timestamps[1:])]
        gaps = [gap for gap in gaps if math.isfinite(gap)]
        self.frame_interval = statistics.median(gaps) if gaps else 0.0
        self.is_timelapse = self.frame_interval >= TIMELAPSE_MIN_INTERVAL_S
        # Frames per second, or None to follow the recorded timing
        self.playback_fps = TIMELAPSE_PLAYBACK_FPS if self.is_timelapse else None

    def _log(self, message):
        """Show a message in the console, from any thread."""
        self.context.post('LOG_MESSAGE', message)

    def _scan_file(self):
        """Pre-scan the file to build a validated index of complete frame offsets."""
        try:
            with open(self.filepath, 'rb') as f:
                file_size = os.fstat(f.fileno()).st_size
                header_data = f.read(16)
                if len(header_data) < 16:
                    return

                magic, width, height, fps = struct.unpack('<4sIIf', header_data)
                if magic != b'TRV1' or width <= 0 or height <= 0:
                    return

                self.width = width
                self.height = height
                self.fps = fps if (math.isfinite(fps) and 0.1 <= fps <= 1000.0) else 30.0

                while True:
                    offset = f.tell()
                    if offset + 16 > file_size:
                        break

                    block_header_data = f.read(16)
                    if len(block_header_data) < 16:
                        break

                    marker, timestamp, payload_size = struct.unpack('<4sdI', block_header_data)
                    if marker != b'FRME':
                        break
                    if payload_size == 0 or payload_size > MAX_PAYLOAD_SIZE:
                        break
                    if offset + 16 + payload_size > file_size:
                        break

                    self.frame_offsets.append(offset)
                    self.frame_timestamps.append(float(timestamp))
                    f.seek(payload_size, os.SEEK_CUR)
        except (OSError, struct.error) as e:
            self.error = e
            self._log(f"Error indexing recording: {e}")

    def stop_playback(self, timeout=2.0):
        """Signal playback to stop and wait for the worker thread to exit."""
        with self._wakeup:
            self._stop_event.set()
            self.is_playing = False
            self._wakeup.notify_all()
        if self.is_alive():
            self.join(timeout=timeout)
        return not self.is_alive()

    def toggle_pause(self):
        """Toggle pause state; rewind to frame 0 if resuming from EOF."""
        with self._wakeup:
            if self.is_paused and self.frame_offsets and self.current_frame_idx >= len(self.frame_offsets) - 1:
                self.current_frame_idx = 0
                self._force_read = True
            self.is_paused = not self.is_paused
            self._wakeup.notify_all()

    def step_frame(self, direction):
        """Auto-pause if needed and accumulate a step request by `direction` frames."""
        with self._wakeup:
            self.is_paused = True
            self._step_request += int(direction)
            self._wakeup.notify_all()

    def seek_frame(self, frame_idx):
        """Seek to a specific frame index within bounds."""
        idx = int(frame_idx)
        with self._wakeup:
            if 0 <= idx < len(self.frame_offsets):
                self.current_frame_idx = idx
                self._step_request = 0
                self._force_read = True
                self._wakeup.notify_all()

    def set_playback_fps(self, fps):
        """Play at a fixed rate, or follow the recorded timing with None."""
        if fps is not None:
            fps = float(fps)
            if not math.isfinite(fps) or fps <= 0:
                raise ValueError(f"Invalid playback fps: {fps}")
        with self._wakeup:
            self.playback_fps = fps
            self._wakeup.notify_all()

    def run(self):
        with self._wakeup:
            if self._stop_event.is_set():
                self.is_playing = False
                return
            self.is_playing = True
            if self.is_paused:
                self._force_read = True

        if not self.frame_offsets:
            self._log("Error: No frames found in recording.")
            with self._lock:
                self.is_playing = False
            return

        default_delay = 1.0 / self.fps if (math.isfinite(self.fps) and self.fps > 0) else 1.0 / 30.0
        expected_raw_size = self.height * self.width * 2
        total_frames = len(self.frame_offsets)

        try:
            with open(self.filepath, 'rb') as f:
                while True:
                    with self._wakeup:
                        while (
                            self.is_paused
                            and not self._stop_event.is_set()
                            and self._step_request == 0
                            and not self._force_read
                        ):
                            self._wakeup.wait(timeout=0.1)

                        if self._stop_event.is_set():
                            break

                        if self._step_request != 0:
                            self.current_frame_idx = max(
                                0,
                                min(self.current_frame_idx + self._step_request, total_frames - 1),
                            )
                            self._step_request = 0
                        elif self._force_read:
                            self._force_read = False

                        idx = self.current_frame_idx
                        offset = self.frame_offsets[idx]

                    frame_start = time.monotonic()

                    f.seek(offset)
                    block_header_data = f.read(16)
                    if len(block_header_data) < 16:
                        break

                    marker, timestamp, payload_size = struct.unpack('<4sdI', block_header_data)
                    if marker != b'FRME' or payload_size == 0 or payload_size > MAX_PAYLOAD_SIZE:
                        self._log(f"Error: Corrupt frame header at index {idx}.")
                        break

                    compressed_payload = f.read(payload_size)
                    if len(compressed_payload) < payload_size:
                        self._log(f"Error: Truncated payload at frame {idx}.")
                        break

                    try:
                        raw_buffer = zlib.decompress(compressed_payload)
                        if len(raw_buffer) != expected_raw_size:
                            self._log(
                                f"Error: Unexpected frame size at index {idx} "
                                f"({len(raw_buffer)} != {expected_raw_size})."
                            )
                        else:
                            frozen_data = {
                                'frame': np.frombuffer(raw_buffer, dtype=np.uint8).copy(),
                                'width': self.width,
                                'height': self.height,
                                'stride': self.width * 2,
                                'timestamp': time.time(),
                                'recorded_timestamp': float(timestamp),
                                'frame_index': idx,
                                'source': 'playback',
                            }
                            with self._lock:
                                if not self._stop_event.is_set():
                                    self.context.state['frozen_frame_data'] = frozen_data
                    except zlib.error as e:
                        self._log(f"Error decompressing frame {idx}: {e}")

                    with self._wakeup:
                        if self._stop_event.is_set():
                            break
                        if not self.is_paused and not self._force_read:
                            if idx >= total_frames - 1:
                                self.is_paused = True
                                self.current_frame_idx = total_frames - 1
                            else:
                                if self.playback_fps is not None:
                                    delay = 1.0 / self.playback_fps
                                else:
                                    dt = self.frame_timestamps[idx + 1] - self.frame_timestamps[idx]
                                    delay = dt if (math.isfinite(dt) and 0.001 <= dt <= 2.0) else default_delay
                                self.current_frame_idx = idx + 1
                                elapsed = time.monotonic() - frame_start
                                remaining = delay - elapsed
                                if remaining > 0:
                                    self._wakeup.wait(timeout=remaining)

            if not self._stop_event.is_set():
                self._log("Recording playback finished.")

        except (OSError, struct.error, zlib.error) as e:
            self.error = e
            self._log(f"Error playing recording: {e}")
        finally:
            with self._lock:
                self.is_playing = False

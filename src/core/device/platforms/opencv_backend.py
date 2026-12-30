import logging
import os
import sys

import cv2
import threading
import time
import numpy as np

from src.core.device.base import BaseDeviceBackend, CaptureError

logger = logging.getLogger(__name__)

TC001_WIDTH = 256
TC001_HEIGHT = 384
TC001_FPS = 25
TC001_BPP = 2
TC001_STRIDE = TC001_WIDTH * TC001_BPP
TC001_FRAME_BYTES = TC001_HEIGHT * TC001_STRIDE
MAX_PROBE_DEVICES = 10
MAX_CONSECUTIVE_READ_FAILURES = 60


def _get_preferred_backends(platform: str | None = None) -> list[int]:
    target = sys.platform if platform is None else platform
    if target == 'win32':
        # DSHOW can ignore CONVERT_RGB=0 and return BGR, which destroys the Y14 data.
        return [cv2.CAP_MSMF, cv2.CAP_DSHOW]
    if target.startswith('linux'):
        return [cv2.CAP_V4L2]
    return [cv2.CAP_ANY]


def _get_preferred_fourccs(platform: str | None = None) -> tuple[str, ...]:
    target = sys.platform if platform is None else platform
    if target == 'win32':
        return ('YUY2',)  # Windows has no 'YUYV' format: trying it only repeats the probe
    return ('YUYV', 'YUY2') if target.startswith('linux') else ('YUY2', 'YUYV')


def _read_text(path: str) -> str | None:
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            return f.read().strip()
    except OSError:
        return None


def _enumerate_linux_v4l2_candidates(sysfs_dir: str = '/sys/class/video4linux') -> list[tuple[int, str]]:
    fallback = [(i, f'Camera {i}') for i in range(MAX_PROBE_DEVICES)]
    try:
        entries = os.listdir(sysfs_dir)
    except OSError:
        return fallback

    candidates: list[tuple[int, str]] = []
    for entry in entries:
        if not entry.startswith('video') or not entry[5:].isdigit():
            continue
        idx = int(entry[5:])
        entry_path = os.path.join(sysfs_dir, entry)
        index_path = os.path.join(entry_path, 'index')
        if os.path.isfile(index_path) and _read_text(index_path) != '0':
            continue
        name = _read_text(os.path.join(entry_path, 'name')) or f'Video {idx}'
        candidates.append((idx, name))

    return sorted(candidates, key=lambda item: item[0]) if candidates else fallback


def is_tc001_resolution(width: int, height: int) -> bool:
    return width == TC001_WIDTH and height == TC001_HEIGHT


def _capture_size(cap) -> tuple[int, int]:
    return int(round(cap.get(cv2.CAP_PROP_FRAME_WIDTH))), int(round(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))


def _configure_tc001_capture(cap, fourcc: str) -> tuple[int, int]:
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, TC001_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, TC001_HEIGHT)
    size = _capture_size(cap)
    if not is_tc001_resolution(*size):
        return size  # another camera: skip the remaining settings, each can restart it
    cap.set(cv2.CAP_PROP_FPS, TC001_FPS)
    # Set CONVERT_RGB last so backends don't reset it on mode/FOURCC changes.
    cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
    return _capture_size(cap)


def extract_raw_yuy2_frame(
    frame: np.ndarray | None,
    width: int = TC001_WIDTH,
    height: int = TC001_HEIGHT,
) -> tuple[np.ndarray, int] | None:
    if not isinstance(frame, np.ndarray) or frame.size == 0:
        return None
    # Reject 3-channel RGB/BGR explicitly — conversion destroys Y14 data.
    if frame.ndim == 3 and frame.shape[2] == 3:
        return None

    row_bytes = width * TC001_BPP
    expected_bytes = height * row_bytes

    if frame.dtype == np.uint8:
        if frame.ndim == 3 and frame.shape == (height, width, TC001_BPP):
            return np.ascontiguousarray(frame).reshape(-1).copy(), row_bytes
        if frame.ndim == 2 and frame.shape[0] == height and frame.shape[1] >= row_bytes:
            return np.ascontiguousarray(frame).reshape(-1).copy(), int(frame.shape[1])
        if (frame.ndim == 2 and frame.shape == (1, expected_bytes)) or (frame.ndim == 1 and frame.size == expected_bytes):
            return np.ascontiguousarray(frame).reshape(-1).copy(), row_bytes
        return None

    if frame.dtype == np.uint16 and frame.ndim == 2 and frame.shape == (height, width):
        return np.ascontiguousarray(frame).view(np.uint8).reshape(-1).copy(), row_bytes

    return None


class OpenCVDeviceBackend(BaseDeviceBackend):
    """
    OpenCV-based UVC capture backend for Linux (V4L2) and Windows (DSHOW/MSMF).
    Preserves raw YUY2 bytes so the TC001 14-in-16-bit radiometric half stays intact.
    """

    def __init__(self):
        super().__init__()
        self.devices: list[str] = []
        self.device_indices: list[int] = []
        self._discovered: list[dict] = []

    def get_device_names(self) -> list[str]:
        self.devices, self.device_indices, self._discovered = [], [], []
        candidates = (
            _enumerate_linux_v4l2_candidates()
            if sys.platform.startswith('linux')
            else [(i, f'Camera {i}') for i in range(MAX_PROBE_DEVICES)]
        )
        backends = _get_preferred_backends()
        fourccs = _get_preferred_fourccs()

        # One full pass per backend: the same index can be another camera in another backend.
        for backend in backends:
            if self._discovered:
                break
            for idx, label in candidates:
                for fourcc in fourccs:
                    cap = cv2.VideoCapture(idx, backend)
                    try:
                        if not cap.isOpened():
                            continue
                        actual_w, actual_h = _configure_tc001_capture(cap, fourcc)
                        if not is_tc001_resolution(actual_w, actual_h):
                            continue
                        ret, sample = cap.read()
                        if ret:
                            if extract_raw_yuy2_frame(sample, actual_w, actual_h) is None:
                                continue
                        elif int(round(cap.get(cv2.CAP_PROP_CONVERT_RGB))) != 0:
                            continue

                        name = f'{label} (TC001 #{idx})'
                        self.devices.append(name)
                        self.device_indices.append(idx)
                        self._discovered.append({'index': idx, 'backend': backend, 'fourcc': fourcc, 'name': name})
                        break
                    finally:
                        cap.release()

        return self.devices

    def _resolve_target(self, device_index: int) -> tuple[int, int, str]:
        if 0 <= device_index < len(self._discovered):
            entry = self._discovered[device_index]
            return entry['index'], entry['backend'], entry['fourcc']
        real_index = self.device_indices[device_index] if 0 <= device_index < len(self.device_indices) else device_index
        return real_index, _get_preferred_backends()[0], _get_preferred_fourccs()[0]

    def _capture_loop(self, device_index: int, stop_event: threading.Event) -> None:
        real_index, backend, fourcc = self._resolve_target(device_index)
        cap = cv2.VideoCapture(real_index, backend)
        consecutive_failures = 0
        warned_invalid = False
        try:
            if not cap.isOpened():
                raise CaptureError(f'Cannot open camera #{real_index}: unplugged, in use, or access refused')
            actual_w, actual_h = _configure_tc001_capture(cap, fourcc)
            if not is_tc001_resolution(actual_w, actual_h):
                raise CaptureError(f'Unexpected resolution {actual_w}x{actual_h} on camera #{real_index}')

            while not stop_event.is_set():
                ret, frame = cap.read()
                if not ret:
                    consecutive_failures += 1
                    if consecutive_failures >= MAX_CONSECUTIVE_READ_FAILURES or not cap.isOpened():
                        raise CaptureError('The camera stopped responding (unplugged?)')
                    time.sleep(0.01)
                    continue

                consecutive_failures = 0
                extracted = extract_raw_yuy2_frame(frame, actual_w, actual_h)
                if extracted is None:
                    if not warned_invalid:
                        logger.warning('Dropping invalid frames (shape=%s, dtype=%s) on #%s', getattr(frame, "shape", None), getattr(frame, "dtype", None), real_index)
                        warned_invalid = True
                    continue

                raw_flat, stride = extracted
                self._publish_frame(stop_event, raw_flat, actual_w, actual_h, stride)
        finally:
            cap.release()

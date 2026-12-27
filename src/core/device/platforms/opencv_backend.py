import os
import sys

# Suppress OpenCV warnings (must be set before cv2 import)
os.environ.setdefault('OPENCV_LOG_LEVEL', 'FATAL')

import cv2
import threading
import time
import numpy as np

from src.core.device.base import BaseDeviceBackend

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
        return [cv2.CAP_DSHOW, cv2.CAP_MSMF]
    if target.startswith('linux'):
        return [cv2.CAP_V4L2]
    return [cv2.CAP_ANY]


def _get_preferred_fourccs(platform: str | None = None) -> tuple[str, ...]:
    target = sys.platform if platform is None else platform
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


def _configure_tc001_capture(cap, fourcc: str) -> tuple[int, int]:
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, TC001_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, TC001_HEIGHT)
    cap.set(cv2.CAP_PROP_FPS, TC001_FPS)
    # Set CONVERT_RGB last so backends don't reset it on mode/FOURCC changes.
    cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
    return int(round(cap.get(cv2.CAP_PROP_FRAME_WIDTH))), int(round(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))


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
        self.frame_lock = threading.Lock()
        self.shared_frame_data = {
            'latest_frame': None,
            'width': 0,
            'height': 0,
            'stride': 0,
            'is_planar': False,
            'timestamp': 0.0,
        }
        self.capture_thread = None
        self.session_active = False
        self.devices: list[str] = []
        self.device_indices: list[int] = []
        self._discovered: list[dict] = []

    def _clear_frame(self):
        with self.frame_lock:
            self.shared_frame_data['latest_frame'] = None
            self.shared_frame_data['width'] = 0
            self.shared_frame_data['height'] = 0
            self.shared_frame_data['stride'] = 0
            self.shared_frame_data['timestamp'] = 0.0

    def get_device_names(self) -> list[str]:
        self.devices, self.device_indices, self._discovered = [], [], []
        candidates = (
            _enumerate_linux_v4l2_candidates()
            if sys.platform.startswith('linux')
            else [(i, f'Camera {i}') for i in range(MAX_PROBE_DEVICES)]
        )
        backends = _get_preferred_backends()
        fourccs = _get_preferred_fourccs()

        for idx, label in candidates:
            found = False
            for backend in backends:
                if found:
                    break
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
                        found = True
                        break
                    finally:
                        cap.release()

        return self.devices

    def start(self, device_index: int):
        if self.session_active:
            return
        self._clear_frame()
        self.session_active = True
        self.capture_thread = threading.Thread(target=self._capture_loop, args=(device_index,), daemon=True)
        self.capture_thread.start()

    def stop(self):
        self.session_active = False
        if self.capture_thread:
            self.capture_thread.join(timeout=2.0)
            self.capture_thread = None
        self._clear_frame()

    def _resolve_target(self, device_index: int) -> tuple[int, int, str]:
        if 0 <= device_index < len(self._discovered):
            entry = self._discovered[device_index]
            return entry['index'], entry['backend'], entry['fourcc']
        real_index = self.device_indices[device_index] if 0 <= device_index < len(self.device_indices) else device_index
        return real_index, _get_preferred_backends()[0], _get_preferred_fourccs()[0]

    def _capture_loop(self, device_index: int):
        real_index, backend, fourcc = self._resolve_target(device_index)
        cap = cv2.VideoCapture(real_index, backend)
        consecutive_failures = 0
        warned_invalid = False
        try:
            if not cap.isOpened():
                print(f'[OpenCVBackend] Failed to open device #{real_index} (backend={backend})')
                return
            actual_w, actual_h = _configure_tc001_capture(cap, fourcc)
            if not is_tc001_resolution(actual_w, actual_h):
                print(f'[OpenCVBackend] Unexpected resolution {actual_w}x{actual_h} on device #{real_index}')
                return

            while self.session_active and cap.isOpened():
                ret, frame = cap.read()
                if not ret:
                    consecutive_failures += 1
                    if consecutive_failures >= MAX_CONSECUTIVE_READ_FAILURES:
                        print(f'[OpenCVBackend] Stopping after {consecutive_failures} read failures on #{real_index}')
                        break
                    time.sleep(0.01)
                    continue

                consecutive_failures = 0
                extracted = extract_raw_yuy2_frame(frame, actual_w, actual_h)
                if extracted is None:
                    if not warned_invalid:
                        print(f'[OpenCVBackend] Dropping invalid frame (shape={getattr(frame, "shape", None)}, dtype={getattr(frame, "dtype", None)}) on #{real_index}')
                        warned_invalid = True
                    continue

                raw_flat, stride = extracted
                with self.frame_lock:
                    self.shared_frame_data['latest_frame'] = raw_flat
                    self.shared_frame_data['width'] = actual_w
                    self.shared_frame_data['height'] = actual_h
                    self.shared_frame_data['stride'] = stride
                    self.shared_frame_data['timestamp'] = time.time()
        finally:
            cap.release()
            self.session_active = False

    def get_latest_frame(self) -> dict | None:
        with self.frame_lock:
            if self.shared_frame_data['latest_frame'] is None:
                return None
            return {
                'frame': self.shared_frame_data['latest_frame'],
                'width': self.shared_frame_data['width'],
                'height': self.shared_frame_data['height'],
                'stride': self.shared_frame_data['stride'],
                'timestamp': self.shared_frame_data['timestamp'],
            }

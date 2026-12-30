import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.core.device.platforms.opencv_backend import (
    MAX_PROBE_DEVICES,
    TC001_FRAME_BYTES,
    TC001_HEIGHT,
    TC001_STRIDE,
    TC001_WIDTH,
    OpenCVDeviceBackend,
    _enumerate_linux_v4l2_candidates,
    extract_raw_yuy2_frame,
)
from src.core.processor import process_thermal_frame
from src.utils.functions import to_raw


def _build_synthetic_yuy2_bytes(thermal_16bit: np.ndarray) -> np.ndarray:
    """Build a packed (384, 256, 2) uint8 frame with Y14 data in the bottom half."""
    frame = np.zeros((TC001_HEIGHT, TC001_WIDTH, 2), dtype=np.uint8)
    # Fill top half (ISP preview) with a deterministic pattern
    frame[:192, :, 0] = 100
    frame[:192, :, 1] = 128
    # Pack bottom half as little-endian uint16
    bottom_bytes = np.ascontiguousarray(thermal_16bit.astype('<u2')).view(np.uint8)
    frame[192:, :, :] = bottom_bytes.reshape(192, TC001_WIDTH, 2)
    return frame


class _FakeCapture:
    """Mock cv2.VideoCapture supporting mode checks and scripted reads."""

    def __init__(
        self,
        opened: bool = True,
        width: int = TC001_WIDTH,
        height: int = TC001_HEIGHT,
        frames: list[tuple[bool, np.ndarray | None]] | None = None,
        convert_rgb: float = 0.0,
        force_convert_rgb: bool = False,
        repeat_last: bool = False,
    ):
        self._opened = opened
        self.width = width
        self.height = height
        self._frames = list(frames) if frames is not None else []
        self._convert_rgb = convert_rgb
        self._force_convert_rgb = force_convert_rgb
        self._repeat_last = repeat_last
        self.released = False
        self.props_set: list[tuple[int, float]] = []
        self._read_idx = 0

    def isOpened(self) -> bool:
        return self._opened

    def set(self, prop_id: int, value: float) -> bool:
        self.props_set.append((prop_id, value))
        if prop_id == cv2.CAP_PROP_CONVERT_RGB and not self._force_convert_rgb:
            self._convert_rgb = value
        return True

    def get(self, prop_id: int) -> float:
        if prop_id == cv2.CAP_PROP_FRAME_WIDTH:
            return float(self.width)
        if prop_id == cv2.CAP_PROP_FRAME_HEIGHT:
            return float(self.height)
        if prop_id == cv2.CAP_PROP_CONVERT_RGB:
            return float(self._convert_rgb)
        return 0.0

    def read(self):
        if not self._frames:
            return False, None
        if self._read_idx < len(self._frames):
            result = self._frames[self._read_idx]
            self._read_idx += 1
            return result
        if self._repeat_last:
            return self._frames[-1]
        return False, None

    def release(self):
        self.released = True
        self._opened = False


class TestExtractRawYuy2Frame(unittest.TestCase):
    def setUp(self):
        self.thermal = np.full((192, TC001_WIDTH), to_raw(25.0), dtype=np.uint16)
        self.packed_3d = _build_synthetic_yuy2_bytes(self.thermal)
        self.expected_flat = self.packed_3d.reshape(-1)

    def test_layout_3d_height_width_2(self):
        result = extract_raw_yuy2_frame(self.packed_3d)
        self.assertIsNotNone(result)
        flat, stride = result
        self.assertEqual(stride, TC001_STRIDE)
        self.assertEqual(flat.dtype, np.uint8)
        self.assertEqual(flat.shape, (TC001_FRAME_BYTES,))
        np.testing.assert_array_equal(flat, self.expected_flat)

    def test_layout_2d_exact_and_padded_stride(self):
        padded_stride = 528
        padded = np.zeros((TC001_HEIGHT, padded_stride), dtype=np.uint8)
        padded[:, :TC001_STRIDE] = self.packed_3d.reshape(TC001_HEIGHT, TC001_STRIDE)

        result = extract_raw_yuy2_frame(padded)
        self.assertIsNotNone(result)
        flat, stride = result
        self.assertEqual(stride, padded_stride)
        self.assertEqual(flat.shape, (TC001_HEIGHT * padded_stride,))
        np.testing.assert_array_equal(flat, padded.reshape(-1))

    def test_layout_2d_single_row_flat(self):
        row_flat = self.expected_flat.reshape(1, TC001_FRAME_BYTES)
        result = extract_raw_yuy2_frame(row_flat)
        self.assertIsNotNone(result)
        flat, stride = result
        self.assertEqual(stride, TC001_STRIDE)
        np.testing.assert_array_equal(flat, self.expected_flat)

    def test_layout_1d_flat(self):
        result = extract_raw_yuy2_frame(self.expected_flat)
        self.assertIsNotNone(result)
        flat, stride = result
        self.assertEqual(stride, TC001_STRIDE)
        np.testing.assert_array_equal(flat, self.expected_flat)
        # Verify returned array is an independent copy
        self.assertFalse(np.shares_memory(flat, self.expected_flat))

    def test_layout_2d_uint16(self):
        as_u16 = np.ascontiguousarray(self.expected_flat).view('<u2').reshape(TC001_HEIGHT, TC001_WIDTH)
        result = extract_raw_yuy2_frame(as_u16)
        self.assertIsNotNone(result)
        flat, stride = result
        self.assertEqual(stride, TC001_STRIDE)
        np.testing.assert_array_equal(flat, self.expected_flat)

    def test_rejections(self):
        bgr = np.zeros((TC001_HEIGHT, TC001_WIDTH, 3), dtype=np.uint8)
        wrong_res = np.zeros((480, 640, 2), dtype=np.uint8)
        empty = np.array([], dtype=np.uint8)
        wrong_dtype = np.zeros((TC001_HEIGHT, TC001_WIDTH, 2), dtype=np.float32)
        short_2d = np.zeros((TC001_HEIGHT, TC001_STRIDE - 2), dtype=np.uint8)

        for bad in (None, empty, bgr, wrong_res, wrong_dtype, short_2d):
            with self.subTest(bad=None if bad is None else (bad.shape, bad.dtype)):
                self.assertIsNone(extract_raw_yuy2_frame(bad))

    def test_end_to_end_process_thermal_frame_exact_temperatures(self):
        min_raw = (to_raw(15.5) // 4) * 4
        max_raw = (to_raw(42.0) // 4) * 4
        thermal = np.full((192, TC001_WIDTH), min_raw, dtype=np.uint16)
        thermal[50:100, 100:150] = max_raw
        packed = _build_synthetic_yuy2_bytes(thermal)

        # Verify both exact and padded stride survive round-trip into processor
        padded = np.full((TC001_HEIGHT, 528), 0xAA, dtype=np.uint8)
        padded[:, :TC001_STRIDE] = packed.reshape(TC001_HEIGHT, TC001_STRIDE)

        for candidate in (packed, padded):
            raw_flat, stride = extract_raw_yuy2_frame(candidate)
            heatmap, info, _ = process_thermal_frame(
                raw_flat,
                TC001_WIDTH,
                TC001_HEIGHT,
                stride,
                {'colormap_code': cv2.COLORMAP_INFERNO, 'scale': 1},
            )
            self.assertIsNotNone(heatmap)
            self.assertEqual(info['min_raw'], min_raw)
            self.assertEqual(info['max_raw'], max_raw)
            expected_min_c = round(min_raw / 64.0 - 273.15, 1)
            expected_max_c = round(max_raw / 64.0 - 273.15, 1)
            self.assertEqual(info['min_c'], expected_min_c)
            self.assertEqual(info['max_c'], expected_max_c)


class TestEnumerateLinuxV4l2Candidates(unittest.TestCase):
    def test_filters_metadata_reads_name_and_sorts_numerically(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            nodes = {
                'video10': ('0', 'USB Thermal Ten'),
                'video2': ('0', 'TC001'),
                'video3': ('1', 'TC001 Metadata'),
                'video0': (None, ''),
                'not_video': ('0', 'Ignored'),
            }
            for node, (idx_val, name_val) in nodes.items():
                path = os.path.join(tmpdir, node)
                os.makedirs(path)
                if idx_val is not None:
                    with open(os.path.join(path, 'index'), 'w', encoding='utf-8') as f:
                        f.write(f'{idx_val}\n')
                if name_val:
                    with open(os.path.join(path, 'name'), 'w', encoding='utf-8') as f:
                        f.write(f'{name_val}\n')

            candidates = _enumerate_linux_v4l2_candidates(tmpdir)
            self.assertEqual(
                candidates,
                [
                    (0, 'Video 0'),
                    (2, 'TC001'),
                    (10, 'USB Thermal Ten'),
                ],
            )

    def test_missing_dir_falls_back(self):
        missing = os.path.join(tempfile.gettempdir(), 'nonexistent_v4l2_sysfs_test_dir')
        candidates = _enumerate_linux_v4l2_candidates(missing)
        self.assertEqual(candidates, [(i, f'Camera {i}') for i in range(MAX_PROBE_DEVICES)])


class TestOpenCVDeviceBackend(unittest.TestCase):
    def _sample_yuy2(self) -> np.ndarray:
        thermal = np.full((192, TC001_WIDTH), to_raw(22.0), dtype=np.uint16)
        return _build_synthetic_yuy2_bytes(thermal)

    def test_win32_msmf_first_filters_webcam_and_skips_dshow(self):
        valid_yuy2 = self._sample_yuy2()
        calls: list[tuple[int, int]] = []
        created_caps: list[_FakeCapture] = []

        def fake_video_capture(idx, backend):
            calls.append((idx, backend))
            if idx == 0:
                cap = _FakeCapture(opened=True, width=640, height=480)
            elif idx == 1 and backend == cv2.CAP_MSMF:
                cap = _FakeCapture(
                    opened=True,
                    width=TC001_WIDTH,
                    height=TC001_HEIGHT,
                    frames=[(True, valid_yuy2)],
                )
            else:
                cap = _FakeCapture(opened=False)
            created_caps.append(cap)
            return cap

        backend_obj = OpenCVDeviceBackend()
        with (
            patch('src.core.device.platforms.opencv_backend.sys.platform', 'win32'),
            patch('src.core.device.platforms.opencv_backend.cv2.VideoCapture', side_effect=fake_video_capture),
        ):
            devices = backend_obj.get_device_names()

        self.assertEqual(len(devices), 1)
        self.assertIn('TC001 #1', devices[0])
        self.assertEqual(backend_obj._discovered[0]['backend'], cv2.CAP_MSMF)
        self.assertEqual(backend_obj._discovered[0]['index'], 1)
        # Each index is opened once, and DSHOW is not needed
        self.assertEqual(calls, [(i, cv2.CAP_MSMF) for i in range(MAX_PROBE_DEVICES)])
        # The webcam is rejected before the settings that would restart it
        self.assertNotIn(cv2.CAP_PROP_FPS, [prop for prop, _ in created_caps[0].props_set])
        self.assertTrue(all(cap.released for cap in created_caps))

    def test_win32_falls_back_to_dshow_when_msmf_finds_nothing(self):
        bgr_frame = np.zeros((TC001_HEIGHT, TC001_WIDTH, 3), dtype=np.uint8)
        created_caps: list[_FakeCapture] = []

        def fake_video_capture(idx, backend):
            # MSMF only gives BGR for camera 1. DSHOW has the raw camera at another index.
            frames = {
                (1, cv2.CAP_MSMF): bgr_frame,
                (0, cv2.CAP_DSHOW): self._sample_yuy2(),
            }.get((idx, backend))
            cap = _FakeCapture(opened=frames is not None, frames=[(True, frames)])
            created_caps.append(cap)
            return cap

        backend_obj = OpenCVDeviceBackend()
        with (
            patch('src.core.device.platforms.opencv_backend.sys.platform', 'win32'),
            patch('src.core.device.platforms.opencv_backend.cv2.VideoCapture', side_effect=fake_video_capture),
        ):
            devices = backend_obj.get_device_names()

        self.assertEqual(devices, ['Camera 0 (TC001 #0)'])
        self.assertEqual(backend_obj._discovered[0]['backend'], cv2.CAP_DSHOW)
        self.assertTrue(all(cap.released for cap in created_caps))

    def test_linux_uses_v4l2_and_accepts_slow_warmup_when_convert_rgb_zero(self):
        calls: list[tuple[int, int]] = []

        def fake_video_capture(idx, backend):
            calls.append((idx, backend))
            if idx == 2:
                return _FakeCapture(
                    opened=True,
                    width=TC001_WIDTH,
                    height=TC001_HEIGHT,
                    frames=[(False, None)],
                    convert_rgb=0.0,
                )
            return _FakeCapture(opened=False)

        backend_obj = OpenCVDeviceBackend()
        with (
            patch('src.core.device.platforms.opencv_backend.sys.platform', 'linux'),
            patch(
                'src.core.device.platforms.opencv_backend._enumerate_linux_v4l2_candidates',
                return_value=[(2, 'TC001')],
            ),
            patch('src.core.device.platforms.opencv_backend.cv2.VideoCapture', side_effect=fake_video_capture),
        ):
            devices = backend_obj.get_device_names()

        self.assertEqual(devices, ['TC001 (TC001 #2)'])
        self.assertTrue(all(b == cv2.CAP_V4L2 for _, b in calls))
        self.assertEqual(backend_obj._discovered[0]['fourcc'], 'YUYV')

    def test_start_publish_drop_bgr_and_stop_lifecycle(self):
        valid_yuy2 = self._sample_yuy2()
        bgr_frame = np.zeros((TC001_HEIGHT, TC001_WIDTH, 3), dtype=np.uint8)
        bgr_only_delivered = threading.Event()
        cap_holder: list[_FakeCapture] = []

        class _LifecycleCapture(_FakeCapture):
            def read(self):
                if self._read_idx == 0:
                    self._read_idx += 1
                    return True, bgr_frame
                if self._read_idx == 1:
                    self._read_idx += 1
                    bgr_only_delivered.set()
                    return True, valid_yuy2
                time.sleep(0.01)
                return True, valid_yuy2

        def fake_video_capture(idx, backend):
            cap = _LifecycleCapture(opened=True, width=TC001_WIDTH, height=TC001_HEIGHT)
            cap_holder.append(cap)
            return cap

        backend_obj = OpenCVDeviceBackend()
        backend_obj.device_indices = [3]
        backend_obj._discovered = [{
            'index': 3,
            'backend': cv2.CAP_V4L2,
            'fourcc': 'YUYV',
            'name': 'TC001 (TC001 #3)',
        }]

        with patch('src.core.device.platforms.opencv_backend.cv2.VideoCapture', side_effect=fake_video_capture):
            backend_obj.start(0)
            self.assertTrue(bgr_only_delivered.wait(timeout=2.0))

            # Wait briefly for valid frame to be published
            deadline = time.time() + 2.0
            latest = None
            while time.time() < deadline:
                latest = backend_obj.get_latest_frame()
                if latest is not None:
                    break
                time.sleep(0.005)

            self.assertIsNotNone(latest)
            self.assertEqual(latest['width'], TC001_WIDTH)
            self.assertEqual(latest['height'], TC001_HEIGHT)
            self.assertEqual(latest['stride'], TC001_STRIDE)
            self.assertEqual(latest['frame'].shape, (TC001_FRAME_BYTES,))
            self.assertGreater(latest['timestamp'], 0.0)
            # Confirm CONVERT_RGB=0 was set last
            self.assertEqual(cap_holder[0].props_set[-1], (cv2.CAP_PROP_CONVERT_RGB, 0))

            thread = backend_obj.capture_thread
            backend_obj.stop()
            self.assertFalse(thread.is_alive())
            self.assertIsNone(backend_obj.capture_thread)
            self.assertIsNone(backend_obj.get_latest_frame())
            self.assertTrue(cap_holder[0].released)


if __name__ == '__main__':
    unittest.main()

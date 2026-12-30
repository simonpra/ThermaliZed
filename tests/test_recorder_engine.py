import os
import struct
import tempfile
import threading
import unittest
import zlib

import numpy as np

from src.core.components.recorder.engine import RecordingEngine
from src.core.processor import process_thermal_frame


def _make_frame(width=256, height=384, raw_temp=19000, stride=None):
    """Build a valid packed TC001 frame buffer (optional padded row stride)."""
    if stride is None:
        stride = width * 2
    thermal_h = height // 2
    packed = np.zeros((height, width, 2), dtype=np.uint8)
    th = np.full((thermal_h, width), raw_temp, dtype='<u2')
    th[0, 0] = raw_temp + 64
    packed[thermal_h:, :, :] = th.view(np.uint8).reshape(thermal_h, width, 2)
    flat_useful = packed.reshape(height, width * 2)
    if stride > width * 2:
        padded = np.full((height, stride), 0xAB, dtype=np.uint8)
        padded[:, :width * 2] = flat_useful
        return padded.reshape(-1)
    return flat_useful.reshape(-1)


class RecordingEngineTests(unittest.TestCase):
    def test_round_trip_trv_and_processor_compatibility(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "sample.trv")
            frame0 = _make_frame(raw_temp=18800)
            frame1 = _make_frame(raw_temp=19200)

            engine = RecordingEngine(path, width=256, height=384, fps=25.0)
            engine.start_recording()
            engine.enqueue_frame({'frame': frame0, 'stride': 512, 'timestamp': 100.0})
            engine.enqueue_frame({'frame': frame1, 'stride': 512, 'timestamp': 100.04})
            stopped = engine.stop_recording()

            self.assertTrue(stopped)
            self.assertIsNone(engine.error)
            self.assertEqual(engine.frames_written, 2)

            with open(path, 'rb') as f:
                magic, w, h, fps = struct.unpack('<4sIIf', f.read(16))
                self.assertEqual(magic, b'TRV1')
                self.assertEqual((w, h), (256, 384))
                self.assertAlmostEqual(fps, 25.0, places=3)

                decoded = []
                for _ in range(2):
                    marker, ts, size = struct.unpack('<4sdI', f.read(16))
                    self.assertEqual(marker, b'FRME')
                    raw = zlib.decompress(f.read(size))
                    decoded.append((ts, np.frombuffer(raw, dtype=np.uint8)))
                self.assertEqual(f.read(), b'')

            self.assertAlmostEqual(decoded[0][0], 100.0)
            self.assertAlmostEqual(decoded[1][0], 100.04)
            np.testing.assert_array_equal(decoded[0][1], frame0)
            np.testing.assert_array_equal(decoded[1][1], frame1)

            heatmap, info, debug = process_thermal_frame(
                decoded[0][1], width=256, height=384, stride=512, params={}
            )
            self.assertIsNotNone(heatmap)
            self.assertIn('min_c', info)
            self.assertIn('proc_time_ms', debug)

    def test_padded_stride_is_stripped(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "padded.trv")
            padded_frame = _make_frame(width=16, height=8, raw_temp=19000, stride=40)
            tight_frame = padded_frame.reshape(8, 40)[:, :32].reshape(-1)

            engine = RecordingEngine(path, width=16, height=8, fps=30.0)
            engine.start_recording()
            engine.enqueue_frame({'frame': padded_frame, 'stride': 40, 'timestamp': 1.0})
            self.assertTrue(engine.stop_recording())
            self.assertEqual(engine.frames_written, 1)

            with open(path, 'rb') as f:
                f.read(16)
                marker, _, size = struct.unpack('<4sdI', f.read(16))
                self.assertEqual(marker, b'FRME')
                raw = zlib.decompress(f.read(size))
                np.testing.assert_array_equal(np.frombuffer(raw, dtype=np.uint8), tight_frame)

    def test_zero_frame_recording_writes_valid_header(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "empty.trv")
            engine = RecordingEngine(path, width=256, height=384, fps=30.0)
            engine.start_recording()
            self.assertTrue(engine.stop_recording())
            self.assertEqual(engine.frames_written, 0)
            self.assertEqual(os.path.getsize(path), 16)
            with open(path, 'rb') as f:
                magic, w, h, _ = struct.unpack('<4sIIf', f.read(16))
            self.assertEqual(magic, b'TRV1')
            self.assertEqual((w, h), (256, 384))

    def test_calibration_placeholder_frames_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "cal.trv")
            cal_frame = np.zeros((384, 256, 2), dtype=np.uint8)
            cal_frame[192:, :, 1] = 0x80
            good_frame = _make_frame(raw_temp=19000)

            engine = RecordingEngine(path, width=256, height=384, fps=30.0)
            engine.start_recording()
            engine.enqueue_frame({'frame': cal_frame.reshape(-1), 'stride': 512, 'timestamp': 1.0})
            engine.enqueue_frame({'frame': good_frame, 'stride': 512, 'timestamp': 1.033})
            self.assertTrue(engine.stop_recording())

            self.assertEqual(engine.calibration_frames_skipped, 1)
            self.assertEqual(engine.frames_written, 1)

    def test_concurrent_enqueue_stop_and_file_release(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "concurrent.trv")
            frame = _make_frame(width=16, height=8, raw_temp=19000)
            engine = RecordingEngine(path, width=16, height=8, fps=30.0)
            engine.start_recording()

            def producer():
                for i in range(40):
                    engine.enqueue_frame({'frame': frame, 'stride': 32, 'timestamp': float(i) * 0.03})

            t = threading.Thread(target=producer)
            t.start()
            t.join()
            self.assertTrue(engine.stop_recording())
            self.assertFalse(engine.is_alive())
            self.assertEqual(engine.frames_written, 40)

            # Verify file handle is completely released (Windows lock check)
            os.remove(path)
            self.assertFalse(os.path.exists(path))

    def test_same_frame_delivered_twice_is_written_once(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = RecordingEngine(os.path.join(tmpdir, "dup.trv"), width=16, height=8)
            engine.start_recording()
            for ts in (1.0, 1.0, 1.04, 1.04):
                engine.enqueue_frame({'frame': _make_frame(16, 8), 'stride': 32, 'timestamp': ts})
            self.assertTrue(engine.stop_recording())
            self.assertEqual(engine.frames_written, 2)

    def test_invalid_dimensions_and_fps_raise(self):
        for kwargs in (
            dict(width=0, height=384, fps=30.0),
            dict(width=256, height=-1, fps=30.0),
            dict(width=256, height=384, fps=0.0),
            dict(width=256, height=384, fps=float('nan')),
            dict(width=256, height=384, fps=float('inf')),
        ):
            with self.assertRaises(ValueError):
                RecordingEngine("unused.trv", **kwargs)

    def test_unwritable_path_records_error_and_calls_callback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            errors = []
            # Passing an existing directory reliably triggers OSError on open(..., 'wb')
            engine = RecordingEngine(tmpdir, width=16, height=8, fps=30.0, on_error=errors.append)
            engine.start_recording()
            engine.join(timeout=2.0)
            self.assertFalse(engine.is_recording)
            self.assertIsInstance(engine.error, OSError)
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], OSError)


if __name__ == "__main__":
    unittest.main()

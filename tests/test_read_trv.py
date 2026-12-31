import contextlib
import io
import os
import struct
import tempfile
import unittest
import zlib

import numpy as np

from src.core.processor import process_thermal_frame
from tools.read_trv import read_trv


def _make_frame(width=256, height=384, raw_temp=19000):
    thermal_h = height // 2
    packed = np.zeros((height, width, 2), dtype=np.uint8)
    th = np.full((thermal_h, width), raw_temp, dtype='<u2')
    packed[thermal_h:, :, :] = th.view(np.uint8).reshape(thermal_h, width, 2)
    return packed.reshape(-1)


class ReadTrvTests(unittest.TestCase):
    def test_valid_file_reads_and_exports_compatible_npz(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            trv_path = os.path.join(tmpdir, "valid.trv")
            export_dir = os.path.join(tmpdir, "out")
            frame = _make_frame(raw_temp=19200)
            compressed = zlib.compress(frame.tobytes(), level=1)

            with open(trv_path, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 256, 384, 30.0))
                f.write(struct.pack('<4sdI', b'FRME', 123.45, len(compressed)))
                f.write(compressed)

            self.assertTrue(read_trv(trv_path, export_dir=export_dir))
            npz_path = os.path.join(export_dir, "frame_00001.npz")
            self.assertTrue(os.path.isfile(npz_path))

            with np.load(npz_path) as data:
                self.assertEqual(int(data['width']), 256)
                self.assertEqual(int(data['height']), 384)
                self.assertEqual(int(data['stride']), 512)
                self.assertAlmostEqual(float(data['timestamp']), 123.45)

                heatmap, _, _ = process_thermal_frame(
                    data['frame'], int(data['width']), int(data['height']), int(data['stride']), {}
                )
                self.assertIsNotNone(heatmap)

    def test_invalid_files_return_false_without_creating_export_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Missing file
            exp_missing = os.path.join(tmpdir, "exp_missing")
            self.assertFalse(read_trv(os.path.join(tmpdir, "missing.trv"), exp_missing))
            self.assertFalse(os.path.exists(exp_missing))

            # Directory instead of file
            exp_dir = os.path.join(tmpdir, "exp_dir")
            self.assertFalse(read_trv(tmpdir, exp_dir))
            self.assertFalse(os.path.exists(exp_dir))

            # Short header
            short_path = os.path.join(tmpdir, "short.trv")
            exp_short = os.path.join(tmpdir, "exp_short")
            with open(short_path, 'wb') as f:
                f.write(b'TRV')
            self.assertFalse(read_trv(short_path, exp_short))
            self.assertFalse(os.path.exists(exp_short))

            # Bad magic
            bad_magic = os.path.join(tmpdir, "bad_magic.trv")
            exp_magic = os.path.join(tmpdir, "exp_magic")
            with open(bad_magic, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'BAD!', 16, 8, 30.0))
            self.assertFalse(read_trv(bad_magic, exp_magic))
            self.assertFalse(os.path.exists(exp_magic))

            # Zero dimensions
            bad_dim = os.path.join(tmpdir, "bad_dim.trv")
            exp_dim = os.path.join(tmpdir, "exp_dim")
            with open(bad_dim, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 0, 8, 30.0))
            self.assertFalse(read_trv(bad_dim, exp_dim))
            self.assertFalse(os.path.exists(exp_dim))

    def test_truncated_corrupt_and_huge_payload_return_false(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Truncated payload
            trunc = os.path.join(tmpdir, "trunc.trv")
            with open(trunc, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 30.0))
                f.write(struct.pack('<4sdI', b'FRME', 0.0, 50))
                f.write(b'12345')
            self.assertFalse(read_trv(trunc))

            # Truncated block header
            trunc_hdr = os.path.join(tmpdir, "trunc_hdr.trv")
            with open(trunc_hdr, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 30.0))
                f.write(b'FRME12')
            self.assertFalse(read_trv(trunc_hdr))

            # Bad marker
            bad_marker = os.path.join(tmpdir, "bad_marker.trv")
            with open(bad_marker, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 30.0))
                f.write(struct.pack('<4sdI', b'XXXX', 0.0, 4))
                f.write(b'1234')
            self.assertFalse(read_trv(bad_marker))

            # Corrupt zlib
            bad_zlib = os.path.join(tmpdir, "bad_zlib.trv")
            with open(bad_zlib, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 30.0))
                f.write(struct.pack('<4sdI', b'FRME', 0.0, 8))
                f.write(b'not_zlib')
            self.assertFalse(read_trv(bad_zlib))

            # Huge payload_size = 0xFFFFFFFF
            huge = os.path.join(tmpdir, "huge.trv")
            with open(huge, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 30.0))
                f.write(struct.pack('<4sdI', b'FRME', 0.0, 0xFFFFFFFF))
            self.assertFalse(read_trv(huge))

            # Wrong uncompressed frame size returns False and does not export frame_00001.npz
            wrong_size = os.path.join(tmpdir, "wrong_size.trv")
            export_wrong = os.path.join(tmpdir, "export_wrong")
            bad_payload = zlib.compress(b'\x00' * 10, level=1)
            with open(wrong_size, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 30.0))
                f.write(struct.pack('<4sdI', b'FRME', 0.0, len(bad_payload)))
                f.write(bad_payload)
            self.assertFalse(read_trv(wrong_size, export_dir=export_wrong))
            self.assertFalse(os.path.exists(os.path.join(export_wrong, "frame_00001.npz")))


    def test_summary_shows_the_capture_interval(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "timelapse.trv")
            payload = zlib.compress(_make_frame(16, 8).tobytes())
            with open(path, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 25.0))
                for i in range(4):
                    f.write(struct.pack('<4sdI', b'FRME', 100.0 + 60 * i, len(payload)) + payload)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertTrue(read_trv(path))
            self.assertIn("Time span: 180.0 s", out.getvalue())
            self.assertIn("Median interval: 60.00 s", out.getvalue())


if __name__ == "__main__":
    unittest.main()

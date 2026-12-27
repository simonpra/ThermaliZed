import os
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np

from src.core.components.calibration.model import (
    CalibrationProfile,
    fit_plane_to_frame,
    get_app_root,
    get_calibrations_dir,
    resolve_default_profile_path,
    sample_patch_delta_c,
)
from src.core.events import EventBus
from src.core.processor import process_thermal_frame
from src.utils.functions import to_degrees_c, to_raw


def _make_yuy2_buffer(raw_16bit: np.ndarray) -> np.ndarray:
    """Pack a 192x256 uint16 thermal frame into a 384x256x2 TC001 raw flat buffer."""
    h, w = raw_16bit.shape
    packed = np.zeros((h * 2, w, 2), dtype=np.uint8)
    packed[h:, :, :] = np.ascontiguousarray(raw_16bit.astype("<u2")).view(np.uint8).reshape(h, w, 2)
    return packed.reshape(-1)


class CalibrationModelTests(unittest.TestCase):
    def _make_diagonal_gradient_frame(
        self, h: int = 192, w: int = 256, base_c: float = 23.0, span_c: float = 3.0
    ) -> np.ndarray:
        """Synthesize a frame with a linear top-left -> bottom-right temperature ramp."""
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
        # Normalized diagonal coordinate in [-0.5, +0.5]
        u = ((xs / (w - 1)) + (ys / (h - 1))) / 2.0 - 0.5
        temps = base_c + span_c * u
        raw = np.round((temps + 273.15) * 64.0).astype(np.uint16)
        return raw

    def test_gradient_fit_and_apply_flattens_linear_ramp(self):
        raw = self._make_diagonal_gradient_frame(base_c=23.0, span_c=3.0)
        mean_before = float(np.mean(to_degrees_c(raw)))

        pa, pb, delta_c = fit_plane_to_frame(raw)
        self.assertGreater(delta_c, 0.0)

        profile = CalibrationProfile()
        profile.enabled = True
        profile.mode = "gradient"
        profile.point_a = pa
        profile.point_b = pb
        profile.delta_c = delta_c

        corrected = profile.apply(raw)
        temps_after = to_degrees_c(corrected)
        ptp_after = float(np.max(temps_after) - np.min(temps_after))
        mean_after = float(np.mean(temps_after))

        # Original 3.0 °C ramp should flatten to within quantization noise (< 0.05 °C)
        self.assertLess(ptp_after, 0.05)
        self.assertAlmostEqual(mean_after, mean_before, delta=0.05)

    def test_sample_patch_delta_c_matches_ramp(self):
        raw = self._make_diagonal_gradient_frame(base_c=22.0, span_c=3.0)
        # Top-left (0, 0) is -1.5 C, bottom-right (255, 191) is +1.5 C -> ~3.0 C difference
        delta_c = sample_patch_delta_c(raw, (8.0, 8.0), (247.0, 183.0), radius=4)
        self.assertAlmostEqual(delta_c, 2.81, delta=0.15)

    def test_flat_field_capture_and_smoothing(self):
        h, w = 192, 256
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
        # Curved radial + linear shading
        r2 = ((xs - w / 2.0) / w) ** 2 + ((ys - h / 2.0) / h) ** 2
        shading_c = 24.0 + 2.0 * (xs / w - 0.5) + 1.5 * r2
        base_raw = np.round((shading_c + 273.15) * 64.0).astype(np.uint16)

        # Exact per-pixel mode (sigma = 0)
        profile = CalibrationProfile()
        profile.capture_flat_field([base_raw])
        profile.mode = "flat_field"
        profile.flat_field_sigma = 0.0
        profile.enabled = True

        corrected_exact = profile.apply(base_raw)
        self.assertLess(float(np.ptp(to_degrees_c(corrected_exact))), 0.04)

        # Smoothed mode (sigma = 6) with synthetic Gaussian noise
        rng = np.random.default_rng(42)
        noisy_frames = [
            np.clip(base_raw.astype(np.int32) + rng.integers(-6, 7, size=(h, w)), 0, 65535).astype(np.uint16)
            for _ in range(8)
        ]
        profile.capture_flat_field(noisy_frames)
        profile.flat_field_sigma = 6.0
        corrected_smooth = profile.apply(base_raw)
        self.assertLess(float(np.ptp(to_degrees_c(corrected_smooth))), 0.15)
        self.assertIsNotNone(profile.flat_field_half_span_c())

    def test_uint16_clamping(self):
        # Extreme values near 0 and 65535 must clamp safely without wrapping
        raw = np.full((32, 32), 65530, dtype=np.uint16)
        profile = CalibrationProfile()
        profile.enabled = True
        profile.mode = "gradient"
        profile.point_a = (0.0, 0.0)
        profile.point_b = (31.0, 0.0)
        profile.delta_c = 10.0

        corrected = profile.apply(raw)
        self.assertEqual(corrected.dtype, np.uint16)
        self.assertEqual(int(np.max(corrected)), 65535)

    def test_save_load_and_auto_load_default(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cal_dir = os.path.join(tmpdir, "calibrations")
            os.makedirs(cal_dir, exist_ok=True)

            # Save a gradient profile
            p1 = CalibrationProfile()
            p1.enabled = True
            p1.mode = "gradient"
            p1.point_a = (12.5, 20.0)
            p1.point_b = (210.0, 170.5)
            p1.delta_c = 2.75
            path1 = os.path.join(cal_dir, "grad.npz")
            p1.save(path1, set_as_default=True, calibrations_dir=cal_dir)

            # Auto-load should resolve grad.npz via calibration_config.json
            self.assertEqual(resolve_default_profile_path(calibrations_dir=cal_dir), os.path.abspath(path1))
            loaded1 = CalibrationProfile()
            auto_path = loaded1.auto_load_default(calibrations_dir=cal_dir)
            self.assertEqual(auto_path, os.path.abspath(path1))
            self.assertTrue(loaded1.enabled)
            self.assertEqual(loaded1.mode, "gradient")
            self.assertAlmostEqual(loaded1.point_a[0], 12.5)
            self.assertAlmostEqual(loaded1.point_b[1], 170.5)
            self.assertAlmostEqual(loaded1.delta_c, 2.75)

            # Save a flat-field profile and verify round-trip
            p2 = CalibrationProfile()
            p2.enabled = True
            p2.mode = "flat_field"
            p2.flat_field_sigma = 8.5
            p2.capture_flat_field([self._make_diagonal_gradient_frame(h=16, w=16)])
            path2 = os.path.join(cal_dir, "ff.npz")
            p2.save(path2, set_as_default=True, calibrations_dir=cal_dir)

            loaded2 = CalibrationProfile()
            loaded2.auto_load_default(calibrations_dir=cal_dir)
            self.assertEqual(loaded2.mode, "flat_field")
            self.assertAlmostEqual(loaded2.flat_field_sigma, 8.5)
            self.assertIsNotNone(loaded2.flat_field_raw)
            np.testing.assert_allclose(loaded2.flat_field_raw, p2.flat_field_raw, atol=1e-5)

            # Fallback when config is removed: pick newest .npz
            os.remove(os.path.join(cal_dir, "calibration_config.json"))
            time.sleep(0.01)
            os.utime(path1, None)  # make path1 newest
            self.assertEqual(resolve_default_profile_path(calibrations_dir=cal_dir), os.path.abspath(path1))

    def test_processor_calibration_pipeline_updates_stats_and_preserves_uncalibrated(self):
        raw = self._make_diagonal_gradient_frame(base_c=23.0, span_c=3.0)
        buf = _make_yuy2_buffer(raw)

        pa, pb, delta_c = fit_plane_to_frame(raw)
        profile = CalibrationProfile()
        profile.enabled = True
        profile.mode = "gradient"
        profile.point_a = pa
        profile.point_b = pb
        profile.delta_c = delta_c

        bus = EventBus()
        captured_payload = {}

        bus.subscribe("CALIBRATION_PIPELINE", lambda data, _raw: profile.apply(data))
        bus.subscribe("IMAGE_PIPELINE", lambda data, payload: (captured_payload.update(payload), None)[1])

        heatmap, info, _ = process_thermal_frame(
            buf,
            width=256,
            height=384,
            stride=512,
            params={},
            event_bus=bus,
        )

        self.assertIsNotNone(heatmap)
        # Calibrated min/max should be nearly uniform (< 0.05 °C spread)
        self.assertLess(info["max_c"] - info["min_c"], 0.05)
        # raw_payload['16bit'] is calibrated, while 'uncalibrated_16bit' stays raw (3.0 °C spread)
        self.assertIn("uncalibrated_16bit", captured_payload)
        cal_spread = float(np.ptp(to_degrees_c(captured_payload["16bit"])))
        uncal_spread = float(np.ptp(to_degrees_c(captured_payload["uncalibrated_16bit"])))
        self.assertLess(cal_spread, 0.05)
        self.assertAlmostEqual(uncal_spread, 3.0, delta=0.1)

    def test_frozen_read_only_executable_dir_uses_data_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ro_dir = os.path.join(tmpdir, "readonly_bundle")
            data_dir = os.path.join(tmpdir, "writable_data")
            os.makedirs(ro_dir)
            fake_exe = os.path.join(ro_dir, "ThermaliZed")
            os.chmod(ro_dir, 0o555)
            try:
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if k != "THERMALIZED_PORTABLE"
                }
                env["THERMALIZED_DATA_DIR"] = data_dir
                with patch.dict(os.environ, env, clear=True), patch(
                    "sys.frozen", True, create=True
                ), patch("sys.executable", fake_exe):
                    self.assertEqual(get_app_root(), os.path.abspath(data_dir))

                    cal_dir = get_calibrations_dir()
                    self.assertEqual(cal_dir, os.path.join(os.path.abspath(data_dir), "calibrations"))
                    self.assertTrue(os.path.isdir(cal_dir))

                    profile = CalibrationProfile()
                    profile.enabled = True
                    profile.mode = "gradient"
                    profile.delta_c = 1.5
                    saved_path = os.path.join(cal_dir, "frozen_test.npz")
                    profile.save(saved_path, set_as_default=True)

                    loaded = CalibrationProfile()
                    auto_path = loaded.auto_load_default()
                    self.assertEqual(auto_path, os.path.abspath(saved_path))
                    self.assertTrue(loaded.enabled)
                    self.assertAlmostEqual(loaded.delta_c, 1.5)
                    self.assertEqual(os.listdir(ro_dir), [])
            finally:
                os.chmod(ro_dir, 0o755)


if __name__ == "__main__":
    unittest.main()

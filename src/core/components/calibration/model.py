"""Pure-NumPy radiometric calibration model and persistence.

Supports two spatial non-uniformity correction modes on 16-bit raw frames:
  * ``gradient``   — linear directional ramp defined by two sensor-space handles
                     A -> B and a temperature difference ``delta_c`` (T_B - T_A).
  * ``flat_field`` — 2D non-uniformity residual captured from 1..N uniform frames,
                     with optional Gaussian smoothing (``flat_field_sigma``).

Zero Tkinter dependencies so all math and serialization can be unit-tested headlessly.
"""
from __future__ import annotations

import json
import os
from typing import Optional, Sequence, Tuple

import cv2
import numpy as np

from src.utils.functions import to_degrees_c
from src.utils.paths import get_user_data_dir

RAW_UNITS_PER_C = 64.0
CONFIG_FILENAME = "calibration_config.json"


def get_app_root() -> str:
    """Return the writable user data directory (backward-compatible wrapper)."""
    return get_user_data_dir(ensure_exists=False)


def get_calibrations_dir(base_dir: Optional[str] = None, ensure_exists: bool = True) -> str:
    """Return the ``calibrations/`` directory inside the writable user data directory."""
    root = base_dir if base_dir is not None else get_user_data_dir(ensure_exists=ensure_exists)
    cal_dir = os.path.join(root, "calibrations")
    if ensure_exists:
        os.makedirs(cal_dir, exist_ok=True)
    return cal_dir


def sample_patch_temp_c(
    raw_16bit: np.ndarray,
    point: Tuple[float, float],
    radius: int = 4,
) -> float:
    """Return the median temperature (°C) in a (2r+1)×(2r+1) patch around ``point``."""
    h, w = raw_16bit.shape
    cx = int(round(max(0.0, min(float(point[0]), w - 1))))
    cy = int(round(max(0.0, min(float(point[1]), h - 1))))
    x0 = max(0, cx - radius)
    x1 = min(w, cx + radius + 1)
    y0 = max(0, cy - radius)
    y1 = min(h, cy + radius + 1)
    patch = raw_16bit[y0:y1, x0:x1]
    return float(to_degrees_c(float(np.median(patch))))


def sample_patch_delta_c(
    raw_16bit: np.ndarray,
    point_a: Tuple[float, float],
    point_b: Tuple[float, float],
    radius: int = 4,
) -> float:
    """Return ``T_B - T_A`` (°C) sampled from median patches around A and B."""
    t_a = sample_patch_temp_c(raw_16bit, point_a, radius=radius)
    t_b = sample_patch_temp_c(raw_16bit, point_b, radius=radius)
    return t_b - t_a


def fit_plane_to_frame(
    raw_16bit: np.ndarray,
    inset_frac: float = 0.15,
) -> Tuple[Tuple[float, float], Tuple[float, float], float]:
    """Fit a 2D linear plane ``T(x, y) = c0 + cx*x + cy*y`` via least squares.

    Returns ``(point_a, point_b, delta_c)`` where A and B lie symmetrically around
    the frame center along the steepest-ascent gradient direction (inset from
    frame borders), with ``point_a`` on the cold side, ``point_b`` on the hot side,
    and ``delta_c = T_plane(B) - T_plane(A) >= 0``.
    """
    h, w = raw_16bit.shape
    ys, xs = np.mgrid[0:h, 0:w]
    temps = to_degrees_c(raw_16bit.astype(np.float64))

    # Solve least squares for [1, x, y] * [c0, cx, cy]^T = temps
    design = np.column_stack((np.ones(h * w, dtype=np.float64), xs.ravel(), ys.ravel()))
    coeffs, _, _, _ = np.linalg.lstsq(design, temps.ravel(), rcond=None)
    cx = float(coeffs[1])
    cy = float(coeffs[2])

    norm = float(np.hypot(cx, cy))
    mid_x = (w - 1) / 2.0
    mid_y = (h - 1) / 2.0
    half_x = max(1.0, (0.5 - inset_frac) * (w - 1))
    half_y = max(1.0, (0.5 - inset_frac) * (h - 1))

    if norm < 1e-9:
        pa = (mid_x - half_x, mid_y - half_y)
        pb = (mid_x + half_x, mid_y + half_y)
        return pa, pb, 0.0

    ux = cx / norm
    uy = cy / norm

    # Largest half-length along (ux, uy) that stays within the inset rectangle
    tx = half_x / abs(ux) if abs(ux) > 1e-9 else float("inf")
    ty = half_y / abs(uy) if abs(uy) > 1e-9 else float("inf")
    step = min(tx, ty)

    pa = (mid_x - ux * step, mid_y - uy * step)
    pb = (mid_x + ux * step, mid_y + uy * step)
    delta_c = cx * (pb[0] - pa[0]) + cy * (pb[1] - pa[1])
    return pa, pb, float(delta_c)


class CalibrationProfile:
    """Holds calibration parameters, builds a cached 2D raw offset LUT, and handles persistence."""

    def __init__(self) -> None:
        self.enabled: bool = False
        self.mode: str = "gradient"  # "gradient" | "flat_field"

        # Gradient mode parameters (sensor pixel coordinates)
        self.point_a: Tuple[float, float] = (38.0, 29.0)
        self.point_b: Tuple[float, float] = (218.0, 163.0)
        self.delta_c: float = 0.0

        # Flat-field mode parameters
        self.flat_field_raw: Optional[np.ndarray] = None  # float32, mean-centered offset in raw units
        self.flat_field_sigma: float = 6.0
        self._flat_field_version: int = 0

        # Metadata
        self.active_filepath: Optional[str] = None

        # Cached int32 offset LUT
        self._cached_key: Optional[tuple] = None
        self._cached_lut: Optional[np.ndarray] = None

    # ------------------------------------------------------------------
    # Mutations
    # ------------------------------------------------------------------

    def reset(self) -> None:
        """Reset calibration parameters to neutral defaults."""
        self.enabled = False
        self.point_a = (38.0, 29.0)
        self.point_b = (218.0, 163.0)
        self.delta_c = 0.0
        self.flat_field_raw = None
        self.flat_field_sigma = 6.0
        self._flat_field_version += 1
        self.active_filepath = None
        self._invalidate_cache()

    def capture_flat_field(self, frames: Sequence[np.ndarray]) -> None:
        """Average 1..N uncalibrated uint16 frames and store the mean-centered offset map."""
        if not frames:
            raise ValueError("At least one frame is required to capture a flat-field reference.")
        stack = np.stack([np.asarray(f, dtype=np.float32) for f in frames], axis=0)
        mean_frame = np.mean(stack, axis=0)
        frame_mean = float(np.mean(mean_frame))
        # Offset to ADD to raw frames so uniform surface becomes flat at frame_mean
        self.flat_field_raw = (frame_mean - mean_frame).astype(np.float32)
        self._flat_field_version += 1
        self._invalidate_cache()

    def flat_field_half_span_c(self) -> Optional[float]:
        """Return half peak-to-peak amplitude (±°C) of the current smoothed flat-field map."""
        if self.flat_field_raw is None:
            return None
        ff = self._smoothed_flat_field(self.flat_field_raw)
        span_raw = float(np.max(ff) - np.min(ff))
        return (span_raw / RAW_UNITS_PER_C) / 2.0

    def _invalidate_cache(self) -> None:
        self._cached_key = None
        self._cached_lut = None

    def _smoothed_flat_field(self, ff_raw: np.ndarray) -> np.ndarray:
        sigma = float(self.flat_field_sigma)
        if sigma <= 0.0:
            return ff_raw
        smoothed = cv2.GaussianBlur(ff_raw, (0, 0), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REPLICATE)
        # Re-center so mean offset stays exactly 0
        return smoothed - float(np.mean(smoothed))

    # ------------------------------------------------------------------
    # LUT computation & application
    # ------------------------------------------------------------------

    def get_offset_lut(self, shape: Tuple[int, int]) -> Optional[np.ndarray]:
        """Return cached int32 offset LUT matching ``shape`` (H, W), or None if no-op."""
        if not self.enabled:
            return None

        if self.mode == "gradient":
            if abs(self.delta_c) < 1e-6:
                return None
            key = (
                "gradient",
                shape,
                round(float(self.point_a[0]), 3),
                round(float(self.point_a[1]), 3),
                round(float(self.point_b[0]), 3),
                round(float(self.point_b[1]), 3),
                round(float(self.delta_c), 4),
            )
            if self._cached_key == key and self._cached_lut is not None:
                return self._cached_lut

            h, w = shape
            ax, ay = float(self.point_a[0]), float(self.point_a[1])
            bx, by = float(self.point_b[0]), float(self.point_b[1])
            vx = bx - ax
            vy = by - ay
            v_sq = vx * vx + vy * vy
            if v_sq < 1e-6:
                return None

            ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
            t = ((xs - ax) * vx + (ys - ay) * vy) / v_sq
            t_centered = t - float(np.mean(t))
            delta_raw = np.rint((-float(self.delta_c) * t_centered) * RAW_UNITS_PER_C).astype(np.int32)

            self._cached_key = key
            self._cached_lut = delta_raw
            return delta_raw

        if self.mode == "flat_field":
            if self.flat_field_raw is None:
                return None
            key = (
                "flat_field",
                shape,
                self._flat_field_version,
                round(float(self.flat_field_sigma), 2),
            )
            if self._cached_key == key and self._cached_lut is not None:
                return self._cached_lut

            ff = self.flat_field_raw
            if ff.shape != shape:
                ff = cv2.resize(ff, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)
            ff_eff = self._smoothed_flat_field(ff)
            delta_raw = np.rint(ff_eff).astype(np.int32)

            self._cached_key = key
            self._cached_lut = delta_raw
            return delta_raw

        return None

    def apply(self, raw_16bit: np.ndarray) -> np.ndarray:
        """Apply the active calibration offset LUT to a 2D uint16 thermal frame."""
        lut = self.get_offset_lut(raw_16bit.shape)
        if lut is None:
            return raw_16bit
        corrected = raw_16bit.astype(np.int32) + lut
        return np.clip(corrected, 0, 65535).astype(np.uint16)

    # ------------------------------------------------------------------
    # Persistence (app-folder calibrations/ + startup auto-load)
    # ------------------------------------------------------------------

    def save(
        self,
        filepath: str,
        *,
        set_as_default: bool = True,
        calibrations_dir: Optional[str] = None,
    ) -> str:
        """Save calibration profile to a compressed ``.npz`` file."""
        parent = os.path.dirname(os.path.abspath(filepath))
        if parent:
            os.makedirs(parent, exist_ok=True)

        payload = {
            "version": np.array(1, dtype=np.int32),
            "enabled": np.array(bool(self.enabled)),
            "mode": np.array(self.mode),
            "point_a": np.array(self.point_a, dtype=np.float64),
            "point_b": np.array(self.point_b, dtype=np.float64),
            "delta_c": np.array(float(self.delta_c), dtype=np.float64),
            "flat_field_sigma": np.array(float(self.flat_field_sigma), dtype=np.float64),
            "has_flat_field": np.array(self.flat_field_raw is not None),
        }
        if self.flat_field_raw is not None:
            payload["flat_field_raw"] = self.flat_field_raw.astype(np.float32)

        np.savez_compressed(filepath, **payload)
        self.active_filepath = os.path.abspath(filepath)

        if set_as_default:
            save_default_profile_path(self.active_filepath, calibrations_dir=calibrations_dir)
        return self.active_filepath

    def load(
        self,
        filepath: str,
        *,
        set_as_default: bool = True,
        calibrations_dir: Optional[str] = None,
    ) -> str:
        """Load calibration profile from a ``.npz`` file."""
        with np.load(filepath, allow_pickle=False) as data:
            self.enabled = bool(data["enabled"]) if "enabled" in data else True
            mode = str(data["mode"]) if "mode" in data else "gradient"
            self.mode = mode if mode in ("gradient", "flat_field") else "gradient"
            if "point_a" in data:
                pa = data["point_a"]
                self.point_a = (float(pa[0]), float(pa[1]))
            if "point_b" in data:
                pb = data["point_b"]
                self.point_b = (float(pb[0]), float(pb[1]))
            if "delta_c" in data:
                self.delta_c = float(data["delta_c"])
            if "flat_field_sigma" in data:
                self.flat_field_sigma = float(data["flat_field_sigma"])
            has_ff = bool(data["has_flat_field"]) if "has_flat_field" in data else ("flat_field_raw" in data)
            if has_ff and "flat_field_raw" in data:
                self.flat_field_raw = np.asarray(data["flat_field_raw"], dtype=np.float32)
            else:
                self.flat_field_raw = None

        self._flat_field_version += 1
        self._invalidate_cache()
        self.active_filepath = os.path.abspath(filepath)

        if set_as_default:
            save_default_profile_path(self.active_filepath, calibrations_dir=calibrations_dir)
        return self.active_filepath

    def auto_load_default(self, calibrations_dir: Optional[str] = None) -> Optional[str]:
        """Auto-load the last saved/loaded calibration profile from ``calibrations/``."""
        target = resolve_default_profile_path(calibrations_dir=calibrations_dir)
        if target is None:
            return None
        try:
            return self.load(target, set_as_default=False, calibrations_dir=calibrations_dir)
        except (OSError, KeyError, ValueError):
            return None


def save_default_profile_path(filepath: str, calibrations_dir: Optional[str] = None) -> None:
    """Persist the last active calibration path in ``calibrations/calibration_config.json``."""
    cal_dir = calibrations_dir if calibrations_dir is not None else get_calibrations_dir(ensure_exists=True)
    os.makedirs(cal_dir, exist_ok=True)
    abs_path = os.path.abspath(filepath)
    abs_dir = os.path.abspath(cal_dir)
    try:
        rel = os.path.relpath(abs_path, abs_dir)
        stored = rel if not rel.startswith("..") else abs_path
    except ValueError:
        stored = abs_path

    cfg_path = os.path.join(cal_dir, CONFIG_FILENAME)
    try:
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"last_profile": stored}, fh, indent=2)
    except OSError:
        pass


def list_profile_paths(calibrations_dir: Optional[str] = None) -> list[str]:
    """Return the absolute paths of the ``.npz`` profiles in ``calibrations/``, sorted by name."""
    cal_dir = calibrations_dir if calibrations_dir is not None else get_calibrations_dir(ensure_exists=False)
    try:
        names = os.listdir(cal_dir)
    except OSError:
        return []
    paths = [
        os.path.abspath(os.path.join(cal_dir, name))
        for name in sorted(names, key=str.lower)
        if name.lower().endswith(".npz")
    ]
    return [path for path in paths if os.path.isfile(path)]


def resolve_default_profile_path(calibrations_dir: Optional[str] = None) -> Optional[str]:
    """Find the configured startup profile, falling back to the newest ``.npz`` in ``calibrations/``."""
    cal_dir = calibrations_dir if calibrations_dir is not None else get_calibrations_dir(ensure_exists=False)
    if not os.path.isdir(cal_dir):
        return None

    cfg_path = os.path.join(cal_dir, CONFIG_FILENAME)
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                cfg = json.load(fh)
            last = cfg.get("last_profile")
            if isinstance(last, str) and last:
                candidate = last if os.path.isabs(last) else os.path.join(cal_dir, last)
                if os.path.isfile(candidate):
                    return os.path.abspath(candidate)
        except (OSError, ValueError, TypeError):
            pass

    # Fallback: pick the most recently modified .npz file in calibrations/
    npz_files = list_profile_paths(cal_dir)
    if not npz_files:
        return None
    return max(npz_files, key=os.path.getmtime)

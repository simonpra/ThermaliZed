# Calibration System

ThermaliZed includes a built-in **radiometric spatial calibration** component (`src/core/components/calibration/`) designed to correct directional temperature gradients and optical shading (vignetting) on uncooled microbolometer cameras such as the Topdon TC001.

---

## Why Spatial Calibration Is Needed

Even after an uncooled thermal camera runs its internal shutter NUC (Non-Uniformity Correction), a uniform surface can still show a noticeable temperature gradient (for example, 2–3 °C from one corner to the opposite corner):

- The internal shutter sits **behind the germanium lens**, so temperature gradients across the lens barrel, housing, or optical vignetting in front of the shutter are not removed by the internal shutter alone.
- Housing self-heating right after plugging in the camera can introduce directional drift until the unit reaches thermal equilibrium.
- Software calibration applies a mean-preserving 16-bit offset map **before** normalization, min/max calculation, and temperature readouts — so the heatmap, auto-leveling, MIN/MAX crosshairs, and pixel probes all stay consistent, while saved `.npz` snapshots and `.trv` recordings still preserve the raw uncalibrated stream non-destructively.

![The same scene before and after flat-field calibration](assets/screenshots/calibration-before-after.png)

*Same frame, raw and with flat-field calibration. The left wall no longer looks colder than the right one.*

---

## Calibration Modes

The **Calibration** card sits at the bottom of the left sidebar and supports two modes:

### 1. Flat-Field Mode *(Recommended for live camera)*

Captures a 2D non-uniformity map from a uniform target and subtracts it (mean-centered) from every frame. Unlike a straight linear ramp, Flat-Field handles both directional gradients **and** curved/radial corner shading.

**How to calibrate:**
1. Let the camera warm up for **3–5 minutes** so the housing reaches a steady temperature.
2. Place the camera **relatively close** to a **uniform, matte, non-reflective surface** so the surface fills 100% of the frame.
3. In the **Calibration** card, select **Mode → Flat-Field** and click **Capture Uniform Frame**:
   - On a **live feed**, ThermaliZed automatically averages **8 consecutive uncalibrated frames** to suppress temporal noise. The capture is cancelled if the camera disconnects, a snapshot or recording is opened, **Reset** is pressed, or it has not completed within about 5 seconds.
   - On a **frozen snapshot**, it captures immediately from that frame.
4. Adjust **Smoothing (σ)** (default `6.0 px`):
   - Higher `σ` (e.g., `6–12`) keeps only the smooth optical shading/gradient and avoids baking random pixel noise or tiny surface texture into the offset map.
   - `σ = 0` applies an exact per-pixel offset (useful only on a very clean multi-frame reference).
5. Click **Save** to store the profile in `calibrations/`.

### 2. Gradient Mode *(Quick manual / visual correction)*

Applies a smooth 1D linear temperature ramp along a user-defined vector **A → B**, centered around the frame mean so the average scene temperature is unchanged. Useful when you want to dial out a directional tilt quickly or correct an already-captured snapshot without a dedicated flat-field reference.

**How to calibrate:**
- **Interactive drag (`Calibrate on Canvas`)**:
  1. Select **Mode → Gradient** and click **Calibrate on Canvas**.
  2. Drag handle **A** (cyan) to the colder side and handle **B** (orange) to the warmer side — or click anywhere inside the image and drag a fresh **A → B** line.
  3. With **Live sample A/B while dragging** enabled, ThermaliZed samples the median temperature of small patches around **A** and **B** on the *uncalibrated* frame and flattens the gradient in real time.
  4. Click **Done Calibrating** when finished.
- **One-click (`Auto-Fit Plane`)**:
  - Fits a least-squares 2D linear plane $T(x, y) = c_0 + c_x x + c_y y$ to the entire uncalibrated frame and automatically places **A** and **B** along the steepest gradient with the fitted $\Delta T$.
- **Manual fine-tuning**:
  - Uncheck **Live sample A/B while dragging** (or adjust after dragging) and use the **Gradient ΔT (°C)** slider to dial in the exact offset visually.

---

## Practical Tips & Limitations

> [!TIP]
> **Best results for Flat-Field capture:**
> - **Get close to a uniform, matte, non-reflective surface** (e.g., matte painted drywall, thick cardboard, matte foam board, or a closed matte book cover) so it fills the entire field of view.
> - **Avoid reflective / low-emissivity surfaces** (glossy paint, bare metal, glass, polished plastic) — they act like thermal mirrors and will reflect your body heat, ceiling lights, or windows into the reference.
> - **Let the camera warm up first** (3–5 minutes) and wait for an internal shutter click before capturing.
> - **Avoid thermal contamination of the target**: don't touch the surface right before capturing, and avoid walls with studs, pipes, direct sunlight, or air drafts behind them.

> [!NOTE]
> **Understand the limitations of manual / visual calibration:**
> - **Not a blackbody calibration**: Both modes are *mean-preserving relative corrections* — they flatten spatial non-uniformity across the sensor, not absolute temperature accuracy.
> - **Target-dependent**: Any real temperature gradient on your reference surface (material variations, uneven heating, reflections, or emissivity differences) will be baked into the calibration as an inverse artifact.
> - **Environment-dependent**: Large changes in ambient temperature or camera warm-up state can shift the housing gradient; if shading returns later, re-capture or temporarily uncheck **Enable** in the card title.
> - **Non-destructive**: Snapshots (`.npz`) and recordings (`.trv`) always capture the raw uncalibrated stream, so you can toggle, adjust, or reset calibration at any time during offline review. Imported CSV/Excel files already hold final temperatures, so calibration is not applied to them.

---

## Saving, Loading & Startup Auto-Load

- Calibration profiles are saved as compressed `.npz` files in the OS-standard per-user writable directory:
  - **macOS**: `~/Library/Application Support/ThermaliZed/calibrations/`
  - **Windows**: `%APPDATA%\ThermaliZed\calibrations/`
  - **Linux / POSIX**: `~/.config/thermalized/calibrations/` (or `$XDG_CONFIG_HOME/thermalized/calibrations/`)
- Optional environment variable overrides:
  - `THERMALIZED_DATA_DIR=/path/to/dir`: stores calibrations under the specified custom directory.
  - `THERMALIZED_PORTABLE=1`: stores calibrations next to the executable (frozen builds) or inside the repository root (source checkouts).
- Whenever you **Save** or **Load** a profile, ThermaliZed records it in `calibrations/calibration_config.json` and **automatically reloads it on startup**.
- When several profiles are available, the **File** dropdown of the card switches between those in `calibrations/`. This does the same as **Load**: unsaved changes are lost.
- If `calibration_config.json` is absent but `.npz` files exist in `calibrations/`, the most recently modified `.npz` profile is loaded automatically.
- Use **Reset** to clear the active calibration parameters and disable calibration.

---

## Developer Reference

### Processing Pipeline Hook

Calibration runs on `CALIBRATION_PIPELINE` inside [src/core/processor.py](../src/core/processor.py) **before** `original_raw_16bit` is snapshotted:

```
Camera / Frozen Frame
  └─► CALIBRATION_PIPELINE   (radiometric uint16 correction; raw = uncalibrated_16bit)
        └─► Freeze calibrated 16-bit (used by auto-leveling, min/max °C, HUD overlays)
              └─► RAW_FRAME_PIPELINE  (visual contrast / gamma / blur)
                    └─► Normalization & Colormap
                          └─► IMAGE_PIPELINE  (raw_payload includes both '16bit' & 'uncalibrated_16bit')
                                └─► HUD_DRAW
```

### Key Files & Integration Points

| File | Responsibility |
| :--- | :--- |
| `src/core/components/calibration/model.py` | Pure-NumPy `CalibrationProfile`, cached `int32` offset LUT, `sample_patch_delta_c()`, `fit_plane_to_frame()`, `.npz` persistence & startup auto-load |
| `src/core/components/calibration/overlay.py` | Interactive canvas overlay (`LAYER_TOP`) for dragging handles **A** and **B**, coordinated via `context.state['canvas_interaction_owner']` |
| `src/core/components/calibration/ui.py` | `CalibrationFrame(BaseControlFrame)` sidebar card |
| `src/core/components/calibration/__init__.py` | `PluginClass(SystemComponent)` with `ui_order = 100` (mounted at the bottom of the sidebar) |
| `tests/test_calibration.py` | Headless unit tests for gradient fitting, flat-field smoothing, clamping, persistence, and `CALIBRATION_PIPELINE` integration |

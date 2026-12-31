# Changelog

All notable changes to the Thermal Viewer application will be documented in this file.

## [Unreleased]

## [0.3.1-beta] - 2026-12-31

### Added

- **Timelapse recording**: keep one frame every 1 second to 24 hours in a `.trv` file. Playback has its own speed (5, 10 or 25 fps) and shows when each image was taken.
- **Linux arm64 package** (`.deb`) for 64-bit Raspberry Pi OS 12 (Bookworm) or later.

### Changed

- The TC001 is now confirmed to work on Linux, on a Raspberry Pi 4 Model B (2 GB) with 64-bit Raspberry Pi OS 12.
- Running from source now needs Python 3.12 or newer (was 3.11). The packages include their own Python.
- With Tk 8.6 (the Linux packages), the playback buttons are drawn icons instead of emoji characters.

### Known issues

- Dropping files on the image does not work on Intel Macs, as in 0.3.0-beta. Use the **File** menu.

## [0.3.0-beta] - 2026-12-30

### Added

- **Simulated camera**: `--simulate` runs the app without hardware.
- **PNG export**: save the view with or without overlays (`Cmd/Ctrl+E`).
- **File menu and shortcuts**: load and record from the menu, `Escape` to resume live, `Space` to play or pause.
- **Light and dark theme** that follows the system.
- **Collapsible sidebar cards**.
- **Temperature overlay** can be hidden with a checkbox.
- **Log file** `logs/thermalized.log` in the user data folder, and an error dialog if the app cannot start.
- **MIT license**, included in the packages.
- **Drag and drop**: drop a `.npz`, `.csv`, `.xlsx` or `.trv` file on the thermal image to open it.
- **Your own plugins** in the packaged app: put them in the `plugins` folder of the user data folder.
- **Reset to Defaults** button for image enhancement.
- **Calibration file dropdown** to switch between saved profiles.

### Changed

- Calibrations are now stored in the user data folder.
- Manual leveling covers -20 to 550 °C, and Min stays below Max.
- `.xls` files are no longer offered for import. Use `.xlsx` or `.csv`.
- Imported CSV and Excel frames are no longer spatially calibrated.
- The sidebar is more compact.
- The calibration checkbox is in the title of its card, so it can be used while the card is collapsed.
- Smaller downloads: pandas is no longer needed to read Excel files.
- A notice is shown while the sensor calibrates, instead of a black view.
- Finding the camera on Windows is much faster when other webcams are present.

### Fixed

- Windows and Linux now read raw data from the camera. Checked with a TC001 on Windows 11, not yet on Linux.
- A lost camera is detected and reported instead of staying "Connected".
- Refused camera permission on macOS is reported.
- Recordings no longer lose camera frames when the interface is busy. Dropped frames are shown.
- Wrong temperatures when importing some CSV and Excel files.
- Snapshots save the frame you clicked on, with its capture time.
- Flat-field capture no longer gets stuck.
- Loading a smaller image no longer breaks pinned pixels.
- A plugin that fails no longer stops the app.
- `--debug` now works.
- The HUD "Texture" value updates.
- Recording is only offered when the camera is streaming.
- Lower drawing cost and memory use.
- The Linux checksum file now matches the `.deb` file name.

## [0.2.3-alpha] - 2026-12-21

### Added

- **Radiometric Spatial Calibration System** (`src/core/components/calibration/`):
  - **Gradient Mode**: interactive **Calibrate on Canvas** tool with draggable **A → B** handles (`CalibrationOverlay` on `LAYER_TOP`), live median patch sampling while dragging, 1-click **Auto-Fit Plane** (least-squares 2D linear plane fit), and manual **Gradient ΔT (°C)** fine-tuning.
  - **Flat-Field Mode**: **Capture Uniform Frame** (averages 8 consecutive frames on live feed or 1 frame on frozen snapshots) with configurable Gaussian **Smoothing (σ)** to remove directional gradients and curved/radial lens shading.
  - **App-Folder Persistence & Auto-Load**: saves compressed `.npz` profiles in `<app_folder>/calibrations/` and automatically reloads the last active profile on startup via `calibrations/calibration_config.json`.
  - **`CALIBRATION_PIPELINE` Hook** (`src/core/processor.py`): runs upstream of normalization, min/max stats, and HUD readouts while preserving `uncalibrated_16bit` in `raw_payload` and keeping saved snapshots/recordings raw and non-destructive.
  - **Unit Tests & Documentation**: `tests/test_calibration.py`, `docs/CALIBRATION.md`, and `TO-DOs.md` for deferred follow-ups (Global Offset & Hardware Shutter NUC).
- **Plugin UI Ordering (`SystemComponent.ui_order`)**: stable-sorted sidebar mounting so the Calibration card sits cleanly at the bottom of the left sidebar after all other cards.

### Changed

- **CI Build Gating** (`.github/workflows/build.yml`): platform packaging jobs (`build-windows`, `build-macos`, `build-linux`) now run only on release/pre-release tags (`v*`) or manual `workflow_dispatch`, while unit tests continue to run on every push to `main`.
- **Cooperative Canvas Interactions** (`plugins/interactive_canvas/__init__.py`): switched to `add="+"` bindings with stored `funcid`s and `context.state['canvas_interaction_owner']` coordination so dragging calibration handles never conflicts with pixel pinning.

### Fixed

- **ScrollableFrame Unit Test** (`tests/test_sidebar_ui.py`): updated mouse-wheel routing test to match pointer-based routing (`winfo_containing`) with widget fallback introduced for macOS Tk 9 touchpad scrolling.

## [0.2.2-alpha] - 2026-12-20

### Added

- **Modern Light-Card UI Theme & Vector Icons** (`src/gui/theme.py`, `src/gui/icons.py`):
  - Idempotent `clam`-based `ttk` theme using 4× supersampled Pillow 9-slice scalable elements (`Card.TFrame`, `Primary.TButton`, `Danger.TButton`, `Secondary.TButton`, `Icon.TButton`, `Card.TCheckbutton`, `Card.Horizontal.TScale`, `Card.TCombobox`, `Card.TSpinbox`, `StatusBadge*.TFrame`, `Sidebar.Vertical.TScrollbar`, `Console.TFrame`) with zero new dependencies.
  - Cached 4× supersampled monochrome vector icon renderer (`get_icon`) for sidebar headers, actions, status dots, and console chevrons.
- **New GUI Components** (`src/gui/components/`):
  - `CardFrame` rounded card container with `add_header(...)` and `add_divider(...)`.
  - `StatusBadge` rounded pill indicator (`neutral`, `success`, `error`).
  - `Button` `variant` (`secondary`, `primary`, `icon`, `danger`) and `icon` support with state-mapped disabled icons (no Tk 8.6 stipple box).
- **Dark Frosted-Glass Scale Overlay** (`src/core/components/overlay/gradient_overlay.py`):
  - Renders `GradientOverlay` as a single RGBA `canvas.create_image(...)` item with real OpenCV Gaussian backdrop blur (`sigmaX=12.0`), deep cool-slate tint (`#0A0E16` at 72% opacity), anti-aliased rounded corners & translucent glass rim, rounded pill gradient bar, crisp tick marks, and shadowed TrueType labels.
  - `ThermalViewFrame` now stores `context.state['rendered_frame'] = {'rgb', 'bbox'}` and includes `'rendered_rgb'` in `HUD_DRAW` payloads (additive).
- **Application & Window Icon**: loads `thermalized.png` (`128/64/32/16px`) via `iconphoto(True, ...)`, sets Windows `AppUserModelID('com.simonpra.thermalized')`, and bundles `thermalized.png` in `ThermaliZed.spec`.
- **UI & Scroll Test Suite**: `tests/test_sidebar_ui.py` covering theme/icons, `StatusBadge`, `Button` variants, `ScrollableFrame` mouse-wheel routing, `ConsoleFrame`, frosted-glass `GradientOverlay` blur/alpha/contrast, and `ThermalApp` smoke checks.

### Changed

- Left sidebar widened to a DPI-aware floor of `350px` (auto-expands under high-DPI scaling up to `540px`); default window geometry bumped to `1120×780` (`minsize 880×600`).
- `BaseControlFrame` now inherits `CardFrame`, adds `icon`, `right_widget`, `divider`, and `inline`/`label_width` support on `add_section_header(...)` and `add_label_slider(...)`.
- Redesigned bottom `ConsoleFrame` to match the light modern theme (`#F8FAFC` bar, `1px` top border, icon chevron toggle, bordered `#FFFFFF` log area with slim scrollbar, and automatic `ttk.PanedWindow` sash resizing on expand/collapse).
- Migrated `ControlDeviceFrame`, `ControlColormapsFrame`, `ControlLevelingFrame`, `ControlDisplayFrame`, `HudControls`, `OverlayControls`, `RecorderFrame`, `SnapshotFrame`, and `ImageEnhancementFrame` to uniform rounded cards.

### Fixed

- `ScrollableFrame` mouse-wheel scrolling now works across all nested sidebar widgets via a per-root dispatcher (Windows mouse wheels + precision touchpad accumulator, macOS, Linux), with overflow guard, slim auto-hiding borderless scrollbar, and unfocused `Combobox`/`Spinbox` wheel guards.
- Removed the 2px `SUNKEN` border on `main_content` so the left sidebar and thermal canvas align pixel-flush beneath the menu bar.
- `ControlDeviceFrame._on_disconnect` now restores `device_combo` to `"readonly"` instead of `"normal"`.

## [0.2.1-alpha] - 2026-12-20

### Added

- **Video Recorder** (`src/core/components/recorder/`): record the raw packed sensor stream to compressed `.trv` (TRV1) files and replay them through the normal pipeline.
  - `RecordingEngine`: background writer thread with a bounded queue (dropped-frame counter), stride trimming, calibration-frame (`0x8000`) skipping and error callback.
  - `RecordingPlayer`: indexed, crash-tolerant reader with timestamp-accurate playback, pause, frame stepping and seeking.
  - `RecorderFrame` sidebar panel and `PlaybackOverlay` transport controls (step back / play-pause / step forward, timeline slider).
- **`tools/read_trv.py`**: validate a `.trv` file and optionally export every frame as `.npz`.
- **Unit tests**: `tests/test_recorder_engine.py`, `tests/test_recorder_player.py`, `tests/test_read_trv.py`.
- **GUI**: `LabelFrame` component; `ButtonIcon` icons `play`, `pause`, `step-forward`, `step-backward`.
- **Documentation**: new `docs/RECORDER.md`; README, `dev/`, `docs/` and `GEMINI.md` updated for recording, tests and tools.

### Changed

- `ButtonIcon` falls back to Unicode glyphs on Tk 8.6 (instead of `[Icon]`) and uses a hand cursor on Windows/Linux.
- Starting a recording stops playback, and loading a recording stops an active recording.

### Fixed

- `EventBus.publish` / `pipeline` iterate over a copy of the listener list, so callbacks can unsubscribe during dispatch.
- `CanvasOverlay.show` no longer binds `<Configure>` multiple times on the same canvas.
- `tools/read_trv.py` and the player reject corrupt, truncated or wrong-sized frames.

## [0.1.2-alpha] - 2026-09-01

### Fixed

- **Thermal Calibration Frames**: Added logic to detect and handle the `0x8000` placeholder emitted by TC001/TS001 sensors during initial calibration, preventing false temperature readings (~238.9 °C) during startup.
- **Thermal Array Conversion**: Fixed `to_degrees_c` to properly handle NumPy arrays, ensuring sensor frames maintain their spatial structure instead of being coerced to a single float.

### Added

- **Unit Tests**: Introduced `tests/test_functions.py` and `tests/test_processor.py` to validate temperature conversion accuracy and calibration frame detection.

## [0.1.1-alpha] - 2026-05-06

### Added

- **HUD Engine Tutorial Series** (`docs/HUD/`): A comprehensive six-part developer guide:
  - `01-introduction.md` — Conceptual architecture and layer mental model.
  - `02-plugin-setup.md` — Standard boilerplate and lifecycle integration.
  - `03-drawing-basics.md` — Library of primitives and composites.
  - `04-layers-and-clearing.md` — Advanced Z-index management and selective clearing.
  - `05-interaction-with-tickengine.md` — High-frequency async redraws for hover effects.
  - `06-performance-and-best-practices.md` — Memoization, lazy init, and optimization tips.
- **Internal Core Documentation**:
  - `docs/app_context.md`: Deep dive into the `AppContext` state, services, and 30 FPS loop.
  - `docs/events.md`: Detailed explanation of the `EventBus` Pub/Sub and Pipeline patterns.

### Changed

- **Developer Guide Refactor** (`docs/PLUGIN.md`): Rewritten to emphasize the "Micro-Core" architecture and provide clearer examples of pipeline hooks.
- **Path Standardization**: Moved development-specific files like `SKILLS.md` into the `dev/` directory for better repository organization.

### Fixed

- **Documentation Links**: Audited and corrected broken internal links and relative paths across the entire `docs/` directory.

## [0.1.0-alpha] - 2026-04-30

### Added

- **HUD Engine Package** (`src/utils/hud/`): Refactored the monolithic `hud_engine.py` (580 lines) into a clean, modular package:
  - `core.py` — `HUDEngine` class with layer-aware registry, frame deduplication, and PIL memoisation.
  - `mapper.py` — `CoordMapper`, a Tkinter-free class for sensor ↔ canvas coordinate transforms. Usable and testable independently of any GUI.
  - `interaction.py` — `TickEngine`, a reusable async redraw driver built on `canvas.after()`.
  - `library/primitives.py` — Stateless canvas creators: `create_text`, `create_rounded_rect`, `create_svg_icon`.
  - `library/composites.py` — Higher-level elements: `create_crosshair`, `create_text_rect`, `create_smart_text`.
  - `library/thermal.py` — Sensor-space elements: `create_sensor_pixel_rect`, `create_sensor_crosshair`, `create_sensor_smart_text`.
- **Layer System**: `HUDEngine` now organises canvas items into named z-index layers (multiples of 100): `LAYER_BACKGROUND=0`, `LAYER_MAIN=100`, `LAYER_INTERACTION=200`, `LAYER_TOP=300`. `clear(layer=N)` removes only items on a specific layer without affecting others.
- **`TickEngine`**: Standalone high-frequency async pipeline class. Replaces any ad-hoc `after()` loop pattern with a clean `start()` / `stop()` / `mark_dirty()` / `on_tick(cb)` API.
- **HUD Developer Guide** (`docs/HUD_ENGINE.md`): Wiki-style documentation covering the package architecture, layer system, sync vs async pipelines, coordinate mapping, public API reference, and performance tips.
- **Cross-Platform Device Architecture**: Implemented a robust `ThermalDeviceManager` to automatically detect the host OS and load the appropriate backend.
- **OpenCV Backend Stub**: Added a generic OpenCV device backend to gracefully support future Windows and Linux system integration.
- **Device Refresh Controls**: Added a dedicated `↻` refresh button next to the device selection dropdown, allowing users to scan for recently plugged-in cameras without restarting the application.
- **Unified Pipeline Context**: Introduced a `HUD_DRAW` pipeline event equipped with a rich context dictionary, removing the need for plugins to guess drawing bounds or canvas scales.
- **Robustness**: Safe cleanup in `AppContext` when plugin loading fails; `SnapshotFrame` now unsubscribes from event buses on unload.

### Changed

- **`interactive_canvas` Plugin Refactor**: Replaced the hand-rolled `after()` hover loop with `TickEngine`. The plugin now accesses `hud.mapper.get_pixel_bounds()` / `hud.mapper.image_bbox` instead of private `hud._scale_x` / `hud._image_bbox` attributes. Selection drawing calls `hud.clear(layer=LAYER_INTERACTION)` so the hover border (raw canvas item) is never accidentally cleared.
- **`temp_overlay` Plugin Refactor**: Updated import path to `from src.utils.hud import HUDEngine` and added explicit `layer=LAYER_MAIN` to all draw calls.
- **`src/utils/hud_engine.py`**: Replaced the 580-line monolith with a clean re-export module that forwards `HUDEngine`, `CoordMapper`, `TickEngine`, and layer constants from the new package. Existing `from src.utils.hud_engine import HUDEngine` imports continue to work unchanged.
- **Thermal Pipeline Routing**: Refactored the internal rendering loops to explicitly decouple 16-bit sensor math (`RAW_PIPELINE`), 8-bit image styling (`IMAGE_PIPELINE`), and Tkinter vector mapping (`HUD_DRAW`).
- **Dynamic HUD Engine Scaling**: Integrated automated sensor-to-canvas ratio logic directly into the `HUDEngine`, allowing extensions like the temperature overlay to draw using constant "sensor" coordinates regardless of how far the application is zoomed.
- **Device Caching Security**: The hardware scanning logic now securely caches device object profiles during discovery. This fixes a critical bug where UI indexing could mismatch and attempt to load standard webcams instead of the TC001.
- **Modular Component Updates**: Console toggle button alignment was shifted vertically, and custom Tkinter components now utilize native `pointinghand` cursors.
- **Standardized Temperature Formatting**: Enforced `:.1f` precision across all HUD and overlay components.

### Fixed

- **Orphaned Event Listeners**: Hardened Tkinter component teardown flows across overlays (`GradientOverlay`, `HudOverlay`). Implemented strict `winfo_exists()` checks to prevent the EventBus from spamming `invalid command name` exceptions on destroyed widgets during UI hot-reloads.
- **Snapshot Stability**: Caught specific `OSError` in snapshot loading to prevent application crashes on invalid files.
- **HUD Performance**: Implemented LRU cache for primitive drawing and fixed redundant processing on canvas resize.

## [0.0.2-alpha] - Previous Updates

### Added

- **Data Ingestion Extensions**: Added robust functionality to load, clean, and map raw temperature arrays directly from CSV and Excel snapshot files.
- **Application Distribution**: Overhauled `build_mac.sh` to natively compile and package versioned `.app` datasets into accessible distribution files.
- **Plugin Architecture Config**: Adjusted PyInstaller `.spec` capabilities to properly encapsulate dynamic, late-loaded application plugins.
- **Developer Documentation**: Released robust architectural instructions (`docs/PLUGIN.md` and related developer guidance) outlining the EventBus data pipeline to encourage simple LLM-assisted plugin creation.

### Changed

- **Device Drop/Resume States**: Reworked the connection logic within `control_device.py` to allow live-dropping of hardware contexts (Disconnecting and Reconnecting).
- **Precise Sliders**: The `LabelSlider` component now accepts strict internal `resolution` settings for highly controlled incremental limits.
- **Hardware Filtering Engine**: Implemented ratio-based resolution algorithms to actively sift out and reject standard 16:9 / 4:3 webcams from loading into the thermal data processor.

### Fixed

- **Overlay Rendering Exceptions**: Fixed a bug where data overlay views would attempt to configure visibility pipelines before the base renderer canvas was successfully loaded into the application context.

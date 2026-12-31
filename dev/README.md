# Development resources

## Requirements

- **Python 3.12 or newer**. CI tests 3.12 and 3.14 and builds with 3.14. [PyEnv](https://github.com/pyenv/pyenv#installation) can install any version. Raspberry Pi OS 12 comes with Python 3.11, so it needs a newer one to run from source or to build the `.deb`.
- **Tkinter**. With Tk 9 you get SVG icons; with Tk 8.6 some icons fall back to Unicode glyphs.
- **macOS**: Apple silicon or Intel. Use a Python built for your processor, not an x86 one under Rosetta 2. If `pip` has to compile PyObjC, install the Xcode Command Line Tools (`xcode-select --install`). Your terminal or IDE needs camera access in **System Settings > Privacy & Security > Camera**.
- **Windows**: the camera is read through OpenCV, with Media Foundation first and DirectShow as a fallback.
- **Linux**: the camera is read through OpenCV (V4L2). On Debian or Ubuntu you may need `python3-tk`, `libgl1` and `libglib2.0-0`. Add your user to the `video` group (`sudo usermod -aG video $USER`, then log out and back in). Checked with a TC001 on a Raspberry Pi 4 Model B Rev 1.1 (2 GB) with 64-bit Raspberry Pi OS 12 (Debian Bookworm, kernel 6.12).

## Quick Start

1. Clone this repository.

   1.1 ideally use a virtual environment

   ```bash
   python -m venv .venv
   source .venv/bin/activate      # Windows: .venv\Scripts\activate
   pip install --upgrade pip
   ```

2. Install the required dependencies:

   **On macOS:**
   ```bash
   pip install -r requirements-mac.txt
   ```

   **On Windows:**
   ```bash
   pip install -r requirements-win.txt
   ```

   **On Linux:**
   ```bash
   pip install -r requirements.txt
   ```

   On Linux, an environment created before 0.3.0 must first run `pip uninstall opencv-python`, because the headless package replaces it.

   A virtual environment only works on the system that created it. If you sync the checkout between computers, create one per computer, outside the synced folder.

3. Connect your thermal camera via USB. Without one, use `--simulate` or load the [sample snapshot](../thermal_pictures/tc001_snapshot.npz).
4. Run the application:
   ```bash
   python main.py
   python main.py --simulate   # simulated camera, no hardware
   python main.py --debug      # more detailed log
   ```

   `--smoke-test` is for CI: it opens the app with the simulated camera for a few seconds and exits with `0` (success) or `1` (failure).

The log is `logs/thermalized.log` in the user data folder. See [where your files are](../README.md#where-your-files-are).

## Running Tests

Tests use the standard library `unittest`. Some start the real app, so point `THERMALIZED_DATA_DIR` at a temporary folder to keep your own calibrations and settings out of them.

```bash
THERMALIZED_DATA_DIR="$(mktemp -d)" python -m unittest discover -s tests -v
```

```powershell
$env:THERMALIZED_DATA_DIR = Join-Path $env:TEMP thermalized-tests
python -m unittest discover -s tests -v
```

The GUI tests need a display. On a headless Linux machine, prefix the command with `xvfb-run -a`.

On macOS the GUI tests run in the background: they do not take the focus and their windows are invisible. A new test file that opens a window must import `tests._headless` for that.

### Linux testing from Windows (WSL 2)

WSL 2 can run the tests, the app with `--simulate` and the `.deb` build. Windows 11 shows the app window through WSLg. Checked on Ubuntu 24.04 with Python 3.12 and Tk 8.6.

Do not use it to check the live image. With a TC001 passed through by [usbipd-win](https://github.com/dorssel/usbipd-win) 5.3.0, the app detected the camera and connected, but each frame held about 3% of its data and every temperature read -273.15 °C. `v4l2-ctl` got the same incomplete frames, so the problem is outside the app. Use a real Linux machine, such as a Raspberry Pi, or a live USB stick instead.

Lint, with the version CI uses (rules in `ruff.toml`, real errors only):

```bash
pip install ruff==0.17.8
ruff check .
```

| File | Covers |
| --- | --- |
| `tests/test_about_and_overlays.py` | About dialog, HUD and playback overlays |
| `tests/test_calibration.py` | Calibration model and persistence |
| `tests/test_calibration_capture.py` | Flat-field capture |
| `tests/test_control_device.py` | Device scan and connection state |
| `tests/test_control_leveling.py` | Manual leveling sliders |
| `tests/test_device_session.py` | Capture session, camera status, simulator |
| `tests/test_file_drop.py` | Files dropped on the image |
| `tests/test_functions.py` | Temperature conversion |
| `tests/test_gradient_overlay_redraw.py` | Gradient scale redraws once per frame |
| `tests/test_hud_image_cache.py` | HUD image references are released |
| `tests/test_hud_metadata.py` | HUD metadata |
| `tests/test_image_enhancement.py` | Reset button |
| `tests/test_interactive_canvas.py` | Pinned pixels when the image size changes |
| `tests/test_lifecycle_cleanup.py` | Shutdown and event listener cleanup |
| `tests/test_menu_and_shortcuts.py` | File menu and keyboard shortcuts |
| `tests/test_opencv_backend.py` | Windows / Linux camera backend (mocked) |
| `tests/test_paths.py` | User data folder |
| `tests/test_png_export.py` | Save as PNG |
| `tests/test_processor.py` | Frame processing |
| `tests/test_read_trv.py` | `tools/read_trv.py` |
| `tests/test_recorder_engine.py` | Recording, timelapse and `.trv` writing |
| `tests/test_recorder_player.py` | Playback, pause, step, seek and timelapse speed |
| `tests/test_recorder_ui.py` | Recorder panel |
| `tests/test_renderer.py` | Canvas image reuse and calibration notice |
| `tests/test_sidebar_ui.py` | Theme, icons, sidebar, console |
| `tests/test_snapshot_import.py` | CSV / Excel parsing |
| `tests/test_snapshot_ui.py` | Snapshot panel and playback |
| `tests/test_startup_failures.py` | Faulty plugins, startup errors, log file, `--smoke-test` |
| `tests/test_temp_overlay.py` | `temp_overlay` plugin |
| `tests/test_user_plugins.py` | Plugins in the user data folder |

## Building & CI Releases

Install build dependencies once:

```bash
pip install -r requirements-build.txt
```

Build scripts live in [`packaging/`](../packaging/) and all use `ThermaliZed.spec` and `VERSION`:

- **Windows (portable `.zip`)**:
  ```powershell
  pwsh -File packaging/build_win.ps1
  ```
- **macOS (`.dmg`, auto-detects `arm64` / `x64`)**:
  ```bash
  ./packaging/build_mac.sh
  ```
- **Linux (`.deb`, `amd64` or `arm64` like the system that builds it)**:
  ```bash
  ./packaging/build_linux_deb.sh
  ```

The output goes to `dist/`. The builds are not signed.

### GitHub Actions CI

The workflow in [`.github/workflows/build.yml`](../.github/workflows/build.yml):

- On pull requests and direct pushes to `main`: lint, then unit tests on Linux (Python 3.12 and 3.14, and 3.14 on arm64), Windows and macOS (Intel). No packages are built.
- Nothing runs for a merged pull request (already tested) or for changes to documentation only.
- On `v*` tags and manual runs: lint, then each build job runs the unit tests on its own system and builds its package: **Windows (`x64` `.zip`)**, **macOS (`arm64` and `x64` `.dmg`)** and **Linux (`amd64` and `arm64` `.deb`)**. Each package is started with `--smoke-test` and uploaded as a workflow artifact (kept 30 days).
- On a `v*` tag, or a manual run with `create_release=true`: creates a **draft GitHub release** with the packages and `SHA256SUMS.txt`.
- A tag must match `VERSION` (tag `v<VERSION>`), or the run fails.
- If GitHub has no free runner for a job, run only that job again: `gh run rerun <run-id> --failed`.

## Tools

`tools/read_trv.py` validates a `.trv` recording and can export every frame as `.npz` (same keys as a Snapshot file). It also prints the time span and the median interval between frames:

```bash
python tools/read_trv.py capture.trv [--export DIR]
```

Exit code `0` = valid file, `1` = invalid or truncated. File format: [docs/RECORDER.md](../docs/RECORDER.md).

## Troubleshoot

### ModuleNotFoundError: No module named '\_tkinter'

It means your version of Python is not configured to use Tkinter.

Install tkinter with `brew install python-tk`

Note : if you use PyEnv, you need to first uninstall your local Python version, install Tkinter and install the version of Python again via PyEnv.

## Developer Documentation

[docs/PLUGIN.md](../docs/PLUGIN.md) will give you a good overview of the plugin and modular system.

[docs/RECORDER.md](../docs/RECORDER.md) documents the recorder, a built-in component that runs background threads (good reference for threading and cleanup patterns).

[image_enhancement plugin](../plugins/image_enhancement/__init__.py) is a full example of a plugin that changes the data stream.

[SKILLS.md](SKILLS.md) can be used to ask AI agents to directly build your desired plugin.

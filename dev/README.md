# Development resources

## Requirements

- **macOS on Apple Silicon (M1+)**: Required for high-performance zero-copy memory buffers via CoreVideo and AVFoundation.
- **Python 3.11+ (Native ARM64 build)**: Do not use an x86 version under Rosetta 2, or video frame extraction performance will severely degrade. Ideally Python 3.14+ for `ttk` v9+ SVG support. You can use [PyEnv](https://github.com/pyenv/pyenv#installation) to install any Python version.
- **Tkinter 9+**: If older (Tk 8.6), SVG icons fall back to Unicode glyphs (▶ ⏸ ⏮ ⏭ ▲), but the application will still function perfectly.
- **Xcode Command Line Tools**: Only required if a pre-compiled wheel for PyObjC is not available for your specific Python/macOS environment. It allows `pip` to build the C-extensions from source. Install via terminal: `xcode-select --install`
- **Camera Permissions**: macOS will terminate the script unless your Terminal or IDE is granted Camera access in `System Settings > Privacy & Security > Camera`.

## Quick Start

Ensure you have Python 3.11+ installed. The `ttk` version 9+ is required for the application's SVG compatibility, but not mandatory.

1. Clone this repository.

   1.1 ideally use a virtual environment

   ```bash
   python -m venv .venv
   source .venv/bin/activate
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

   **Core only (headless/other):**
   ```bash
   pip install -r requirements.txt
   ```

3. Connect your thermal camera via USB. (optional, you can also load [raw file](thermal_pictures/tc001_snapshot.npz) )
4. Run the application:
   ```bash
   python main.py
   ```

## Running Tests

Tests use the standard library `unittest` (no extra dependency):

```bash
python -m unittest discover -s tests -v
```

| File | Covers |
| --- | --- |
| `tests/test_functions.py` | Temperature conversion (`to_degrees_c`, `to_raw`) |
| `tests/test_processor.py` | Frame processing, calibration-frame detection |
| `tests/test_recorder_engine.py` | `RecordingEngine`: file format, stride trimming, dropped / calibration frames, errors |
| `tests/test_recorder_player.py` | `RecordingPlayer`: indexing, truncated files, pause / step / seek |
| `tests/test_read_trv.py` | `tools/read_trv.py` validation and export |

## Tools

`tools/read_trv.py` validates a `.trv` recording and can export every frame as `.npz` (same keys as a Snapshot file):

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

[image_enhancement PLUGIN](../plugins/image_enhancement/__init__.py) as a full exemple of a data-stream-manipulation plugin.

[SKILLS.md](SKILLS.md) can be used to ask AI agents to directly build your desired plugin.

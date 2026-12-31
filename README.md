# ThermaliZed

![ThermaliZed showing a snapshot of a room: colder window frame and lines in the wall, with the controls on the left](docs/assets/screenshots/app-overview.png)

**ThermaliZed**

> An extensible platform for real-time visualization and processing of raw thermal data.

ThermaliZed is a developer-first tool designed for researchers, engineers, and R&D teams working with thermal imaging systems. It enables interactive exploration, manipulation, and extension of 16-bit thermal data pipelines from both live cameras and recorded datasets.

![thermaliZed logo](thermalized_120.png)

![Python Version](https://img.shields.io/badge/python-3.12+-blue.svg)

**[Download from the Releases page](https://github.com/simonpra/ThermaliZed/releases)** · [Install](#install) · [Status](#status) · [Known limitations](#known-limitations)

> [!IMPORTANT]
> ThermaliZed is pre-release software. Temperature readings are estimates. Do not use them for medical, safety or other critical decisions.

## Install

Each release has one package per system. None of them needs Python. The builds are not signed, so your system warns you the first time.

| System | File |
| --- | --- |
| Windows, x64 | `ThermaliZed_Win_x64_v<version>.zip` |
| macOS, Apple silicon | `ThermaliZed_Mac_arm64_v<version>.dmg` |
| macOS, Intel | `ThermaliZed_Mac_x64_v<version>.dmg` |
| Linux, amd64 (Debian, Ubuntu) | `thermalized_<version>_amd64.deb` |
| Linux, arm64 (Raspberry Pi OS 64-bit) | `thermalized_<version>_arm64.deb` (since 0.3.1-beta) |

The macOS packages are built on macOS 15, the Linux arm64 package on Ubuntu 22.04, the Linux amd64 and Windows packages on GitHub's current Ubuntu and Windows runners. Older system versions are not tested.

### Windows

1. Extract the whole `.zip`.
2. Run `ThermaliZed.exe` inside the `ThermaliZed` folder.
3. If SmartScreen says "Windows protected your PC", click **More info**, then **Run anyway**.

### macOS

1. Open the `.dmg` and drag **ThermaliZed** to **Applications**.
2. Open the app. macOS blocks it. Close the message.
3. Go to **System Settings > Privacy & Security**, scroll down to **Security** and click **Open Anyway**. Confirm.
4. Allow camera access when asked. If you refused it, turn it on in **System Settings > Privacy & Security > Camera**.

### Linux

```bash
sudo apt install ./thermalized_<version>_amd64.deb   # Raspberry Pi: _arm64.deb
sudo usermod -aG video $USER   # camera access
```

Log out and back in after the second command. Then start **ThermaliZed** from the application menu, or run `thermalized`.

### Check your download (optional)

Each release includes `SHA256SUMS.txt`. Put it in the same folder as your download.

```bash
sha256sum -c SHA256SUMS.txt --ignore-missing        # Linux
shasum -a 256 -c SHA256SUMS.txt --ignore-missing    # macOS
```

On Windows, run `Get-FileHash <file>` in PowerShell and compare the result with the line in the file.

## First run

Plug in the camera, pick it in the **Device Status** card and click **Connect**.

![ThermaliZed on Windows 11, connected to a TC001: a warm laptop, with the hottest and coldest points marked](docs/assets/screenshots/windows-live.png)

![ThermaliZed on Linux, showing a snapshot of a house window and its shutters, with the hottest and coldest points marked](docs/assets/screenshots/linux-snapshot.png)

### Command line options

| Option | Effect |
| --- | --- |
| `--simulate` | Use a simulated camera. No hardware needed. |
| `--debug` | Write a more detailed log. |

```bash
python main.py --simulate                                            # from source
thermalized --simulate                                               # Linux package
/Applications/ThermaliZed.app/Contents/MacOS/ThermaliZed --simulate  # macOS package
ThermaliZed.exe --simulate                                           # Windows package
```

### Where your files are

Calibration profiles and the log are in the user data folder:

| System | Folder |
| --- | --- |
| macOS | `~/Library/Application Support/ThermaliZed` |
| Windows | `%APPDATA%\ThermaliZed` |
| Linux | `$XDG_CONFIG_HOME/thermalized`, or `~/.config/thermalized` |

- The log file is `logs/thermalized.log` in that folder.
- Put your own plugins in the `plugins` folder there and restart the app. See the [plugin guide](docs/PLUGIN.md). Only install plugins you trust.
- Set `THERMALIZED_DATA_DIR` to use another folder.
- Set `THERMALIZED_PORTABLE=1` to keep the data next to the executable (or in the source checkout).

Snapshots are saved in `~/Pictures/TC001_Snapshots` by default, recordings in `~/Pictures/TC001_Recordings`.

## Status

| Area | State |
| --- | --- |
| Processing, recording, playback, snapshots, calibration | Covered by automated tests with simulated or mocked cameras |
| Tests on Linux, Windows and macOS | Run in CI on every pull request |
| Release packages | CI starts each one with the simulated camera |
| Topdon TC001 on macOS | Detection, live view, temperature readout, snapshots, recording and playback checked on macOS 26.6 (Apple M3), running from source |
| Topdon TC001 on Windows | Detection and live view checked on Windows 11, running from source |
| App on Linux, simulated camera | Tests, live view and the packaged app checked on Ubuntu 24.04 under WSL 2 |
| Topdon TC001 on Raspberry Pi (arm64) | Detected and working on a Raspberry Pi 4 Model B (2 GB) with 64-bit Raspberry Pi OS 12 (Bookworm), with a `.deb` built and installed on it. Other models are not tested. The package built by CI is not yet tested with a camera |
| Topdon TC001 on other Linux systems (amd64) | Not verified on a real machine. Under WSL 2 the camera connects, but USB passthrough delivers incomplete frames |
| Other cameras | Not tested |

Reports from real hardware are welcome in the [issues](https://github.com/simonpra/ThermaliZed/issues).

## Known limitations

- Temperatures are a direct conversion of the sensor values. There is no emissivity or reflected temperature correction, and accuracy has not been measured.
- Spatial calibration evens out the image. It is not a blackbody calibration.
- No global temperature offset and no button to trigger the camera shutter.
- The builds are not signed or notarized.
- On Intel Macs, you cannot drop files on the image. Use the **File** menu.
- Window size and display settings are not saved between sessions. Calibration profiles are.
- Plugins in the packaged app cannot use extra Python packages. Run from source for that.
- The plugin API may change between pre-release versions.
- `.xls` files are not supported. Save them as `.xlsx` or `.csv`.

## What is it for?

- Visualize live thermal camera streams with low latency
- Load and explore thermal datasets (`.npz`, `.csv`, `.xlsx`): use the menu, or drop a file on the image
- Manipulate 16-bit thermal data without compression loss
- Adjust temperature bounds, contrast, and color palettes interactively
- Interactively hover and pin individual sensor pixels to read their temperature
- Correct sensor spatial gradients and optical shading with interactive Gradient and Flat-Field calibration
- Record the raw 16-bit stream losslessly to `.trv` files and replay it with play/pause, frame stepping and a seek timeline
- Record a timelapse of slow changes, with one frame every 1 second to 24 hours
- Easily build and integrate custom data processing plugins
- Prototype thermal analysis pipelines in real time

## Recording & Playback

The built-in **Video Recorder** panel (left sidebar) saves the raw sensor stream to a compressed `.trv` file and replays it through the normal pipeline, so every plugin works on recorded footage exactly as on a live feed.

- **Start / Stop Recording**: choose a file (default folder `~/Pictures/TC001_Recordings`); live stats show duration, frames and size.
- **Timelapse**: tick the box to keep one frame every N seconds, minutes or hours (24 hours at most) instead of all of them. Playback shows when each image was taken; click the speed to switch between 5, 10 and 25 fps.
- **Load Recording**: opens the file and shows a transport overlay on the canvas (⏮ step back, ⏯ play/pause, ⏭ step forward, timeline slider).
- **Stop Playback / Resume Live**: returns to the camera feed (or press `Escape`; press `Space` to play/pause during playback).
- Inspect or convert a file from the command line:

  ```bash
  python tools/read_trv.py capture.trv                  # validate + summary
  python tools/read_trv.py capture.trv --export frames/ # one .npz per frame
  ```

👉 Details and the file format: [docs/RECORDER.md](docs/RECORDER.md)

## Spatial Calibration

The built-in **Calibration** panel (bottom of the left sidebar) corrects spatial temperature gradients and lens shading on 16-bit radiometric data before normalization and temperature readouts:

- **Flat-Field Mode**: point the camera close to a uniform, matte, non-reflective surface and click **Capture Uniform Frame** (averages 8 live frames, with adjustable smoothing $\sigma$).
- **Gradient Mode**: click **Calibrate on Canvas** to drag **A → B** handles directly across a gradient (or click **Auto-Fit Plane** for a 1-click least-squares fit).
- **Auto-Load Persistence**: profiles save as `.npz` files in `calibrations/` inside the [user data folder](#where-your-files-are) and load again on startup; raw snapshots and recordings remain untouched.

![The same scene before and after flat-field calibration: the darker left side is evened out](docs/assets/screenshots/calibration-before-after.png)

👉 Full calibration guide, tips & limitations: [docs/CALIBRATION.md](docs/CALIBRATION.md)

## Plugin System

ThermaliZed includes an event-driven plugin architecture that allows you to:

- inject custom image processing logic into the 16-bit pipeline
- draw HUD overlays (crosshairs, labels, borders) via the `HUDEngine`
- build interactive tools on top of the thermal canvas (hover, click, select)
- extend the UI with new sidebar controls or visualizations
- create reusable thermal data pipelines

👉 See [docs/PLUGIN.md](./docs/PLUGIN.md) for a high-level overview

👉 Example reference plugins in [`plugins/`](plugins/):

- [`image_enhancement`](plugins/image_enhancement/__init__.py) — 16-bit contrast / gamma / blur pipeline plugin with sidebar UI
- [`temp_overlay`](plugins/temp_overlay/__init__.py) — HUD overlay marking MIN / MAX temperature spots
- [`interactive_canvas`](plugins/interactive_canvas/__init__.py) — pixel hover & selection on the live canvas

Using a single `__init__.py` file per plugin!

## Architecture Overview

```
main.py
└── AppContext                  # Central state & plugin loader
    ├── EventBus                # Pub/sub + sequential pipeline
    ├── ThermalDeviceManager    # Cross-platform device backend
    └── Plugins (auto-discovered)
         ├── src/core/components/   # Built-in: renderer, controls, overlays, snapshot, recorder, calibration
         └── plugins/               # External: image_enhancement, temp_overlay, interactive_canvas

tools/read_trv.py               # CLI validator / exporter for .trv recordings

Processing Pipeline (per frame):
  FRAME_READY → processor.py
      ├── CALIBRATION_PIPELINE (16-bit uint16 — radiometric offset before stats/overlays)
      ├── RAW_FRAME_PIPELINE   (16-bit uint16 — visual enhancement)
      ├── IMAGE_PIPELINE       (8-bit BGR heatmap — modifiable)
      └── HUD_DRAW             (canvas + bbox + raw_payload — overlay hook)

HUD Engine (src/utils/hud/):
  HUDEngine    — layer registry, memoisation, draw API
  CoordMapper  — sensor ↔ canvas coordinate math
  TickEngine   — async canvas.after() loop for hover / animations
  library/     — stateless drawing primitives and composites
```

## Included Plugins

| Plugin               | Hook                      | Purpose                                           |
| -------------------- | ------------------------- | ------------------------------------------------- |
| `image_enhancement`  | `RAW_FRAME_PIPELINE`      | Contrast (alpha), Gamma (texture), Blur           |
| `temp_overlay`       | `HUD_DRAW`                | Crosshair + label at MIN / MAX sensor pixels      |
| `interactive_canvas` | `HUD_DRAW` + `TickEngine` | Hover border and pinned pixel temperature readout |

## Supported Inputs

<img width="600" height="312" alt="TCView" src="https://github.com/user-attachments/assets/989635c2-8228-42dc-a134-7bd352c7a5b4" />

ThermaliZed is built for the Topdon TC001. The other cameras below may also work, but are not tested:

- **Topdon**: TC001 - TESTED
- **InfiRay**: P2 Pro
- **InfiRay**: T2 Series (T2L, T2S Plus, T2 Pro)
- _Other generic UVC thermal cameras utilizing the InfiRay Tiny1-C core or similar chipsets._

And can as well load:

- **`.trv` recordings**: raw videos recorded by ThermaliZed (see [Recording & Playback](#recording--playback)).
- **`.npz` snapshots**: single raw frames saved by the Snapshot tool.
- **Excel (`.xlsx`) or CSV files**: one temperature in °C per cell, no header. CSV may use commas, semicolons or tabs.

## Development Resources

To run from source, build packages or run tests, see [dev/README.md](dev/README.md). To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md). To report a security problem, see [SECURITY.md](SECURITY.md).

Plugin dev guide: [docs/PLUGIN.md](docs/PLUGIN.md)

HUD Engine internals and plugin drawing API: [docs/HUD_ENGINE.md](docs/HUD_ENGINE.md)

Recorder, playback and `.trv` file format: [docs/RECORDER.md](docs/RECORDER.md)

Spatial calibration workflows, tips & pipeline internals: [docs/CALIBRATION.md](docs/CALIBRATION.md)

Keyboard shortcuts & canvas controls: [docs/KEYBINDINGS.md](docs/KEYBINDINGS.md)

## Examples

Auto and manual leveling: when a hot cup enters the view, the auto scale stretches and the hand fades. The manual scale stays fixed. The colors change, not the measured temperatures.

![A hand and a hot cup of tea, with auto-leveling on the left and manual leveling on the right](docs/assets/screenshots/leveling-auto-vs-manual.gif)

Temperature steps with live view

https://github.com/user-attachments/assets/e9fc57ef-a1ed-415e-96f2-c2db8a09bafc

Manual temperature leveling with Excel file loaded

https://github.com/user-attachments/assets/f61b616a-568d-4183-b353-2b1a8ca1b7d6

Temperature/Gradient steps on loaded file

https://github.com/user-attachments/assets/304a9ccd-7da5-4aaa-b65e-ed2e02f7c480

Texture & Contrast on loaded file

https://github.com/user-attachments/assets/dde45412-b15c-42bd-ad21-ff663183d3a0


## License

[MIT](LICENSE) © 2026 Simon Pra and ThermaliZed contributors.

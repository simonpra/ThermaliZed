# Recorder & Playback

The **Video Recorder** is a built-in component (`src/core/components/recorder/`). It saves the raw sensor stream to disk as a `.trv` (Thermal Raw Video) file and plays it back through the normal processing pipeline, as if the camera were live.

Because it records the **raw packed frame** (before any pipeline step, colormap or HUD), nothing is lost. Every plugin (`image_enhancement`, `temp_overlay`, `interactive_canvas`, ...) works on replayed footage exactly as on a live feed.

---

## Architecture

```mermaid
flowchart LR
    CAM["Camera capture thread"] -->|frame listener| RP["Recorder PluginClass"]
    RP -->|enqueue_frame| ENG["RecordingEngine thread"]
    ENG -->|zlib + write| F[(".trv file")]
    F --> PL["RecordingPlayer thread"]
    PL -->|"state['frozen_frame_data'] (source='playback')"| AC
    UI["RecorderFrame / PlaybackOverlay"] --> RP
```

| File | Class | Role |
| :--- | :--- | :--- |
| `recorder/__init__.py` | `PluginClass` | Controller. Listens to every camera frame while recording, subscribes to `STOP_PLAYBACK_REQUEST` and `CAMERA_STATE_CHANGED`, owns the engine and player, handles file dialogs and mutual exclusion. |
| `recorder/engine.py` | `RecordingEngine` | Writer thread: validates frames, compresses and writes them. |
| `recorder/player.py` | `RecordingPlayer` | Reader thread: indexes the file, then feeds frames into `frozen_frame_data` with correct timing. |
| `recorder/ui.py` | `RecorderFrame`, `PlaybackOverlay` | Sidebar panel and the transport overlay drawn on the canvas. |
| `tools/read_trv.py` | - | Command-line validator / exporter. |

---

## User Workflow

1. **Record**: connect a camera, click **Start Recording**, choose a file (default folder `~/Pictures/TC001_Recordings`, name `tc001_vid_YYYYmmdd_HHMMSS.trv`). The panel shows the elapsed time, the number of frames and the file size, for example `1:15 | 1875 frames | 125.2 MB`. Click **Stop Recording** to finish.
2. **Play**: click **Load Recording**. A transport overlay appears on the canvas:
   - ⏮ / ⏭ step one frame (this pauses playback),
   - ⏯ play / pause (pressing play at the end restarts from frame 0),
   - timeline slider to seek, with a `current / total` frame counter.
3. **Resume live**: click **Stop Playback / Resume Live**.

### Timelapse

Tick **Timelapse** in the panel and choose the interval, from 1 second to 24 hours, before you start recording (default name `tc001_timelapse_YYYYmmdd_HHMMSS.trv`). The first frame is saved at once, then one per interval. The panel shows the time left before the next one. The interval cannot change during a recording.

The result is a normal `.trv` file with fewer frames. On playback, the transport overlay also shows the capture date and time of the current image, and the playback speed: click it to switch between 5, 10 and 25 fps.

Size, at about 70 KB per frame:

| Interval | Per day |
| :--- | :--- |
| Every frame (25 fps) | 150 GB |
| 1 second | 6 GB |
| 10 seconds | 600 MB |
| 1 minute | 100 MB |

Before a long recording:

- Keep the computer awake: nothing is recorded while it sleeps.
- If the camera is lost, the recording ends and the file is saved. It does not start again on its own.
- Nothing is recorded while a snapshot is open. The timelapse continues when you resume live.

![A recording during playback, with the transport overlay at the bottom right](assets/screenshots/playback.png)

---

## TRV1 File Format

All values are little-endian.

```
Header (16 bytes)    struct '<4sIIf'
    magic    4s   b'TRV1'
    width    uint32   packed frame width   (256 on the TC001)
    height   uint32   packed frame height  (384 on the TC001)
    fps      float32  nominal frame rate

Frame block (repeated)
    struct '<4sdI' (16 bytes)
        marker        4s       b'FRME'
        timestamp     float64  capture time, seconds since epoch
        payload_size  uint32   size of the compressed payload
    payload           zlib-compressed bytes (level 1)
                      = height * width * 2 bytes once decompressed
```

`width` / `height` describe the **whole packed frame**. The thermal data is the bottom half (rows `height // 2` onward), 16-bit little-endian, as everywhere else in the app (see `process_thermal_frame`).

### Minimal reader

```python
import struct, zlib
import numpy as np

with open("capture.trv", "rb") as f:
    magic, w, h, fps = struct.unpack("<4sIIf", f.read(16))
    assert magic == b"TRV1"
    while header := f.read(16):
        marker, ts, size = struct.unpack("<4sdI", header)
        assert marker == b"FRME"
        frame = np.frombuffer(zlib.decompress(f.read(size)), dtype=np.uint8)
        thermal = frame.reshape(h, w, 2)[h // 2:].view("<u2").reshape(h // 2, w)
```

---

## Behaviour & Guarantees

**Recording**

- The FPS stored in the header is `state['infos']['fps']` when it is between 5 and 120, otherwise 25 on macOS or 30 elsewhere.
- Frames whose whole thermal half equals `0x8000` (sensor calibration placeholder) are **skipped** and counted in `calibration_frames_skipped`.
- Rows padded with extra stride are trimmed so the stored frame is always tightly packed `height * width * 2` bytes. Frames of any other size are ignored.
- Frames come straight from the capture thread (`camera.add_frame_listener`), so a busy interface does not lose any. A frame delivered twice is written once.
- **Timelapse**: the capture times stay on a fixed grid (start + N intervals), so they do not drift, and a missed one is skipped. They follow a monotonic clock, so changing the system time has no effect. If a due frame is a calibration placeholder or is dropped, the next good frame is saved instead.
- The writer queue holds 120 frames. When it is full, new frames are **dropped** and counted in `dropped_frames`, which the recorder card shows; the UI is never blocked.
- The file is flushed every 10 frames. A timelapse writes every frame to disk at once (`fsync`), so another program can read the file during the recording, and a power cut does not lose the frames already taken. On stop the queue is drained before the thread exits.
- Write errors (`OSError`, ...) are stored in `engine.error` and reported through the `on_error` callback, which the plugin sends to the main thread with `context.post()`. The recording then ends and `RECORDING_STATE_CHANGED(False)` is published.

**Playback**

- On load the file is **indexed first** (`frame_offsets`, `frame_timestamps`). Indexing stops at the first truncated or corrupt block, so recordings cut short by a crash still play up to the last complete frame.
- Timing follows the recorded timestamps, except for a timelapse (see below). A gap outside 1 ms to 2 s falls back to `1 / fps`.
- A file whose **median** gap is 0.5 s or more is a timelapse. It plays at a fixed rate, 10 fps by default, whatever its interval. Nothing in the file marks it as a timelapse: the header still holds the frame rate of the camera.
- A single payload may not exceed 32 MiB (protects against corrupt files).
- Playback pauses on the last frame.

**Mutual exclusion & readiness**

- Recording readiness reflects actual camera connection (`state['camera_connected']` and `camera.is_connected`) plus live frame availability rather than discovered device count: **No camera connected** (grey) → **Waiting for stream...** (amber) → **Ready** (green).
- Disconnecting the camera (`CAMERA_STATE_CHANGED(False)`) stops and finalizes any active recording cleanly.

| Action | Effect |
| :--- | :--- |
| Start recording while a **snapshot** is frozen | Refused (resume live first). |
| Start recording while a recording is **playing** | Playback is stopped first. |
| Load a recording while **recording** | The recording is stopped and saved first. |
| Load a **snapshot** while a recording is **playing** | `STOP_PLAYBACK_REQUEST` stops and joins the player first, then broadcasts `PLAYBACK_STOPPED`. |
| Live frames while `frozen_frame_data` is set | Not recorded. |

---

## Python API

### `RecordingEngine(filepath, width, height, fps=30.0, on_error=None, max_queue_size=120, interval=None, clock=time.monotonic)`

A `threading.Thread` (daemon). Raises `ValueError` for non-positive sizes or a non-finite / non-positive `fps` or `interval`. With `interval` (seconds), it records a timelapse; pass it every camera frame, it keeps those that are due.

| Member | Description |
| :--- | :--- |
| `start_recording()` | Starts the thread and writes the header. |
| `enqueue_frame(frame_data)` | Accepts a `FRAME_READY` payload (`frame`, optional `stride`, `timestamp`). Non-blocking. |
| `stop_recording(timeout=5.0)` | Drains the queue and joins. Returns `True` if the thread exited. |
| `next_capture_in` | Seconds until the next timelapse frame, or `None` without an interval. |
| `is_recording`, `frames_written`, `bytes_written`, `dropped_frames`, `calibration_frames_skipped`, `error`, `start_time` | Live statistics. |

### `RecordingPlayer(filepath, context)`

A `threading.Thread` (daemon). The constructor indexes the file; check `frame_offsets` is non-empty before calling `start()`.

| Member | Description |
| :--- | :--- |
| `toggle_pause()` | Pause / resume (rewinds if at the end). |
| `step_frame(direction)` | Pauses and moves by `direction` frames (negative = back). |
| `seek_frame(index)` | Jumps to a frame; ignored when out of range. |
| `set_playback_fps(fps)` | Plays at a fixed rate, or follows the recorded timing with `None`. |
| `stop_playback(timeout=2.0)` | Stops and joins. Returns `True` if the thread exited. |
| `is_timelapse`, `frame_interval`, `playback_fps` | Whether the file is a timelapse, its median gap in seconds, and the fixed rate (`None` = recorded timing). |
| `width`, `height`, `fps`, `frame_offsets`, `frame_timestamps`, `current_frame_idx`, `is_paused`, `is_playing`, `error` | State. |

---

## `tools/read_trv.py`

```bash
python tools/read_trv.py capture.trv                    # validate + summary
python tools/read_trv.py capture.trv --export frames/   # also write frame_00001.npz ...
```

The summary includes the time span and the median interval between frames, which is the interval of a timelapse.

Exit code is `0` for a fully valid file and `1` otherwise (bad magic, truncated block, wrong decompressed size, ...).

Each exported `.npz` holds `frame`, `width`, `height`, `stride`, `timestamp`, the same keys as a Snapshot file, so it can be reopened with the Snapshot loader.

---

## Plugin Interop

During playback the application behaves as if a frame were frozen, so `FRAME_READY` carries the extra keys below. Plugins can tell playback from live data and from snapshots:

```python
frozen = context.state.get('frozen_frame_data')
if isinstance(frozen, dict) and frozen.get('source') == 'playback':
    idx = frozen['frame_index']             # position in the file
    recorded_at = frozen['recorded_timestamp']
```

| Key | Meaning |
| :--- | :--- |
| `source` | `'playback'` (absent for snapshots). |
| `frame_index` | Index of the frame in the file. |
| `recorded_timestamp` | Original capture time. |
| `timestamp` | Time the frame was pushed (now). |

> [!NOTE]
> Worker threads must never touch Tkinter. The recorder only assigns `state['frozen_frame_data']` from its thread and sends log messages through `context.post()`. See the threading rules in [dev/SKILLS.md](../dev/SKILLS.md).

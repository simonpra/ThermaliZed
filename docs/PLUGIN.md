# ThermaliZed Plugin Guide

ThermaliZed is built around a **"Micro-Core"** architecture where functionality is extended via modular plugins. Plugins are automatically discovered and loaded on startup, hooking into the central **EventBus** or specialized **Pipelines** to process thermal data and inject new features.

The application interface is divided into three distinct zones, each serving a specific UX purpose:

1. **Main Content**: The primary canvas where the thermal image is rendered and interactive overlays are drawn.
2. **Left Sidebar**: A dedicated container for plugin-provided UI controls, such as sliders, toggles, and settings.
3. **Bottom Bar**: A persistent status area featuring a console-style log that displays system messages via the `LOG_MESSAGE` event.

![UI Zones](./assets/ui-zones.svg)

## Core Concepts

Plugins are discovered on startup in two places:

- **Shipped plugins**: the `plugins/` folder of the source code, included in the packaged app.
- **Your plugins**: the `plugins` folder inside the user data folder. The app creates it on first launch, and it works the same from source and in the packaged app:
  - **macOS**: `~/Library/Application Support/ThermaliZed/plugins`
  - **Windows**: `%APPDATA%\ThermaliZed\plugins`
  - **Linux**: `~/.config/thermalized/plugins`

To install a plugin, copy its folder there and restart the app. Notes:

- If your folder has the same name as a shipped plugin, the shipped one is used and a message appears in the console. Rename yours.
- Use relative imports between the files of a plugin (`from .helper import x`).
- The packaged app has the Python standard library, `numpy`, `cv2`, `PIL`, `openpyxl` and ThermaliZed's own `src` modules. Other packages are not available: run from source if you need them.

> [!WARNING]
> A plugin is ordinary Python code with full access to your files and account. Only install plugins you trust.

To be recognized, each plugin folder must contain an `__init__.py` file that defines a class named exactly **`PluginClass`**, inheriting from `SystemComponent` (`src.core.plugin_base`).

### The SystemComponent Lifecycle

Every plugin interacts with the application through three primary lifecycle hooks:

| Hook                         | Timing                            | Primary Purpose                                                          |
| :--------------------------- | :-------------------------------- | :----------------------------------------------------------------------- |
| `on_load(self, context)`     | During application initialization | Storing the `AppContext`, subscribing to events, and initializing state. |
| `get_ui(self, parent, zone)` | During UI construction            | Returning a `ttk.Frame` for specific UI zones (e.g., `left_sidebar`).    |
| `on_unload(self, context)`   | During application shutdown       | Unsubscribing from events, stopping background threads, and cleanup.     |

> [!TIP]
> Return `None` from `get_ui` if your plugin does not require a graphical interface.
>
> `PluginClass` also supports two optional class attributes:
> - `ui_order = 0` — controls vertical ordering in the left sidebar (lower values mount higher; e.g., `calibration` uses `100` to sit at the bottom).
> - `enabled = True` — set to `False` to prevent `AppContext` from loading the plugin without deleting its folder.

If `on_load` or `get_ui` raises, the plugin is unloaded and the app starts without it. The error and its traceback are in the log file (`logs/thermalized.log` in the user data folder).

### API Stability

ThermaliZed is pre-release software, so the plugin API can still change between versions. Changes are listed in `CHANGELOG.md`.

| Status | Parts |
| :--- | :--- |
| **Stable**: not expected to change | `SystemComponent` hooks, `ui_order`, `enabled`; `event_bus.publish` / `subscribe` / `unsubscribe` / `pipeline`; `context.post`; the events and pipelines listed in this guide; `HUDEngine` `draw_sensor_*`, `clear` and `set_sensor_mapping` |
| **Experimental**: can change at any time | `src.gui` widgets and theme names, `context.state` keys not listed in this guide, services other than `camera`, the calibration and recorder internals, anything starting with `_` |

From a worker thread, use `context.post(event, data)`. `event_bus.publish` and Tkinter calls are only safe on the main thread.

### Minimal Plugin Example

A basic plugin that logs a message when loaded:

```python
# plugins/hello_world/__init__.py
from src.core.plugin_base import SystemComponent

class PluginClass(SystemComponent):
    def on_load(self, context):
        # Store context for future use (event bus, state, etc.)
        self.context = context

        # Publish a message to the console
        context.event_bus.publish('LOG_MESSAGE', "Hello, World! Plugin loaded!")
```

---

## The Event Bus

The `context.event_bus` serves as the central communication hub, allowing decoupled interaction between the application core and plugins. It supports three distinct communication patterns:

### 1. `publish(event_name, payload)` — Fire-and-Forget

Used to broadcast an event to all subscribers. The publisher does not track or receive any data back from listeners.

```python
self.context.event_bus.publish('LOG_MESSAGE', "Custom plugin event triggered.")
```

### 2. `subscribe(event_name, callback)` — Passive Listener

Used to listen for and react to specific system or plugin events.

```python
self.context.event_bus.subscribe('METADATA_READY', self._on_metadata)
```

> [!NOTE]
> For shutdown cleanup, implement `on_unload(self, context)` on your `PluginClass` rather than subscribing to a quit event — `ThermalApp` calls `plugin.on_unload(context)` directly when closing.

### 3. `pipeline(event_name, data, raw)` — Sequential Interceptor

A specialized pattern used for data processing (e.g., image manipulation). Subscribers receive the current state and can return a modified version for the next plugin in the chain.

- **Callback Args**: `(data, raw)` — `data` is the mutable payload; `raw` is the original source.
- **Return Value**: Return the modified `data` to update the pipeline, or `None` to skip modification.

> [!WARNING]
> **Execution Order**: Currently, pipeline subscribers are executed in the order they were discovered and loaded. Explicit control over execution priority is a planned feature for a future release.

---

### Standard System Events

The following events are broadcasted by the core and can be utilized by any plugin:

| Event Name         | Payload Type | Description                                                                                                                               |
| :----------------- | :----------- | :---------------------------------------------------------------------------------------------------------------------------------------- |
| `LOG_MESSAGE`      | `str`        | Text to be displayed in the bottom console log.                                                                                           |
| `FRAME_READY`      | `dict`       | A new frame: `frame`, `width`, `height`, `stride`, `timestamp` (+ `source`, `frame_index`, `recorded_timestamp` during recording playback). |
| `METADATA_READY`   | `dict`       | Consolidated frame stats and display settings (`min_c`, `max_c`, `min_raw`, `max_raw`, `norm_min`, `norm_max`, `fps`, `proc_time_ms`, etc.). |
| `COLORMAP_CHANGED` | `int`        | OpenCV colormap code (from `COLORMAPS[idx][0]`, e.g., `cv2.COLORMAP_INFERNO`) broadcast when the user selects a colormap.                 |
| `HUD_DRAW`         | `dict`       | The primary hook for drawing custom graphics onto the canvas (keys: `canvas`, `bbox`, `raw_payload`, `rendered_rgb`).                     |
| `CAMERA_STATE_CHANGED` | `bool`   | Broadcast by device controls when a camera connects (`True`) or disconnects (`False`).                                                    |
| `STOP_PLAYBACK_REQUEST` | `None`  | Request to stop any active `.trv` playback synchronously (e.g. before loading a snapshot).                                                |
| `PLAYBACK_STOPPED` | `None`       | Broadcast by the recorder after playback stops and playback `frozen_frame_data` is cleared.                                               |
| `LOAD_SNAPSHOT_REQUEST` | `str` or `None` | Open this `.npz`, `.csv` or `.xlsx` file, or show the file dialog if there is no path.                                            |
| `LOAD_RECORDING_REQUEST` | `str` or `None` | Play this `.trv` file, or show the file dialog if there is no path.                                                             |
| `TOGGLE_RECORDING_REQUEST` | `None` | Request from menu/shortcut to start or stop `.trv` recording.                                                                           |
| `TOGGLE_PLAYBACK_PAUSE_REQUEST` | `None` | Request from `Space` shortcut to play/pause active `.trv` playback.                                                                |
| `RECORDING_STATE_CHANGED` | `bool` | Broadcast by the recorder when recording starts (`True`) or stops (`False`) to sync menu state.                                          |
| `RESUME_LIVE_REQUEST` | `None`    | Request from `Escape` shortcut to clear a loaded snapshot and resume the live feed.                                                       |
| `EXIT_CALIBRATION_MODE_REQUEST` | `None` | Request from `Escape` shortcut to exit interactive canvas calibration mode.                                                        |

---

## The Pipeline & Draw Hooks

The data processing pipeline follows a linear sequence: **Calibration** → **Raw Data** → **Image Generation** → **HUD Overlay**. Plugins can intercept and manipulate data at any of these stages.

---

### 1. `CALIBRATION_PIPELINE`

**Timing**: Fires on the 16-bit thermal array **before** `original_raw_16bit` is frozen, so radiometric corrections consistently affect auto-normalization, min/max Celsius stats, and all HUD/overlay temperature readouts.

**Function Signature**:

```python
def callback(self, data: np.ndarray, raw: np.ndarray) -> np.ndarray | None:
```

| Argument | Type                  | Description                                                            |
| :------- | :-------------------- | :--------------------------------------------------------------------- |
| `data`   | `np.ndarray (uint16)` | The current mutable 16-bit thermal array (192x256).                    |
| `raw`    | `np.ndarray (uint16)` | The original, uncalibrated sensor array. **Do not mutate.**            |

**Best Use**: Radiometric spatial calibration (gradient or flat-field offset correction). Return the modified `uint16` array to update the pipeline, or `None` for pass-through.

---

### 2. `RAW_FRAME_PIPELINE`

**Timing**: Fires immediately after the 16-bit thermal array is assembled, but **before** any normalization or colormapping.

**Function Signature**:

```python
def callback(self, data: np.ndarray, raw: np.ndarray) -> np.ndarray | None:
```

| Argument | Type                  | Description                                              |
| :------- | :-------------------- | :------------------------------------------------------- |
| `data`   | `np.ndarray (uint16)` | The current mutable 16-bit thermal array (192x256).      |
| `raw`    | `np.ndarray (uint16)` | The original, immutable sensor array. **Do not mutate.** |

**Best Use**: Sensor-level adjustments like noise reduction, gamma correction, or thermal inversion. Return the modified array to update the pipeline.

---

### 3. `IMAGE_PIPELINE`

**Timing**: Fires after the 16-bit data has been normalized and colormapped into an 8-bit BGR image, but **before** it is rendered to the UI.

Plugins can hook here to completely remap the image that will be displayed using the raw 16-bit data with their own logic.

**Function Signature**:

```python
def callback(self, data: np.ndarray, raw: dict) -> np.ndarray | None:
```

| Argument | Type                 | Description                                                                             |
| :------- | :------------------- | :-------------------------------------------------------------------------------------- |
| `data`   | `np.ndarray (uint8)` | The current 8-bit BGR image (192x256).                                                  |
| `raw`    | `dict`               | Metadata containing `'8bit'`, `'16bit'`, `'uncalibrated_16bit'`, and `'thermal_info'`.  |

> [!IMPORTANT]
> The `data` provided is the **source resolution** image. It will be scaled and zoomed to fit the canvas _after_ this hook finishes. This is the ideal place for custom colorization or edge-enhancement filters.

---

### 4. `HUD_DRAW`

**Timing**: Fired after the processed image has been positioned and scaled on the Tkinter canvas. This is the dedicated hook for all visual overlays (crosshairs, labels, etc.).

**Function Signature**:

```python
def callback(self, hud_context: dict) -> None:
```

| Key in `hud_context` | Type        | Description                                                    |
| :------------------- | :---------- | :------------------------------------------------------------- |
| `canvas`             | `tk.Canvas` | The active drawing surface.                                    |
| `bbox`               | `tuple`     | The `(x1, y1, x2, y2)` coordinates of the image on the canvas. |
| `raw_payload`        | `dict`      | The metadata dictionary (same as in `IMAGE_PIPELINE`).         |
| `rendered_rgb`       | `np.ndarray`| Latest displayed RGB heatmap array (used for backdrop blur).   |

```python
def _on_hud_draw(self, hud_context):
    canvas = hud_context['canvas']
    bbox   = hud_context['bbox']
    raw    = hud_context['raw_payload']

    # Access the 16-bit data for temperature math
    raw_16 = raw['16bit']

    # ... perform drawing on the canvas using bbox for positioning
```

> [!IMPORTANT]
> To go more in depth with the HUD engine please read the [HUD Engine](./HUD_ENGINE.md) documentation and the specific tutorial in [./HUD/README.md](./HUD/README.md).

---

## Quick-Start Examples

### Example 1 — 16-bit pipeline modifier (no UI)

```python
# plugins/my_logger/__init__.py
import numpy as np
from src.core.plugin_base import SystemComponent

class PluginClass(SystemComponent):
    def on_load(self, context):
        self.context = context
        context.event_bus.subscribe('RAW_FRAME_PIPELINE', self._on_frame)
        context.event_bus.publish('LOG_MESSAGE', "MyLogger loaded!")

    def on_unload(self, context):
        context.event_bus.unsubscribe('RAW_FRAME_PIPELINE', self._on_frame)

    def _on_frame(self, data, raw):
        print(f"Min: {np.min(raw)}, Max: {np.max(raw)}")
        return None  # pass-through
```

### Example 2 — HUD overlay with sensor coordinates

```python
# plugins/my_hud/__init__.py
import cv2
from src.core.plugin_base import SystemComponent
from src.utils.hud import HUDEngine, LAYER_MAIN

class PluginClass(SystemComponent):
    def __init__(self):
        super().__init__()
        self._hud = None

    def on_load(self, context):
        self.context = context
        context.event_bus.subscribe('HUD_DRAW', self._on_hud_draw)

    def on_unload(self, context):
        context.event_bus.unsubscribe('HUD_DRAW', self._on_hud_draw)
        if self._hud is not None:
            self._hud.clear(layer=LAYER_MAIN)

    def _on_hud_draw(self, hud_context):
        canvas = hud_context.get('canvas')
        bbox   = hud_context.get('bbox')
        raw    = hud_context.get('raw_payload', {})
        raw_16 = raw.get('16bit')
        if not canvas or not bbox or raw_16 is None:
            return

        if self._hud is None or self._hud.canvas is not canvas:
            self._hud = HUDEngine(canvas)

        self._hud.clear(layer=LAYER_MAIN)
        self._hud.set_sensor_mapping(bbox, raw_16.shape)

        _, _, min_loc, max_loc = cv2.minMaxLoc(raw_16)
        self._hud.draw_sensor_crosshair(max_loc[0], max_loc[1], color='red',  layer=LAYER_MAIN)
        self._hud.draw_sensor_crosshair(min_loc[0], min_loc[1], color='cyan', layer=LAYER_MAIN)
```

## State & Parameters

The `context.state` object is a shared dictionary containing the application's configuration and real-time metadata.

| Key                        | Description                                                                                                                               |
| :------------------------- | :---------------------------------------------------------------------------------------------------------------------------------------- |
| `params`                   | A dictionary of active processing parameters (e.g., `alpha`, `gamma`, `blur`, `colormap_index`).                                          |
| `infos`                    | Real-time frame statistics and display settings (`min_c`, `max_c`, `min_raw`, `max_raw`, `norm_min`, `norm_max`, `fps`, `proc_time_ms`).  |
| `devices`                  | List of discovered thermal camera names (`list[str]`, populated asynchronously by `ControlDeviceFrame`).                                  |
| `camera_connected`         | `bool` — `True` while a camera capture session is active (updated alongside `CAMERA_STATE_CHANGED`).                                      |
| `frozen_frame_data`        | Contains frame data if the app is in "Frozen", "File", or **recording playback** mode (`source == 'playback'`, see [RECORDER.md](./RECORDER.md)). |
| `rendered_frame`           | Latest displayed heatmap (`{'rgb', 'bbox'}`), shared by the renderer for backdrop-blur overlays.                                          |
| `canvas_interaction_owner` | Active tool currently owning canvas pointer interactions (e.g., `'calibration'` while dragging gradient handles), or `None`.              |

> [!TIP]
> Changes made to `context.state['params']` are immediately reflected in the next frame processed by the pipeline.

---

## UI Components & Styling

To maintain a consistent modern card-based aesthetic, plugins providing sidebar controls should inherit from **`BaseControlFrame`** (`src.core.components.controls.base`), which subclasses **`CardFrame`** (`src.gui.components.card`). Standard `tk.*` and `ttk.*` widgets also continue to render and scroll cleanly in the sidebar (mouse-wheel events are routed globally by `ScrollableFrame`).

### `BaseControlFrame` Helpers

This class provides pre-styled methods for common layout needs:

- `add_section_header(row, text, top_pad=0, icon=None, right_widget=None, divider=False)`: Adds a card header row with an optional monochrome icon (from `src.gui.icons`), flush-right widget or factory, and horizontal divider.
- `add_label_slider(row, label_text, variable, from_, to, resolution=1.0, command=None, inline=True, label_width=None)`: A standardized slider + synchronized spinbox composite (inline single row by default, or stacked with `inline=False`).

Other reusable pieces: `src.gui.components` exports `CardFrame`, `StatusBadge` (`neutral`/`success`/`error`), `Button` (supporting `variant="primary"|"secondary"|"icon"|"danger"` and `icon=...`), `Checkbox`, `Combobox`, `Slider`, `Spinbox`, `LabelFrame`, `ScrollableFrame`, and `ButtonIcon` (SVG icons incl. `play`, `pause`, `step-forward`, `step-backward`, with Unicode fallback on Tk 8.6). Icons live in `src.gui.icons.get_icon(root, name, size=16, color=...)`, and theme tokens live in `src.gui.theme`. `CanvasOverlay` (`src.core.components.overlay.canvas_overlay`) is the base class for controls floating on the canvas; `GradientOverlay` uses an RGBA `canvas.create_image(...)` item with real Gaussian backdrop blur over `rendered_frame`.

### Example: Sidebar UI

```python
import tkinter as tk
from src.core.components.controls.base import BaseControlFrame
from src.core.plugin_base import SystemComponent

class MyPluginUI(BaseControlFrame):
    def __init__(self, parent, context, **kwargs):
        super().__init__(parent, context=context, **kwargs)

        # Link a UI variable to global state
        self.params.setdefault('my_val', 1.0)
        self.val = tk.DoubleVar(value=self.params['my_val'])

        self.add_section_header(0, "My Custom Controls", icon="sliders")
        self.add_label_slider(1, "Level:", self.val, 0.0, 5.0, 0.1, self._on_change)

    def _on_change(self, _=None):
        self.params['my_val'] = self.val.get()

class PluginClass(SystemComponent):
    def on_load(self, context):
        self.context = context

    def get_ui(self, parent_widget, zone):
        if zone == 'left_sidebar':
            self.ui = MyPluginUI(parent_widget, self.context)
            return self.ui
        return None
```

---

## Useful Utilities

| Import Path                             | Purpose                                                    |
| :-------------------------------------- | :--------------------------------------------------------- |
| `src.utils.functions.to_degrees_c(raw)` | Converts a TC001 uint16 raw value to Celsius (°C).         |
| `src.utils.functions.to_raw(celsius)`   | Converts a Celsius value back to a TC001 uint16 raw value. |
| `src.utils.constants.COLORMAPS`         | A list of available OpenCV colormaps `(code, name)`.       |
| `src.utils.constants.DEFAULT_PARAMS`    | The default processing parameters for the application.     |

# ThermaliZed — AI Agent Guidelines

This document contains system-level instructions for AI coding assistants (Antigravity, Cursor, Copilot, etc.) that need to modify, debug, or extend the ThermaliZed repository.

> Read this document in full before making any changes. It encodes hard-won architectural decisions that prevent subtle bugs.

---

## 1. Architecture at a Glance

ThermaliZed uses a **strictly decoupled, event-driven** architecture. No component holds a direct reference to another — all communication flows through the `EventBus`.

```
AppContext  ←  single source of truth
  ├── event_bus      EventBus instance (pub/sub + pipeline)
  ├── state          dict: {'params', 'devices', 'camera_connected', 'infos', 'frozen_frame_data',
  │                         'rendered_frame', 'canvas_interaction_owner'}
  ├── services       dict: {'camera': ThermalDeviceManager, 'renderer_canvas': tk.Canvas}
  └── plugins        list of loaded SystemComponent instances
```

**Never hardcode cross-component references.** Use `context.event_bus` and `context.get_service()`.

---

## 2. Key Files — What Lives Where

| File / Package | Responsibility |
|---|---|
| `src/core/app_context.py` | Bootstrap, plugin loader, main `after()` loop |
| `src/core/events.py` | `EventBus` — `publish`, `subscribe`, `pipeline` |
| `src/core/plugin_base.py` | `SystemComponent` base class (`on_load`, `get_ui`, `on_unload`, `ui_order`) |
| `src/core/processor.py` | Frame processing: 16-bit extraction → calibration → raw pipeline → 8-bit colormap |
| `src/core/device_manager.py` | `ThermalDeviceManager` — cross-platform device abstraction |
| `src/core/components/renderer/` | `ThermalViewFrame` — canvas display + `HUD_DRAW` emission |
| `src/core/components/controls/base.py` | `BaseControlFrame` (`CardFrame` subclass) — styled card header + inline/stacked slider helpers |
| `src/core/components/calibration/` | Spatial calibration (`CALIBRATION_PIPELINE`, gradient & flat-field) |
| `src/gui/theme.py` | Modern light/dark-card `clam` `ttk` theme engine (Pillow 9-slice scalable elements) |
| `src/gui/icons.py` | 4× supersampled monochrome vector icons (`get_icon`, `AVAILABLE_ICONS`) |
| `src/gui/components/` | `CardFrame`, `StatusBadge`, `ScrollableFrame`, wrapped `ttk` widgets (`Checkbox`, `Button`, `Slider`, `LabelSlider`, `Combobox`, `Spinbox`, `Label`, `Frame`, `ButtonIcon`) |
| `src/core/components/overlay/` | `GradientOverlay`, `HudOverlay`, `CanvasOverlay`, `BaseOverlayControl` (base class for floating canvas widgets, e.g. `PlaybackOverlay`) |
| `src/core/components/recorder/` | Recorder: `engine.py` (writer thread), `player.py` (reader thread), `ui.py` (sidebar + transport overlay). See `docs/RECORDER.md` |
| `src/core/components/snapshot/` | Snapshot save / load (`.npz`, CSV, Excel) |
| `tools/read_trv.py` | CLI validator / exporter for `.trv` recordings |
| `tests/` | `unittest` suite: `.venv/bin/python -m unittest discover -s tests` |
| `src/utils/hud/` | **HUD Engine package** — see §4 |
| `src/utils/hud_engine.py` | Legacy re-export shim (do not delete) |
| `src/utils/functions.py` | `to_degrees_c(raw)`, `to_raw(celsius)` |
| `src/utils/constants.py` | `DEFAULT_PARAMS`, `COLORMAPS` |
| `plugins/` | External plugins auto-loaded at startup |

---

## 3. The Event Pipeline — Critical Rules

Frame processing order:

```
Camera/File → CALIBRATION_PIPELINE → RAW_FRAME_PIPELINE → Normalization/Colormap → IMAGE_PIPELINE → Canvas Render → HUD_DRAW
```

### 3.0 `CALIBRATION_PIPELINE`
- **Signature**: `def cb(self, data: np.ndarray[uint16], raw: np.ndarray[uint16]) -> np.ndarray | None`
- Fires on `uint16` data **before** `original_raw_16bit` is frozen.
- Use only for radiometric corrections that should affect temperature stats, auto-leveling, and all temperature readouts (`uncalibrated_16bit` is preserved in `raw_payload`).

### 3.1 `RAW_FRAME_PIPELINE`
- **Signature**: `def cb(self, data: np.ndarray[uint16], raw: np.ndarray[uint16]) -> np.ndarray | None`
- Fires on every camera frame **before** normalization / colormap.
- `data` may already be modified by a prior plugin; `raw` is always the original sensor output.
- Return the modified array to pass it on; return `None` for pass-through.
- **Do not mutate `raw`** — it is used downstream for temperature math.
- Auto-normalization is computed from `raw`, so pipeline modifications do not corrupt it.

### 3.2 `IMAGE_PIPELINE`
- **Signature**: `def cb(self, data: np.ndarray[uint8, BGR], raw: dict) -> np.ndarray | None`
- Fires after the 8-bit BGR heatmap is fully assembled.
- `raw` dict keys: `'8bit'` (reference copy), `'16bit'` (original sensor data), `'uncalibrated_16bit'`, `'thermal_info'`.

### 3.3 `HUD_DRAW`
- **Signature**: `def cb(self, hud_context: dict) -> None`
- Fires **after** the canvas image is moved to its final position.
- `hud_context` keys: `'canvas'` (tk.Canvas), `'bbox'` (x1,y1,x2,y2), `'raw_payload'` (same dict as `IMAGE_PIPELINE`'s `raw`), `'rendered_rgb'` (latest displayed RGB heatmap array for backdrop-blur overlays).
- **This is the only correct hook for all canvas drawing.** Never draw on the canvas from `RAW_FRAME_PIPELINE` or `IMAGE_PIPELINE`.

### 3.4 Other events

| Event | Direction | Payload |
|---|---|---|
| `FRAME_READY` | publish | `{'frame', 'width', 'height', 'stride', 'timestamp'}` (+ `'source': 'playback'`, `'frame_index'`, `'recorded_timestamp'` during recording playback) |
| `METADATA_READY` | publish | merged `thermal_info + debug_info + display params` |
| `COLORMAP_CHANGED` | publish | `int` (OpenCV colormap constant from `COLORMAPS[idx][0]`) |
| `LOG_MESSAGE` | publish | `str` |
| `CAMERA_STATE_CHANGED` | publish | `bool` (`True` on connect, `False` on disconnect) |
| `STOP_PLAYBACK_REQUEST` | publish | `None` (stops active `.trv` playback synchronously before loading a snapshot or resuming live) |
| `PLAYBACK_STOPPED` | publish | `None` (broadcast after `RecordingPlayer` stops and playback state is cleared) |
| `LOAD_SNAPSHOT_REQUEST` | publish | path (`str`) to open, or `None` for the file picker |
| `LOAD_RECORDING_REQUEST` | publish | path (`str`) of the `.trv` to play, or `None` for the file picker |
| `TOGGLE_RECORDING_REQUEST` | publish | `None` (menu/shortcut trigger to start or stop `.trv` recording) |
| `TOGGLE_PLAYBACK_PAUSE_REQUEST` | publish | `None` (`Space` shortcut trigger to play/pause active `.trv` playback) |
| `RECORDING_STATE_CHANGED` | publish | `bool` (`True` when recording starts, `False` on every stop path; syncs menu label) |
| `RESUME_LIVE_REQUEST` | publish | `None` (`Escape` shortcut trigger to clear a frozen snapshot and resume live) |
| `EXIT_CALIBRATION_MODE_REQUEST` | publish | `None` (`Escape` shortcut trigger to exit canvas calibration edit mode) |

---

## 4. The HUD Engine Package (`src/utils/hud/`)

### 4.1 Public API (always import from the package root)

```python
from src.utils.hud import HUDEngine, CoordMapper, TickEngine
from src.utils.hud import LAYER_BACKGROUND, LAYER_MAIN, LAYER_INTERACTION, LAYER_TOP
```

The legacy path `from src.utils.hud_engine import HUDEngine` still works (re-export shim) but prefer the package.

### 4.2 Layer constants

| Constant | Value | Purpose |
|---|---|---|
| `LAYER_BACKGROUND` | 0 | Background decorations |
| `LAYER_MAIN` | 100 | Normal HUD (crosshairs, labels) |
| `LAYER_INTERACTION` | 200 | User interaction feedback (selection borders) |
| `LAYER_TOP` | 300 | Always-on-top overlays |

### 4.3 Canonical HUD_DRAW plugin pattern

```python
def _on_hud_draw(self, hud_context):
    canvas  = hud_context.get('canvas')
    bbox    = hud_context.get('bbox')
    raw     = hud_context.get('raw_payload', {})
    raw_16  = raw.get('16bit')

    if not canvas or not bbox or raw_16 is None:
        return

    # Lazy-init or re-init on canvas change
    if self._hud is None or self._hud.canvas is not canvas:
        self._hud = HUDEngine(canvas)
        self._hud.finalize(self.update)   # register for resize redraws

    self._hud.clear()                             # clear all layers
    self._hud.set_sensor_mapping(bbox, raw_16.shape)
    # draw...
```

### 4.4 Selective layer clearing (interactive_canvas pattern)

When a plugin manages two independent visual layers (e.g., hover and selection), clear only the specific layer:

```python
self._hud.clear(layer=LAYER_INTERACTION)  # keeps LAYER_MAIN items intact
```

### 4.5 CoordMapper

`hud.mapper` exposes the sensor ↔ canvas transform without touching the canvas:

```python
cx, cy  = hud.mapper.sensor_to_canvas(sx, sy)    # sensor pixel → canvas
result  = hud.mapper.canvas_to_sensor(cx, cy)    # canvas → sensor pixel (None if outside)
bounds  = hud.mapper.get_pixel_bounds(sx, sy)    # (px, py, px2, py2) for a pixel's bbox
```

### 4.6 TickEngine

Use for hover effects, animations, or any draw loop that must be **independent of the frame rate** (i.e., must also work on a frozen/still frame):

```python
self._tick = TickEngine(canvas, fps=30)
self._tick.on_tick(self._redraw_hover)
self._tick.start()

# In mouse-motion handler:
self._tick.mark_dirty()

# In on_unload:
self._tick.stop()
```

**Critical**: Always call `tick.stop()` in `on_unload`. Failing to do so leaves an orphaned `canvas.after()` loop.

### 4.7 Hover item pattern (raw canvas item, NOT in HUDEngine)

The hover border in `interactive_canvas` is a **raw canvas item** managed directly, not tracked by `HUDEngine`. This avoids `hud.clear()` accidentally deleting it.

```python
# Delete old hover item
if self._hover_item_id is not None:
    canvas.delete(self._hover_item_id)
    self._hover_item_id = None

# Draw new hover item
bounds = hud.mapper.get_pixel_bounds(sx, sy)
if bounds:
    px, py, px2, py2 = bounds
    self._hover_item_id = canvas.create_rectangle(px, py, px2, py2, outline="white", fill="", width=1)
    canvas.tag_raise(self._hover_item_id)
```

---

## 5. Building Sidebar UI (`BaseControlFrame` & Styled Widgets)

### 5.1 Always use `BaseControlFrame` + `src.gui.components`
Do **not** return a raw `ttk.Frame` or raw `ttk.Checkbutton` / `tk.Button` from `get_ui()`. Subclass `BaseControlFrame` (a `CardFrame` wrapper) and use the themed widgets in `src.gui.components`:

```python
from src.core.components.controls.base import BaseControlFrame
from src.gui.components import (
    Checkbox, Button, ButtonIcon, Slider, LabelSlider,
    Combobox, Spinbox, Label, Frame, StatusBadge,
)
```

`BaseControlFrame` automatically:
- Renders inside a rounded themed card (light & dark mode aware)
- Sets `self.context` and `self.params = context.state['params']`
- Configures `self.columnconfigure(0, weight=1)`
- Provides `self.add_section_header(row, title, icon=..., divider=False)`
- Provides `self.add_label_slider(row, label_text, variable, from_, to, resolution, command, inline=True, label_width=...)`

### 5.2 Valid `icon` names (`src/gui/icons.py`)
Passing an unknown icon name raises `ValueError`. Available icons:

`device`, `palette`, `sliders`, `monitor`, `layers`, `video`, `camera`, `sparkles`, `refresh`, `folder`, `image`, `play`, `record`, `stop`, `dot`, `chevron_up`, `chevron_down`

### 5.3 Mounting & ordering (`get_ui`, `ui_order`, `enabled`)
- `get_ui(self, parent_widget, zone)` is called once per zone (`'left_sidebar'`, `'main_content'`, `'bottom_bar'`). Return your `BaseControlFrame` for `'left_sidebar'` and `None` for other zones.
- Set class attribute `ui_order = 0` (default) on `PluginClass` to control vertical sidebar placement (lower mounts higher; e.g., `calibration` uses `ui_order = 100` to sit at the bottom).
- Set class attribute `enabled = False` on `PluginClass` to disable auto-loading without deleting the plugin folder.

### 5.4 Immediate redraw on UI changes (works on frozen frames too)
Toggling a checkbox or moving a slider does **not** trigger `HUD_DRAW` when the camera is paused or showing a frozen snapshot. To make UI toggles take effect immediately:
1. Cache `_last_draw_args = (canvas, bbox, raw_16bit)` inside `_on_hud_draw`.
2. Pass `on_toggle=self.update` from `PluginClass.get_ui()` into your `BaseControlFrame`.
3. In `_draw()`, always call `hud.clear(layer=LAYER_MAIN)` **before** checking visibility so disabling the overlay removes existing items immediately.

### 5.5 Copy-Paste Starter Template (HUD Overlay + Sidebar Checkbox)

```python
import tkinter as tk
from typing import Callable, Optional

from src.core.components.controls.base import BaseControlFrame
from src.core.plugin_base import SystemComponent
from src.gui.components import Checkbox
from src.utils.hud import HUDEngine, LAYER_MAIN

PARAM_KEY = "my_plugin_visible"


class MyPluginControls(BaseControlFrame):
    def __init__(self, parent, context, on_toggle: Optional[Callable[[], None]] = None, **kwargs):
        super().__init__(parent, context=context, **kwargs)
        self._on_toggle = on_toggle
        self.params.setdefault(PARAM_KEY, True)
        self.visible_var = tk.BooleanVar(value=bool(self.params[PARAM_KEY]))

        self.add_section_header(0, "My Plugin", icon="layers")
        Checkbox(
            self,
            text="Show Overlay",
            variable=self.visible_var,
            command=self._on_toggled,
        ).grid(row=1, column=0, sticky=tk.W, pady=(2, 4), padx=0)

    def _on_toggled(self) -> None:
        self.params[PARAM_KEY] = bool(self.visible_var.get())
        if self._on_toggle is not None:
            self._on_toggle()


class PluginClass(SystemComponent):
    def __init__(self):
        super().__init__()
        self.context = None
        self.ui: Optional[MyPluginControls] = None
        self._hud: Optional[HUDEngine] = None
        self._last_draw_args = None

    def on_load(self, context):
        self.context = context
        context.state.get("params", {}).setdefault(PARAM_KEY, True)
        context.event_bus.subscribe("HUD_DRAW", self._on_hud_draw)

    def on_unload(self, context):
        context.event_bus.unsubscribe("HUD_DRAW", self._on_hud_draw)
        if self._hud is not None:
            self._hud.clear(layer=LAYER_MAIN)

    def get_ui(self, parent_widget, zone):
        if zone == "left_sidebar":
            self.ui = MyPluginControls(parent_widget, self.context, on_toggle=self.update)
            return self.ui
        return None

    def _on_hud_draw(self, hud_context: dict):
        canvas = hud_context.get("canvas")
        bbox = hud_context.get("bbox")
        raw_16bit = (hud_context.get("raw_payload") or {}).get("16bit")
        if not canvas or not bbox or raw_16bit is None:
            return
        self._last_draw_args = (canvas, bbox, raw_16bit)
        self._draw(*self._last_draw_args)

    def update(self):
        if self._last_draw_args is not None:
            self._draw(*self._last_draw_args)
        elif self._hud is not None and not self.context.state.get("params", {}).get(PARAM_KEY, True):
            self._hud.clear(layer=LAYER_MAIN)

    def _draw(self, canvas: tk.Canvas, bbox: tuple, raw_16bit) -> None:
        if self._hud is None or self._hud.canvas is not canvas:
            self._hud = HUDEngine(canvas)
            self._hud.finalize(self.update)

        self._hud.clear(layer=LAYER_MAIN)
        if not self.context.state.get("params", {}).get(PARAM_KEY, True):
            return

        self._hud.set_sensor_mapping(bbox, raw_16bit.shape)
        # Draw using self._hud.draw_sensor_* (..., layer=LAYER_MAIN)
```

---

## 6. Plugin Authoring Rules

1. **One class, one file**: `plugins/<name>/__init__.py` declares exactly one `PluginClass(SystemComponent)`.
2. **Use `on_load` for subscriptions**: subscribe inside `on_load`, not `__init__`. The canvas doesn't exist at `__init__` time.
3. **Never import from another plugin**: plugins are peers; share data only through `context.state` or events.
4. **Keep external plugins self-contained**: initialize plugin param defaults with `params.setdefault(key, default)` instead of editing `src/utils/constants.py` (`DEFAULT_PARAMS`).
5. **HUDEngine lazy init**: create `HUDEngine` on first `HUD_DRAW`, not in `__init__` or `on_load` — the canvas is not available yet.
6. **Return discipline in pipelines**: `CALIBRATION_PIPELINE`, `RAW_FRAME_PIPELINE`, and `IMAGE_PIPELINE` handlers **must** return the modified data or `None`. Never return a wrong type.
7. **Canvas pointer etiquette**: if your plugin binds mouse events on the canvas, bind with `add="+"` and check `context.state.get("canvas_interaction_owner") not in (None, "<my_plugin>")` before handling events so you don't conflict with active tools like calibration.
8. **`on_unload` cleanup**: unsubscribe event listeners, clear HUD layers, stop `TickEngine`, unbind canvas events.
9. **Guard `winfo_exists()`**: before accessing a Tkinter widget from a callback, check it still exists to avoid `TclError: invalid command name` on shutdown.

---

## 7. Tkinter Threading Model

- All Tkinter calls **must** happen on the main thread.
- `EventBus.publish()` and `EventBus.pipeline()` execute callbacks **synchronously** on the calling thread.
- `TickEngine` uses `canvas.after()` — callbacks run on the main Tkinter thread ✓.
- Do not call `canvas.*` methods from background threads or `threading.Thread` callbacks.
- From a worker thread, marshal events to the main thread: `context.post('LOG_MESSAGE', msg)`. Do not call `root.after` from a worker: it is a Tk call, and it stalls when the main thread is waiting in `join()`.
- A worker may assign `context.state['frozen_frame_data']` (single atomic dict assignment, as `RecordingPlayer` does) but must never touch widgets.
- Threads must be stopped **and joined** in `on_unload` (`stop_recording()`, `stop_playback()`).
- `EventBus` iterates over a copy of the listener list, so a callback can safely unsubscribe during dispatch.

---

## 8. Parameter State

Plugin parameters should be stored in `context.state['params']` and accessed via:

```python
params = self.context.state.get('params', {})
params.setdefault('my_param', default)
value  = params.get('my_param', default)
params['my_param'] = new_value  # set
```

`BaseControlFrame.params` is a direct reference to `context.state['params']`, so checkbox/slider callbacks can write directly to it.

---

## 9. Temperature Conversion

The TC001 raw 16-bit values encode temperature as:

```
°C = (raw / 64.0) - 273.15
raw = (°C + 273.15) * 64.0
```

Always use `src.utils.functions.to_degrees_c(raw)` and `to_raw(celsius)` — never inline the formula.

---

## 10. Testing Plugins

Always run tests with the project virtual environment (`.venv/bin/python`, or `.venv\Scripts\python.exe` on Windows), which has `PIL`, `cv2`, and `numpy` installed:

```bash
# Single test file
.venv/bin/python -m unittest tests/test_my_plugin.py -v

# Full test suite
.venv/bin/python -m unittest discover -s tests
```

Minimal unit-test harness for any plugin (no live camera or `ThermalApp` required — see `tests/test_temp_overlay.py` for a full example):

```python
import tkinter as tk
import unittest
from types import SimpleNamespace
import numpy as np

from src.core.events import EventBus
from src.gui.theme import apply_theme

# Build a lightweight context:
root = tk.Tk(); root.withdraw(); apply_theme(root)
canvas = tk.Canvas(root, width=320, height=240)
context = SimpleNamespace(event_bus=EventBus(), state={"params": {}})

# Load plugin, mount UI, emit synthetic HUD_DRAW:
plugin = PluginClass()
plugin.on_load(context)
ui = plugin.get_ui(root, "left_sidebar")
raw_16 = np.full((192, 256), 19000, dtype=np.uint16)
context.event_bus.publish("HUD_DRAW", {
    "canvas": canvas,
    "bbox": (10, 10, 266, 202),
    "raw_payload": {"16bit": raw_16},
})
```

---

## 11. Common Pitfalls

| Pitfall | Correct approach |
|---|---|
| Drawing on canvas from `RAW_FRAME_PIPELINE` | Use `HUD_DRAW` instead |
| Returning raw `ttk.Frame` / `ttk.Checkbutton` in `get_ui()` | Subclass `BaseControlFrame` and import widgets from `src.gui.components` |
| Passing an unknown icon name to `add_section_header()` | Use one of `AVAILABLE_ICONS` from `src/gui/icons.py` (see §5.2) |
| UI toggle doesn't update canvas on a frozen frame | Cache `_last_draw_args` and invoke `self.update()` from the UI callback |
| Accessing `hud._scale_x` or `hud._image_bbox` | Use `hud.mapper.scale_x`, `hud.mapper.image_bbox` |
| Creating `HUDEngine` in `on_load` | Create lazily on first `HUD_DRAW` |
| Not stopping `TickEngine` on unload | Always call `self._tick.stop()` in `on_unload` |
| Mutating `raw` in `RAW_FRAME_PIPELINE` | Only mutate `data`; `raw` is the ground truth |
| Indexing `raw_16bit[sx, sy]` | Use `raw_16bit[sy, sx]` (row first, then column) |
| Calling `hud.clear()` when using two independent layers | Use `hud.clear(layer=N)` to target only one layer |
| Binding canvas mouse events without `add="+"` | Always pass `add="+"` and respect `context.state['canvas_interaction_owner']` |
| Canvas calls from a background thread | Use `context.post(event, data)` and draw from the event's subscriber |
| Treating any `frozen_frame_data` as a snapshot | Check `frozen.get('source')` (`'playback'` for recordings, `'import'` for CSV/Excel files, absent for `.npz` snapshots) |
| Processing / recording `0x8000` frames | They are sensor calibration placeholders; skip them (the recorder does) |
| Setting `OPENCV_*` environment variables in a module | Set them at the top of `main.py`: OpenCV reads them once, when the first module imports `cv2` |
| Running tests with system `python3` (missing `PIL`/`cv2`) | Use `.venv/bin/python -m unittest discover -s tests` |

---

## 12. Adding a New Plugin — Checklist

- [ ] Create `plugins/<my_plugin>/__init__.py`
- [ ] Declare `class PluginClass(SystemComponent)` (optionally set `ui_order`)
- [ ] Implement `on_load(self, context)` — initialize param defaults (`setdefault`) and subscribe to relevant events
- [ ] If correcting radiometric values → subscribe to `CALIBRATION_PIPELINE`
- [ ] If modifying 16-bit visual data → subscribe to `RAW_FRAME_PIPELINE`
- [ ] If drawing overlays → subscribe to `HUD_DRAW`, create `HUDEngine` lazily, clear `layer=LAYER_MAIN` before drawing
- [ ] If hover/animation is needed → use `TickEngine`, stop it in `on_unload`
- [ ] If binding canvas pointer events → use `add="+"` and respect `canvas_interaction_owner`
- [ ] If adding sidebar UI → subclass `BaseControlFrame`, use `src.gui.components` widgets + valid icon name, wire toggles to `self.update()`, return it from `get_ui(parent_widget, 'left_sidebar')`
- [ ] Implement `on_unload(self, context)` — unsubscribe events, clear HUD layers, stop ticks, unbind canvas events
- [ ] If you start a background thread → stop **and join** it in `on_unload`; never touch Tk from it
- [ ] Add unit tests in `tests/test_<my_plugin>.py` and run `.venv/bin/python -m unittest discover -s tests`

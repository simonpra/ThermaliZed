# Application Context

The `AppContext` is the central brain of ThermaliZed. It serves as the single source of truth for the application's global state, coordinates the lifecycle of all plugins, and manages the main 30 FPS processing loop.

## Core Responsibilities

1.  **State Management**: Holding global parameters and real-time metadata.
2.  **Plugin Discovery**: Automatically finding and loading components from `src/core/components` and the `plugins/` directory.
3.  **Service Registry**: Providing a central lookup for global services like the `camera`.
4.  **Event Orchestration**: Hosting the central `EventBus` for decoupled communication.

---

## Key Attributes

| Attribute   | Type       | Description                                                                    |
| :---------- | :--------- | :----------------------------------------------------------------------------- |
| `event_bus` | `EventBus` | The primary hub for publishing and subscribing to system events.               |
| `state`     | `dict`     | A dictionary containing globally shared data (params, device lists, metadata). |
| `services`  | `dict`     | A registry of global singleton services (e.g., the camera manager).            |
| `plugins`   | `list`     | A list of all instantiated and active `PluginClass` objects.                   |
| `root`      | `tk.Tk`    | Reference to the main Tkinter root window.                                     |

---

## State Management (`self.state`)

The `state` dictionary is where the application stores its "now" information. Plugins can read from and modify this dictionary to influence app behavior.

### Standard State Keys

| Key                   | Type           | Purpose                                                               |
| :-------------------- | :------------- | :-------------------------------------------------------------------- |
| `'params'`                   | `dict`         | Current processing parameters (e.g., `colormap_index`, `alpha`, `gamma`).                                    |
| `'devices'`                  | `list[str]`    | List of discovered thermal camera names (populated asynchronously by `ControlDeviceFrame`).                 |
| `'camera_connected'`         | `bool`         | `True` while a camera capture session is active (toggled alongside `CAMERA_STATE_CHANGED`).                 |
| `'infos'`                    | `dict`         | Real-time frame statistics and display settings (`min_c`, `max_c`, `min_raw`, `max_raw`, `fps`, `proc_time_ms`). |
| `'frozen_frame_data'`        | `dict \| None` | If set, the app bypasses the live camera to display this data.                                               |
| `'rendered_frame'`           | `dict \| None` | Latest displayed heatmap (`{'rgb', 'bbox'}`), used by backdrop-blur overlays.                                |
| `'canvas_interaction_owner'` | `str \| None`  | Active tool currently owning canvas pointer interactions (e.g., `'calibration'`), or `None`.                 |

`frozen_frame_data` is a dict with `frame`, `width`, `height`, `stride`, `timestamp`. It is used for `.npz` snapshots (no `source` key), for imported CSV/Excel files (`source='import'`: final temperatures, so spatial calibration is skipped) and for **recording playback**, where a worker thread keeps replacing it and adds `source='playback'`, `frame_index` and `recorded_timestamp`. See [Recorder & Playback](./RECORDER.md).

> [!IMPORTANT]
> Always use `DEFAULT_PARAMS` as a reference when initializing plugin settings to ensure compatibility with core components.

---

## Service Registry

Services are global objects that provide specialized functionality. The most common service is the `camera`.

### `register_service(name, service)`

Registers a global service instance. This is typically called during system initialization.

### `get_service(name)`

Retrieves a service by its registered name.

Registered services: `camera` (`ThermalDeviceManager`) and `renderer_canvas` (the main `tk.Canvas`, registered by the renderer; used e.g. by the recorder to place its playback overlay).

**Example: Accessing the Camera Service**

```python
camera = context.get_service('camera')
latest_raw = camera.get_latest_frame()
```

---

### `post(event_name, data=None)`

Thread-safe publish. Worker threads call it instead of `event_bus.publish`; the event is delivered on the main thread at the next tick.

### Camera frames

The `camera` service exposes `status` (`'stopped'`, `'connecting'`, `'streaming'`, `'lost'`), `error` (why it was lost) and `add_frame_listener(callback)` / `remove_frame_listener(callback)`. A listener receives **every** captured frame, in the capture thread. `FRAME_READY` only carries the newest frame at each UI tick, so use a listener when no frame may be missed.

---

## The Update Loop

The `AppContext` runs a recurring loop (via `root.after`) at approximately **30 FPS**. On every tick, it performs the following sequence:

1.  **Source Check**: Determines if it should pull from a `frozen_frame_data` or the live `camera` service.
2.  **Broadcast**: Publishes the `FRAME_READY` event to the `event_bus` with the latest frame data.
3.  **Reschedule**: Schedules the next tick to maintain a steady framerate.

> [!NOTE]
> Initial device discovery does **not** run synchronously in `AppContext.__init__`; `ControlDeviceFrame` scans in a background thread when mounted so startup stays responsive.

> [!NOTE]
> On shutdown, `ThermalApp._on_closing()` calls `context.stop()` first to set `_stopped = True` and cancel the pending `after()` loop ID (`_update_loop_id`) before unloading plugins and destroying the window.

> [!NOTE]
> This loop is the primary driver of the processing pipeline. Every time `FRAME_READY` is published, it triggers the sequence of Raw, Image, and HUD pipeline hooks.

---

## Plugin Discovery & Lifecycle

The context uses Python reflection (`pkgutil` and `importlib`) to find plugins.

### Discovery Logic

- **Core Components**: Loaded from `src/core/components`.
- **External Plugins**: Loaded from the `plugins/` directory in the project root.

### Lifecycle Hooks

When a module containing a `PluginClass` is discovered, the context:

1.  **Checks `enabled`**: Skips the plugin if `PluginClass.enabled` is `False`.
2.  **Instantiates** the class.
3.  **Calls `on_load(self)`**, passing itself as the `context`.
4.  **Appends** the instance to `self.plugins`.
5.  **Calls `on_unload(self)`** immediately if `on_load` raises an exception, and again during application shutdown.

When mounting UI zones, `ThermalApp` sorts `context.plugins` by `PluginClass.ui_order` (default `0`) before calling `get_ui(parent_widget, zone)`.

---

> [!TIP]
> For more information on how to interact with the context from a plugin, see the [Plugin Guide](./PLUGIN.md).

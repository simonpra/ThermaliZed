# Event Bus

The `EventBus` is the central communication hub for ThermaliZed. It enables a decoupled architecture where core logic, plugins, and UI components can interact without direct dependencies.

## Key Concepts

The system utilizes two primary communication patterns:

1.  **Publish/Subscribe (Pub/Sub)**: A one-to-many broadcast mechanism for events like `LOG_MESSAGE` or `METADATA_READY`.
2.  **Pipeline**: A sequential processing chain where each subscriber can modify a data payload (e.g., `RAW_FRAME_PIPELINE`).

---

## API Reference

### `subscribe(event_name, callback)`

Registers a listener for a specific event.

| Argument     | Type       | Description                                   |
| :----------- | :--------- | :-------------------------------------------- |
| `event_name` | `str`      | The unique identifier for the event.          |
| `callback`   | `callable` | The function to execute when the event fires. |

> [!NOTE]
> Callbacks are stored in a simple list; they are executed in the order they were registered.

---

### `unsubscribe(event_name, callback)`

Removes a previously registered listener. Always call this during a plugin's `on_unload` phase to prevent memory leaks and "zombie" callbacks.

> [!NOTE]
> `publish` and `pipeline` iterate over a **copy** of the listener list, so a callback may unsubscribe itself or others during dispatch without causing other listeners to be skipped.

---

### `publish(event_name, data=None)`

Broadcasts a payload to all subscribers of a specific event.

| Argument     | Type  | Description                                                       |
| :----------- | :---- | :---------------------------------------------------------------- |
| `event_name` | `str` | The event to trigger.                                             |
| `data`       | `any` | Optional payload passed to the callback (e.g., a string or dict). |

**Pattern: Fire-and-Forget**
The publisher does not receive any feedback from listeners. Errors in individual callbacks are caught and logged to prevent a single listener from crashing the bus.

---

### `pipeline(event_name, data, raw=None)`

Runs a sequential, mutable processing chain. This is the heart of the thermal image processing logic.

| Argument     | Type  | Description                                          |
| :----------- | :---- | :--------------------------------------------------- |
| `event_name` | `str` | The pipeline identifier.                             |
| `data`       | `any` | The initial mutable payload (e.g., a NumPy array).   |
| `raw`        | `any` | Optional immutable reference to the original source. |

**Processing Logic**:

- Subscribers receive `(data, raw)`.
- If a subscriber returns a value that is **not None**, that value becomes the new `data` for the next subscriber in the chain.
- If a subscriber returns **None**, the current `data` is passed through unchanged.
- The method returns the final state of `data` after all subscribers have finished.

---

## Error Handling

The `EventBus` is designed for robustness:

- **Isolation**: Each callback execution is wrapped in a `try/except` block. A failure in one plugin will not stop other plugins from receiving the event.
- **Logging**: Failures are written with their traceback to the log file (`logs/thermalized.log` in the user data folder). An identical error is logged at most once every 10 seconds.

---

## Threading

Callbacks run synchronously on the **publisher's thread**. Worker threads must not publish events that touch Tkinter directly; marshal to the main thread instead:

```python
context.post('LOG_MESSAGE', "message from a thread")  # delivered at the next 30 Hz tick
```

See the threading rules in [dev/SKILLS.md](../dev/SKILLS.md).

---

## Standard usage in Plugins

```python
import numpy as np
from src.core.plugin_base import SystemComponent

class PluginClass(SystemComponent):
    def on_load(self, context):
        self.context = context
        # Passive Listening
        context.event_bus.subscribe('COLORMAP_CHANGED', self._on_cmap)

        # Sequential Processing
        context.event_bus.subscribe('RAW_FRAME_PIPELINE', self._process_raw)

    def on_unload(self, context):
        context.event_bus.unsubscribe('COLORMAP_CHANGED', self._on_cmap)
        context.event_bus.unsubscribe('RAW_FRAME_PIPELINE', self._process_raw)

    def _on_cmap(self, cmap_code: int):
        print(f"User selected OpenCV colormap code {cmap_code}")

    def _process_raw(self, data: np.ndarray, raw: np.ndarray):
        # Modify the 16-bit array while preserving uint16 dtype and bounds
        return np.clip(data.astype(np.float32) * 1.5, 0, 65535).astype(np.uint16)
```

> [!TIP]
> For a full list of standard events broadcasted by the core, see the [Plugin Guide](./PLUGIN.md).

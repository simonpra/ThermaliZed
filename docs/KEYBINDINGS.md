# Keybindings & Shortcuts

Quick reference for all keyboard shortcuts, dialog controls, and canvas mouse interactions in ThermaliZed.

---

## Global & File Menu Shortcuts

| Action | macOS | Windows / Linux | Notes |
| :--- | :--- | :--- | :--- |
| **Load Snapshot…** | `Cmd + O` | `Ctrl + O` | Opens `.npz`, `.csv`, or `.xlsx` snapshot. You can also drop the file on the thermal image |
| **Save Snapshot…** | `Cmd + S` | `Ctrl + S` | Saves current raw frame as `.npz` |
| **Save as PNG…** | `Cmd + E` | `Ctrl + E` | Exports rendered heatmap (with or without overlays) |
| **Load Recording…** | `Cmd + Shift + O` | `Ctrl + Shift + O` | Opens a `.trv` recording for playback. You can also drop the file on the thermal image |
| **Start / Stop Recording** | `Cmd + R` | `Ctrl + R` | Toggles raw `.trv` recording, or a timelapse if **Timelapse** is ticked in the panel (menu label updates dynamically) |
| **Quit / Exit** | `Cmd + Q` | `Alt + F4` | Stops capture loop, unloads plugins, and closes cleanly |

---

## Playback & View Shortcuts

| Key | Action | Notes |
| :--- | :--- | :--- |
| **`Space`** | Play / Pause `.trv` playback | Active only during recording playback. Automatically ignored while typing in an input widget (`Entry`, `Spinbox`, `Combobox`, `Text`). |
| **`Escape`** | Context-aware cancel / resume | Priority order: (1) exits **Calibrate on Canvas** mode if active (keeps any frozen snapshot loaded); (2) stops `.trv` playback or resumes live feed from a frozen snapshot. No-op when already live. |

---

## Dialogs & Sidebar Controls

| Key / Input | Where | Action |
| :--- | :--- | :--- |
| **`Escape`** | About dialog | Closes the dialog |
| **`Enter` / `KP_Enter`** | Numeric Spinboxes | Applies the entered slider value |
| **Mouse wheel / Touchpad scroll** | Left sidebar | Scrolls plugin cards vertically |

---

## Canvas Mouse Interactions

| Input | Action | Notes |
| :--- | :--- | :--- |
| **Move cursor** | Pixel hover readout | Snaps a highlight border to the sensor pixel under the cursor (`interactive_canvas`) |
| **Left-click** | Pin pixel temperature | Replaces pinned pixel with the clicked sensor coordinate and °C label |
| **`Shift` + Left-click** | Multi-pin pixel temperature | Adds an extra pinned pixel without clearing existing pins |
| **Right-click** | Clear pinned pixels | Removes all pinned pixel selections |
| **Drag A / B handles** | Gradient calibration mode | Moves gradient endpoints (click elsewhere inside the image to drag a new **A → B** vector); press `Escape` or click **Done Calibrating** to exit |

<img src="assets/screenshots/pinned-pixels.png" width="600" alt="Four pinned pixels, each with its temperature">

*Several pixels pinned with `Shift` + left-click.*

---

## Related Documentation

- [Recording & Playback](RECORDER.md) — `.trv` format and playback transport overlay
- [Spatial Calibration](CALIBRATION.md) — Gradient and Flat-Field workflows
- [Event Bus & Pipelines](events.md) — Decoupled request events triggered by menu shortcuts

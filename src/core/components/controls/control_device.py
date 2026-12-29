import threading
import tkinter as tk
from src.core.components.controls.base import BaseControlFrame
from src.gui.components import Label, Button, Combobox, Frame, StatusBadge


STATUS_POLL_MS = 200


class ControlDeviceFrame(BaseControlFrame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)

        self.status_var = tk.StringVar(value="Not Connected")
        self._scan_in_progress = False
        self._scan_gen = 0
        self._scan_thread = None
        self._pending_scan_result = None
        self._scan_poll_id = None
        self._status_poll_id = None

        row = 0
        self.add_section_header(
            row,
            "Device Status",
            icon="device",
            right_widget=lambda h: self._make_badge(h),
            expanded=True,
        )
        row += 1

        Label(self, text="Input Device:", style="Card.TLabel").grid(
            row=row, column=0, sticky=tk.W, pady=(2, 4)
        )
        row += 1

        input_row = Frame(self, style="CardInner.TFrame")
        input_row.grid(row=row, column=0, sticky=tk.EW)
        input_row.columnconfigure(0, weight=1)
        input_row.columnconfigure(1, weight=0)

        self.device_var = tk.StringVar()
        self.device_combo = Combobox(input_row, textvariable=self.device_var, state="readonly")
        self.device_combo.grid(row=0, column=0, sticky=tk.EW)

        self.refresh_btn = Button(
            input_row,
            variant="icon",
            icon="refresh",
            icon_size=14,
            command=self._on_refresh,
        )
        self.refresh_btn.grid(row=0, column=1, sticky=tk.E, padx=(6, 0))
        row += 1

        self.connect_btn = Button(self, text="Connect", variant="primary", command=self._on_connect)
        self.connect_btn.grid(row=row, column=0, sticky=tk.EW, pady=(8, 0))

        # Initial async scan for devices
        self._on_refresh()

        # Add to parent
        self.parent.add_control_frame(self)

    def _make_badge(self, header):
        self.status_badge = StatusBadge(header, text="Not Connected", variant="neutral")
        return self.status_badge

    def _on_refresh(self):
        if self._scan_in_progress or self.context.state.get('camera_connected', False):
            return

        camera = self.context.get_service('camera')
        if camera is None:
            self._scan_gen += 1
            self._apply_scan_results(self._scan_gen, [], None)
            return

        self._scan_in_progress = True
        self._scan_gen += 1
        scan_gen = self._scan_gen
        self._pending_scan_result = None

        self.refresh_btn.config(state="disabled")
        self.connect_btn.config(state="disabled")
        self.device_combo.config(values=["Scanning..."], state="disabled")
        self.device_var.set("Scanning...")
        self.status_var.set("Scanning...")
        self.status_badge.set_status("Scanning...", variant="neutral")

        self._scan_thread = threading.Thread(
            target=self._scan_devices_worker,
            args=(camera, scan_gen),
            daemon=True,
        )
        self._scan_thread.start()
        self._scan_poll_id = self.after(20, self._poll_scan_result)

    def _scan_devices_worker(self, camera, scan_gen):
        devices = None
        error = None
        try:
            devices = camera.get_device_names()
        except Exception as e:
            error = e

        self._pending_scan_result = (scan_gen, devices, error)

    def _poll_scan_result(self):
        self._scan_poll_id = None
        if not self.winfo_exists():
            return

        result = self._pending_scan_result
        if result is None:
            self._scan_poll_id = self.after(20, self._poll_scan_result)
            return

        self._pending_scan_result = None
        self._apply_scan_results(*result)

    def destroy(self):
        for name in ('_scan_poll_id', '_status_poll_id'):
            self._cancel_after(name)
        super().destroy()

    def _cancel_after(self, name):
        after_id = getattr(self, name)
        if after_id is not None:
            try:
                self.after_cancel(after_id)
            except (RuntimeError, tk.TclError):
                pass
            setattr(self, name, None)

    def _apply_scan_results(self, scan_gen, devices, error):
        if scan_gen != self._scan_gen:
            return

        self._scan_in_progress = False
        if not self.winfo_exists():
            return

        is_connected = bool(self.context.state.get('camera_connected', False))
        if not is_connected:
            self.refresh_btn.config(state="normal")
            self.status_var.set("Not Connected")
            self.status_badge.set_status("Not Connected", variant="neutral")

        if error is not None:
            self.device_combo.config(values=["No devices found"])
            if not is_connected:
                self.device_combo.config(state="readonly")
            self.device_var.set("No devices found")
            self.connect_btn.config(state="disabled")
            self.context.event_bus.publish('LOG_MESSAGE', f"Error refreshing devices: {error}")
            return

        devices = devices or []
        self.context.state['devices'] = devices
        if devices:
            # Backend MacOS returns AVF objects; Linux/Windows OpenCV returns strings.
            # Normalize them to strings.
            display_names = [
                str(d.localizedName()) if hasattr(d, 'localizedName') else str(d)
                for d in devices
            ]
            self.device_combo.config(values=display_names)
            if not is_connected:
                self.device_combo.config(state="readonly")
            self.device_var.set(display_names[0])
            self.connect_btn.config(state="disabled" if is_connected else "normal")
            self.context.event_bus.publish('LOG_MESSAGE', f"Found {len(display_names)} device(s)")
            if not is_connected and getattr(self.context.get_service('camera'), 'is_simulated', False):
                self._on_connect()
        else:
            self.device_combo.config(values=["No devices found"])
            if not is_connected:
                self.device_combo.config(state="readonly")
            self.device_var.set("No devices found")
            self.connect_btn.config(state="disabled")
            self.context.event_bus.publish('LOG_MESSAGE', "No Device Found")

    def _on_connect(self):
        idx = self.device_combo.current()
        if idx >= 0:
            try:
                camera = self.context.get_service('camera')
                if camera:
                    camera.start(idx)
                    self.context.state['camera_connected'] = True
                    self.refresh_btn.config(state="disabled")
                    self._show_status(getattr(camera, 'status', 'streaming'))
                    self.connect_btn.configure(text="Disconnect", variant="danger", command=self._on_disconnect)
                    self.device_combo.configure(state="disabled")
                    self.context.event_bus.publish('CAMERA_STATE_CHANGED', True)
                    self.context.event_bus.publish('LOG_MESSAGE', f"Connecting to camera index {idx}")
                    self._status_poll_id = self.after(STATUS_POLL_MS, self._poll_status)
                else:
                    self.status_var.set("Camera Service Not Found")
                    self.status_badge.set_status("Error", variant="error")
            except Exception as e:
                self.status_var.set(f"Error: {e}")
                self.status_badge.set_status("Error", variant="error")
                self.context.event_bus.publish('LOG_MESSAGE', f"Error connecting: {e}")

    def _show_status(self, status):
        text, variant = ("Connected", "success") if status == 'streaming' else ("Connecting...", "neutral")
        if self.status_var.get() != text:
            self.status_var.set(text)
            self.status_badge.set_status(text, variant=variant)

    def _poll_status(self):
        """Follow the capture session, and disconnect when the camera is lost."""
        self._status_poll_id = None
        if not self.winfo_exists() or not self.context.state.get('camera_connected', False):
            return
        camera = self.context.get_service('camera')
        status = getattr(camera, 'status', 'streaming')
        if status in ('lost', 'stopped'):
            reason = getattr(camera, 'error', None) or "Capture stopped"
            self._on_disconnect()
            self.status_var.set("Camera lost")
            self.status_badge.set_status("Camera lost", variant="error")
            self.context.event_bus.publish('LOG_MESSAGE', f"Camera lost: {reason}")
            return
        self._show_status(status)
        self._status_poll_id = self.after(STATUS_POLL_MS, self._poll_status)

    def _on_disconnect(self):
        self._cancel_after('_status_poll_id')
        try:
            camera = self.context.get_service('camera')
            if camera:
                camera.stop()
                self.context.state['camera_connected'] = False
                self.refresh_btn.config(state="normal")
                self.status_var.set("Not Connected")
                self.status_badge.set_status("Not Connected", variant="neutral")
                self.connect_btn.configure(text="Connect", variant="primary", command=self._on_connect)
                self.device_combo.configure(state="readonly")
                self.context.event_bus.publish('CAMERA_STATE_CHANGED', False)
                self.context.event_bus.publish('LOG_MESSAGE', "Camera disconnected")
        except Exception as e:
            self.status_var.set(f"Error: {e}")
            self.status_badge.set_status("Error", variant="error")
            self.context.event_bus.publish('LOG_MESSAGE', f"Error disconnecting: {e}")

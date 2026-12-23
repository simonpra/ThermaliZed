"""Unified cross-platform scrollable frame with reliable mouse-wheel routing."""

from __future__ import annotations

import sys
import tkinter as tk
from typing import Optional

from src.gui.components.frame import Frame
from src.gui.components.scrollbar import Scrollbar
from src.gui.theme import PADDING, SIDEBAR_PALETTE

_SCROLL_WHEEL_TAG = "ThermaliZedScrollWheel"


def _is_descendant(widget: Optional[tk.Misc], ancestor: tk.Misc) -> bool:
    cur = widget
    while cur is not None:
        if cur is ancestor:
            return True
        cur = getattr(cur, "master", None)
    return False


def _find_scrollable_ancestor(root: tk.Misc, widget: Optional[tk.Misc]) -> Optional["ScrollableFrame"]:
    frames: list[ScrollableFrame] = getattr(root, "_scrollable_frames", [])
    if not frames:
        return None
    cur = widget
    while cur is not None:
        if isinstance(cur, ScrollableFrame) and cur in frames:
            return cur
        cur = getattr(cur, "master", None)
    return None


def _dispatch_root_mousewheel(root: tk.Misc, event: tk.Event, touchpad: bool = False) -> Optional[str]:
    frames: list[ScrollableFrame] = getattr(root, "_scrollable_frames", [])
    if not frames:
        return None

    # Resolve the widget under the pointer. On macOS the event may be delivered
    # to the focused widget (or a str path) rather than the hovered one, so the
    # pointer position is authoritative.
    target = None
    try:
        x_root = getattr(event, "x_root", None)
        y_root = getattr(event, "y_root", None)
        if x_root is None or y_root is None or not isinstance(x_root, int):
            x_root, y_root = root.winfo_pointerxy()
        target = root.winfo_containing(x_root, y_root)
    except (tk.TclError, KeyError):
        target = None
    if target is None or isinstance(target, str):
        target = getattr(event, "widget", None)
    if isinstance(target, str):
        try:
            target = root.nametowidget(target)
        except (KeyError, tk.TclError):
            target = None
    sf = _find_scrollable_ancestor(root, target)
    if sf is None:
        return None
    if touchpad:
        return sf.handle_touchpad(event)
    return sf.handle_mousewheel(event)


def _register_scroll_widget(root: tk.Misc, widget: tk.Misc) -> None:
    if _find_scrollable_ancestor(root, widget) is None:
        return

    tags = widget.bindtags()
    if _SCROLL_WHEEL_TAG not in tags:
        widget.bindtags((_SCROLL_WHEEL_TAG, *tags))


def _register_scroll_widget_tree(root: tk.Misc, widget: tk.Misc) -> None:
    _register_scroll_widget(root, widget)
    for child in widget.winfo_children():
        _register_scroll_widget_tree(root, child)


def _install_root_dispatcher(root: tk.Misc) -> None:
    if getattr(root, "_scrollable_dispatcher_installed", False):
        return
    setattr(root, "_scrollable_dispatcher_installed", True)

    def _handler(event: tk.Event):
        return _dispatch_root_mousewheel(root, event)

    def _on_widget_map(event: tk.Event) -> None:
        widget = getattr(event, "widget", None)
        if widget is not None:
            _register_scroll_widget(root, widget)

    def _touchpad_handler(event: tk.Event):
        return _dispatch_root_mousewheel(root, event, touchpad=True)

    for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        root.bind_class(_SCROLL_WHEEL_TAG, seq, _handler, add="+")
        root.bind_all(seq, _handler, add="+")
    # Tk 9 reports touchpad scrolling as <TouchpadScroll> instead of <MouseWheel>.
    try:
        root.bind_class(_SCROLL_WHEEL_TAG, "<TouchpadScroll>", _touchpad_handler, add="+")
        root.bind_all("<TouchpadScroll>", _touchpad_handler, add="+")
    except tk.TclError:
        pass
    root.bind_all("<Map>", _on_widget_map, add="+")

    # Prevent unfocused Combobox / Spinbox inside a ScrollableFrame from mutating
    # their value on mouse-wheel; forward the scroll event to the sidebar instead.
    for cls_name in ("TCombobox", "TSpinbox"):
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            def _guard(event: tk.Event, _root=root):
                return _dispatch_root_mousewheel(_root, event)

            root.bind_class(cls_name, seq, _guard)


class ScrollableFrame(Frame):
    """A modern Tkinter scrollable frame with slim auto-hiding scrollbar.

    Items should be packed into ``self.scrollable_content``.
    """

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("style", "Sidebar.TFrame")
        super().__init__(parent, **kwargs)

        self._wheel_accum: float = 0.0
        self._scrollbar_visible: bool = False

        bg = SIDEBAR_PALETTE["SIDEBAR_BG"]
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self.canvas = tk.Canvas(
            self,
            bg=bg,
            borderwidth=0,
            highlightthickness=0,
            yscrollincrement=16,
        )
        self.scrollbar = Scrollbar(
            self,
            orient=tk.VERTICAL,
            command=self.canvas.yview,
            style="Sidebar.Vertical.TScrollbar",
        )

        # Inner content frame with clean outer breathing room around cards
        self.scrollable_content = Frame(
            self.canvas,
            style="Sidebar.TFrame",
            padding=PADDING["sidebar_content"],
        )
        self.window_id = self.canvas.create_window(
            (0, 0),
            window=self.scrollable_content,
            anchor="nw",
        )

        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky=tk.NSEW)
        self.scrollbar.grid(row=0, column=1, sticky=tk.NS, padx=(0, 2), pady=6)
        self._scrollbar_visible = True

        self.scrollable_content.bind("<Configure>", self._on_content_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        self._root_win = self.winfo_toplevel()
        _install_root_dispatcher(self._root_win)
        frames = getattr(self._root_win, "_scrollable_frames", None)
        if frames is None:
            frames = []
            setattr(self._root_win, "_scrollable_frames", frames)
        frames.append(self)
        _register_scroll_widget_tree(self._root_win, self)

        self.bind("<Destroy>", self._on_destroy, add="+")

    def _on_destroy(self, event: tk.Event) -> None:
        if event.widget is not self:
            return
        frames = getattr(self._root_win, "_scrollable_frames", None)
        if frames and self in frames:
            frames.remove(self)

    def _on_content_configure(self, _event: tk.Event) -> None:
        self._update_scroll_state()

    def _on_canvas_configure(self, event: tk.Event) -> None:
        self.canvas.itemconfig(self.window_id, width=max(1, event.width))
        self._update_scroll_state()

    def _update_scroll_state(self) -> None:
        if not self.canvas.winfo_exists():
            return
        bbox = self.canvas.bbox("all")
        if not bbox:
            return
        self.canvas.configure(scrollregion=bbox)

        content_h = bbox[3] - bbox[1]
        view_h = self.canvas.winfo_height()
        if view_h <= 1:
            return

        needs_scroll = content_h > view_h
        if needs_scroll and not self._scrollbar_visible:
            self.scrollbar.grid()
            self._scrollbar_visible = True
            self.canvas.itemconfig(self.window_id, width=max(1, self.canvas.winfo_width()))
        elif not needs_scroll and self._scrollbar_visible:
            self.scrollbar.grid_remove()
            self._scrollbar_visible = False
            self.canvas.yview_moveto(0.0)
            self.canvas.itemconfig(self.window_id, width=max(1, self.canvas.winfo_width()))

    def _has_overflow(self) -> bool:
        bbox = self.canvas.bbox("all")
        if not bbox:
            return False
        content_h = bbox[3] - bbox[1]
        view_h = self.canvas.winfo_height()
        return content_h > view_h

    def handle_touchpad(self, event: tk.Event) -> str:
        """Handle Tk 9 <TouchpadScroll>: %D packs signed 16-bit dx (high) / dy (low)."""
        if not self.canvas.winfo_exists():
            return "break"
        if not self._has_overflow():
            self.canvas.yview_moveto(0.0)
            return "break"
        packed = int(getattr(event, "delta", 0) or 0)
        dy = packed & 0xFFFF
        if dy >= 0x8000:
            dy -= 0x10000
        if dy:
            bbox = self.canvas.bbox("all")
            total = max(1, bbox[3] - bbox[1])
            top, _bottom = self.canvas.yview()
            self.canvas.yview_moveto(max(0.0, top - dy / total))
        return "break"

    def handle_mousewheel(self, event: tk.Event) -> str:
        """Scroll the canvas in response to a mouse-wheel or touchpad event."""
        if not self.canvas.winfo_exists():
            return "break"

        if not self._has_overflow():
            self.canvas.yview_moveto(0.0)
            return "break"

        num = getattr(event, "num", None)
        if num == 4:
            self.canvas.yview_scroll(-3, "units")
            return "break"
        if num == 5:
            self.canvas.yview_scroll(3, "units")
            return "break"

        delta = getattr(event, "delta", 0)
        if delta == 0:
            return "break"

        if sys.platform == "darwin":
            units = -int(delta)
            if units == 0:
                units = -1 if delta > 0 else 1
            self.canvas.yview_scroll(units, "units")
            return "break"

        # Windows / precision touchpad accumulator (120 delta -> 3 steps of 16px)
        if delta * self._wheel_accum < 0:
            self._wheel_accum = 0.0
        self._wheel_accum += float(delta)
        step_threshold = 40.0
        steps = 0
        while abs(self._wheel_accum) >= step_threshold:
            if self._wheel_accum > 0:
                self._wheel_accum -= step_threshold
                steps -= 1
            else:
                self._wheel_accum += step_threshold
                steps += 1
        if steps != 0:
            self.canvas.yview_scroll(steps, "units")
        return "break"

    def _on_mousewheel(self, event: tk.Event) -> str:
        return self.handle_mousewheel(event)

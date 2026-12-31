import logging
import sys
import tkinter as tk

from src.gui.icons import get_icon

logger = logging.getLogger(__name__)

# Custom SVG paths (Font Awesome style). Tk < 9.0 cannot load them and uses the "fallback" from
# src.gui.icons. No emoji characters: with an emoji font installed, they
# crashed Tk in the tests on Ubuntu 22.04 (Tk 8.6.12, libXft 2.3.4).
ICONS = {
    "circle-chevron": {
        "viewBox": "0 0 512 512",
        "path": "M256 512A256 256 0 1 0 256 0a256 256 0 1 0 0 512zM377 271c9.4 9.4 9.4 24.6 0 33.9s-24.6 9.4-33.9 0l-87-87-87 87c-9.4 9.4-24.6 9.4-33.9 0s-9.4-24.6 0-33.9L239 167c9.4-9.4 24.6-9.4 33.9 0L377 271z",
        "fallback": "chevron_up",
    },
    "play": {
        "viewBox": "0 0 384 512",
        "path": "M73 39c-14.8-9.1-33.4-9.4-48.5-.9S0 62.6 0 80V432c0 17.4 9.4 33.4 24.5 41.9s33.7 8.1 48.5-.9L361 297c14.3-8.7 23-24.2 23-41s-8.7-32.2-23-41L73 39z",
        "fallback": "play",
    },
    "pause": {
        "viewBox": "0 0 320 512",
        "path": "M48 64C21.5 64 0 85.5 0 112V400c0 26.5 21.5 48 48 48H80c26.5 0 48-21.5 48-48V112c0-26.5-21.5-48-48-48H48zm192 0c-26.5 0-48 21.5-48 48V400c0 26.5 21.5 48 48 48h32c26.5 0 48-21.5 48-48V112c0-26.5-21.5-48-48-48H240z",
        "fallback": "pause",
    },
    "step-forward": {
        "viewBox": "0 0 320 512",
        "path": "M52.5 440.6c-9.5 7.9-22.8 9.7-34.1 4.4S0 428.4 0 416V96C0 83.6 7.2 72.3 18.4 67s24.5-3.6 34.1 4.4l192 160L256 241V96c0-17.7 14.3-32 32-32s32 14.3 32 32V416c0 17.7-14.3 32-32 32s-32-14.3-32-32V271l-11.5 9.6-192 160z",
        "fallback": "step_forward",
    },
    "step-backward": {
        "viewBox": "0 0 320 512",
        "path": "M267.5 440.6c9.5 7.9 22.8 9.7 34.1 4.4s18.4-16.6 18.4-29V96c0-12.4-7.2-23.7-18.4-29s-24.5-3.6-34.1 4.4l-192 160L64 241V96c0-17.7-14.3-32-32-32S0 78.3 0 96V416c0 17.7 14.3 32 32 32s32-14.3 32-32V271l11.5 9.6 192 160z",
        "fallback": "step_backward",
    },
}

_svg_warning_logged = False


class ButtonIcon(tk.Label):
    """
    A custom Label acting as a button with an SVG icon.
    Uses native tk.PhotoImage SVG format (Tk 9.0+) with drawn fallbacks for Tk 8.6.
    """

    def __init__(
        self,
        parent,
        icon_name="circle-chevron",
        color="#ffffff",
        size=24,
        bg="transparent",
        rotation=0,
        command=None,
        **kwargs,
    ):
        self.icon_name = icon_name
        self.color = color
        self.size = size
        self.bg_color = None if bg == "transparent" else bg
        self.rotation = rotation
        self.command = command

        cursor = ('pointinghand' if sys.platform == 'darwin' else 'hand2') if command else ''
        lbl_kwargs = {
            'cursor': cursor,
            'borderwidth': 0,
            'highlightthickness': 0,
        }
        if self.bg_color:
            lbl_kwargs['bg'] = self.bg_color

        lbl_kwargs.update(kwargs)
        super().__init__(parent, **lbl_kwargs)

        self._image = None
        self.update_icon()

        if command:
            self.bind("<Button-1>", lambda e: self.command())

    def update_icon(self, icon_name=None, color=None, rotation=None, size=None):
        """Update the icon visuals dynamically."""
        global _svg_warning_logged

        if icon_name is not None:
            self.icon_name = icon_name
        if color is not None:
            self.color = color
        if rotation is not None:
            self.rotation = rotation
        if size is not None:
            self.size = size

        icon_data = ICONS.get(self.icon_name)
        if not icon_data:
            return

        viewbox = icon_data["viewBox"]
        path = icon_data["path"]

        vb_parts = [int(x) for x in viewbox.split()]
        cx, cy = vb_parts[2] // 2, vb_parts[3] // 2

        svg_xml = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{self.size}" height="{self.size}" viewBox="{viewbox}">
            <g transform="rotate({self.rotation} {cx} {cy})">
                <path fill="{self.color}" d="{path}"/>
            </g>
        </svg>'''

        try:
            self._image = tk.PhotoImage(data=svg_xml.encode('utf-8'), format="svg")
            self.config(image=self._image, text="")
        except tk.TclError as e:
            self._image = get_icon(self, icon_data["fallback"], size=self.size, color=self.color)
            self.config(image=self._image, text="")
            if not _svg_warning_logged:
                _svg_warning_logged = True
                logger.warning("SVG load failed, using drawn icons on Tk %s: %s", tk.TkVersion, e)

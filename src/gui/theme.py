"""Adaptive light/dark ttk theme engine using Pillow 9-slice scalable elements."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk
from typing import Optional, TypedDict, cast, overload
import os
import subprocess

from PIL import Image, ImageColor, ImageDraw, ImageTk

SIDEBAR_WIDTH = 350

# Single density knob for all sidebar & widget paddings:
#   "lg" -> 1.0x (original baseline)
#   "md" -> 0.5x (half of lg)
#   "sm" -> 0.25x (half of md)
PADDING_SIZE: str = "md"

PADDING_SCALES: dict[str, float] = {
    "sm": 0.25,
    "md": 0.5,
    "lg": 1.0,
}

class PaddingSpec(TypedDict):
    sidebar_content: tuple[int, int, int, int]
    sidebar_card_gap: tuple[int, int]
    card: tuple[int, int]
    card_header: tuple[int, int]
    card_header_right: tuple[int, int]
    card_header_divider: tuple[int, int]
    card_divider: tuple[int, int]
    row_y: int
    row_label_x: tuple[int, int]
    slider_gap: tuple[int, int]
    badge: tuple[int, int]
    btn_primary: tuple[int, int]
    btn_secondary: tuple[int, int]
    btn_icon: tuple[int, int]
    checkbutton: tuple[int, int]
    checkbutton_indicator: tuple[int, int, int, int]
    combobox: tuple[int, int, int, int]
    combobox_arrow: tuple[int, int, int, int]
    spinbox: tuple[int, int, int, int]
    spinbox_up: tuple[int, int, int, int]
    spinbox_down: tuple[int, int, int, int]


BASE_PADDING: PaddingSpec = {
    "sidebar_content": (10, 10, 6, 10),
    "sidebar_card_gap": (0, 12),
    "card": (12, 10),
    "card_header": (0, 6),
    "card_header_right": (8, 0),
    "card_header_divider": (6, 0),
    "card_divider": (6, 8),
    "row_y": 3,
    "row_label_x": (0, 6),
    "slider_gap": (0, 8),
    "badge": (8, 2),
    "btn_primary": (12, 5),
    "btn_secondary": (10, 4),
    "btn_icon": (6, 3),
    "checkbutton": (0, 2),
    "checkbutton_indicator": (0, 0, 7, 0),
    "combobox": (8, 3, 2, 3),
    "combobox_arrow": (0, 0, 4, 0),
    "spinbox": (5, 2, 1, 2),
    "spinbox_up": (0, 2, 2, 0),
    "spinbox_down": (0, 0, 2, 2),
}


@overload
def pad(value: int, *, size: Optional[str] = None) -> int: ...


@overload
def pad(value: tuple[int, int], *, size: Optional[str] = None) -> tuple[int, int]: ...


@overload
def pad(value: tuple[int, int, int, int], *, size: Optional[str] = None) -> tuple[int, int, int, int]: ...


@overload
def pad(value: tuple[int, ...], *, size: Optional[str] = None) -> tuple[int, ...]: ...


def pad(value: int | tuple[int, ...], *, size: Optional[str] = None) -> int | tuple[int, ...]:
    """Scale a baseline (``lg``) padding int or tuple by the active ``PADDING_SIZE``."""
    active = PADDING_SIZE if size is None else size
    if active not in PADDING_SCALES:
        raise ValueError(f"Unknown padding size {active!r}; expected one of {tuple(PADDING_SCALES)}")
    scale = PADDING_SCALES[active]
    if isinstance(value, tuple):
        return tuple(round(v * scale) for v in value)
    return round(value * scale)


def _build_padding(size: str) -> PaddingSpec:
    return cast(
        PaddingSpec,
        {k: pad(cast(int | tuple[int, ...], v), size=size) for k, v in BASE_PADDING.items()},
    )


PADDING: PaddingSpec = _build_padding(PADDING_SIZE)


def set_padding_size(size: str) -> str:
    """Activate a padding density (``'sm'``, ``'md'``, or ``'lg'``) and refresh ``PADDING``."""
    global PADDING_SIZE
    if size not in PADDING_SCALES:
        raise ValueError(f"Unknown padding size {size!r}; expected one of {tuple(PADDING_SCALES)}")
    PADDING_SIZE = size
    PADDING.clear()
    PADDING.update(_build_padding(size))
    return PADDING_SIZE

LIGHT_PALETTE: dict[str, str] = {
    "SIDEBAR_BG": "#EEF1F6",
    "CARD_BG": "#F8FAFC",
    "CARD_BORDER": "#D3DBE6",
    "DIVIDER": "#E2E8F0",
    "TEXT_PRIMARY": "#0F172A",
    "TEXT_BODY": "#1E293B",
    "TEXT_MUTED": "#64748B",
    "TEXT_DISABLED": "#94A3B8",
    "ACCENT": "#0052FF",
    "ACCENT_HOVER": "#0043D1",
    "ACCENT_PRESSED": "#0035A8",
    "ACCENT_DISABLED": "#8CB4FF",
    "DANGER": "#DC2626",
    "DANGER_HOVER": "#B91C1C",
    "DANGER_PRESSED": "#991B1B",
    "BTN_BG": "#FFFFFF",
    "BTN_HOVER": "#F1F5F9",
    "BTN_PRESSED": "#E2E8F0",
    "BTN_BORDER": "#CBD5E1",
    "BTN_DISABLED_BG": "#EFF2F7",
    "BTN_DISABLED_BORDER": "#DCE2EA",
    "INPUT_BG": "#FFFFFF",
    "INPUT_BORDER": "#CBD5E1",
    "INPUT_FOCUS_BORDER": "#0052FF",
    "SLIDER_TRACK": "#D5DCE6",
    "BADGE_NEUTRAL_BG": "#E6EBF2",
    "BADGE_NEUTRAL_DOT": "#64748B",
    "BADGE_NEUTRAL_FG": "#1E293B",
    "BADGE_OK_BG": "#DCFCE7",
    "BADGE_OK_DOT": "#16A34A",
    "BADGE_OK_FG": "#166534",
    "BADGE_ERR_BG": "#FEE2E2",
    "BADGE_ERR_DOT": "#DC2626",
    "BADGE_ERR_FG": "#991B1B",
    "SCROLL_THUMB": "#C4CDD9",
    "SCROLL_THUMB_HOVER": "#94A3B8",
    "CONSOLE_BG": "#F8FAFC",
    "CONSOLE_TEXT_BG": "#FFFFFF",
    "CONSOLE_BORDER": "#D3DBE6",
    "SELECTION_BG": "#DBEAFE",
    "CONSOLE_STATUS_FG": "#334155",
}

DARK_PALETTE: dict[str, str] = {
    "SIDEBAR_BG": "#111827",
    "CARD_BG": "#1F2937",
    "CARD_BORDER": "#374151",
    "DIVIDER": "#374151",
    "TEXT_PRIMARY": "#F9FAFB",
    "TEXT_BODY": "#E5E7EB",
    "TEXT_MUTED": "#9CA3AF",
    "TEXT_DISABLED": "#6B7280",
    "ACCENT": "#60A5FA",
    "ACCENT_HOVER": "#93C5FD",
    "ACCENT_PRESSED": "#3B82F6",
    "ACCENT_DISABLED": "#334155",
    "DANGER": "#EF4444",
    "DANGER_HOVER": "#F87171",
    "DANGER_PRESSED": "#DC2626",
    "BTN_BG": "#374151",
    "BTN_HOVER": "#4B5563",
    "BTN_PRESSED": "#1F2937",
    "BTN_BORDER": "#4B5563",
    "BTN_DISABLED_BG": "#272F3D",
    "BTN_DISABLED_BORDER": "#374151",
    "INPUT_BG": "#111827",
    "INPUT_BORDER": "#4B5563",
    "INPUT_FOCUS_BORDER": "#60A5FA",
    "SLIDER_TRACK": "#4B5563",
    "BADGE_NEUTRAL_BG": "#374151",
    "BADGE_NEUTRAL_DOT": "#9CA3AF",
    "BADGE_NEUTRAL_FG": "#E5E7EB",
    "BADGE_OK_BG": "#14532D",
    "BADGE_OK_DOT": "#4ADE80",
    "BADGE_OK_FG": "#BBF7D0",
    "BADGE_ERR_BG": "#7F1D1D",
    "BADGE_ERR_DOT": "#F87171",
    "BADGE_ERR_FG": "#FECACA",
    "SCROLL_THUMB": "#6B7280",
    "SCROLL_THUMB_HOVER": "#9CA3AF",
    "CONSOLE_BG": "#111827",
    "CONSOLE_TEXT_BG": "#0B1120",
    "CONSOLE_BORDER": "#374151",
    "SELECTION_BG": "#1E3A8A",
    "CONSOLE_STATUS_FG": "#CBD5E1",
}

SIDEBAR_PALETTE: dict[str, str] = dict(LIGHT_PALETTE)


def detect_system_theme() -> str:
    """Return ``"dark"`` or ``"light"`` for the current OS appearance."""
    if sys.platform == "darwin":
        try:
            result = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True,
                text=True,
                timeout=1,
                check=False,
            )
            if result.returncode == 0:
                return "dark" if result.stdout.strip().lower() == "dark" else "light"
        except (OSError, subprocess.SubprocessError):
            pass
        return "light"

    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if value else "dark"
        except (ImportError, OSError):
            pass
        return "light"

    for key in ("GTK_THEME", "QT_STYLE_OVERRIDE"):
        value = os.environ.get(key, "")
        if "dark" in value.lower():
            return "dark"
        if "light" in value.lower():
            return "light"

    color_scheme = os.environ.get("COLOR_SCHEME", "")
    if color_scheme.lower() in ("dark", "prefer-dark"):
        return "dark"
    if color_scheme.lower() in ("light", "prefer-light"):
        return "light"

    try:
        result = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True,
            text=True,
            timeout=1,
            check=False,
        )
        if result.returncode == 0:
            value = result.stdout.strip().strip("'\"").lower()
            if "dark" in value:
                return "dark"
            if "light" in value:
                return "light"
    except (OSError, subprocess.SubprocessError):
        pass
    return "light"


def set_theme_palette(mode: str) -> dict[str, str]:
    """Activate a palette and return it."""
    palette = DARK_PALETTE if mode == "dark" else LIGHT_PALETTE
    SIDEBAR_PALETTE.clear()
    SIDEBAR_PALETTE.update(palette)
    return SIDEBAR_PALETTE

def get_font_family() -> str:
    if sys.platform == "win32":
        return "Segoe UI"
    if sys.platform == "darwin":
        return "Helvetica Neue"
    return "DejaVu Sans"


def get_mono_font_family() -> str:
    if sys.platform == "win32":
        return "Consolas"
    if sys.platform == "darwin":
        return "Menlo"
    return "DejaVu Sans Mono"


_FONT_FAMILY = get_font_family()
_MONO_FAMILY = get_mono_font_family()
_BODY_SIZE = 11 if sys.platform == "darwin" else 9
_TITLE_SIZE = 12 if sys.platform == "darwin" else 10
_BADGE_SIZE = 10 if sys.platform == "darwin" else 8

FONTS: dict[str, tuple] = {
    "card_title": (_FONT_FAMILY, _TITLE_SIZE, "normal"),
    "label": (_FONT_FAMILY, _BODY_SIZE),
    "label_bold": (_FONT_FAMILY, _BODY_SIZE, "bold"),
    "button": (_FONT_FAMILY, _BODY_SIZE, "bold"),
    "muted": (_FONT_FAMILY, _BODY_SIZE),
    "badge": (_FONT_FAMILY, _BADGE_SIZE, "bold"),
    "mono": (_MONO_FAMILY, _BODY_SIZE),
}

_SUPERSAMPLE = 4
_UNSET = object()


def _rgb(hex_color: str) -> tuple[int, int, int, int]:
    r, g, b = ImageColor.getrgb(hex_color)
    return (r, g, b, 255)


def _keep_image(root: tk.Misc, img: Image.Image) -> ImageTk.PhotoImage:
    photo = ImageTk.PhotoImage(img, master=root)
    refs = getattr(root, "_thermalized_theme_images", None)
    if refs is None:
        refs = []
        setattr(root, "_thermalized_theme_images", refs)
    refs.append(photo)
    return photo


def _make_rounded_rect_img(
    root: tk.Misc,
    w: int,
    h: int,
    radius: float,
    fill: str,
    outline: Optional[str] = None,
    outer_bg: Optional[str] = None,
    border_width: int = 1,
) -> ImageTk.PhotoImage:
    if outer_bg is None:
        outer_bg = SIDEBAR_PALETTE["CARD_BG"]
    s = _SUPERSAMPLE
    sw, sh = w * s, h * s
    img = Image.new("RGBA", (sw, sh), _rgb(outer_bg))
    draw = ImageDraw.Draw(img)

    bw = border_width * s if outline else 0
    pad = (bw / 2.0) if outline else 0
    # Slight inset keeps 1px strokes sharp after downsampling
    rect = [pad, pad, sw - 1 - pad, sh - 1 - pad]
    draw.rounded_rectangle(
        rect,
        radius=radius * s,
        fill=_rgb(fill),
        outline=_rgb(outline) if outline else None,
        width=max(1, int(round(bw))) if outline else 0,
    )
    out = img.resize((w, h), Image.Resampling.LANCZOS)
    return _keep_image(root, out)


def _make_checkbox_img(
    root: tk.Misc,
    size: int = 18,
    checked: bool = False,
    hover: bool = False,
    disabled: bool = False,
    right_gap: int = 7,
) -> ImageTk.PhotoImage:
    s = _SUPERSAMPLE
    sw = size * s
    total_w = (size + right_gap) * s
    img = Image.new("RGBA", (total_w, sw), _rgb(SIDEBAR_PALETTE["CARD_BG"]))
    draw = ImageDraw.Draw(img)

    if checked:
        if disabled:
            fill = SIDEBAR_PALETTE["ACCENT_DISABLED"]
            outline = SIDEBAR_PALETTE["ACCENT_DISABLED"]
        elif hover:
            fill = SIDEBAR_PALETTE["ACCENT_HOVER"]
            outline = SIDEBAR_PALETTE["ACCENT_HOVER"]
        else:
            fill = SIDEBAR_PALETTE["ACCENT"]
            outline = SIDEBAR_PALETTE["ACCENT"]
        check_color = (255, 255, 255, 255)
    else:
        if disabled:
            fill = SIDEBAR_PALETTE["BTN_DISABLED_BG"]
            outline = SIDEBAR_PALETTE["BTN_DISABLED_BORDER"]
        elif hover:
            fill = SIDEBAR_PALETTE["BTN_HOVER"]
            outline = SIDEBAR_PALETTE["TEXT_MUTED"]
        else:
            fill = SIDEBAR_PALETTE["BTN_BG"]
            outline = SIDEBAR_PALETTE["BTN_BORDER"]
        check_color = None

    bw = max(1, round(1.3 * s))
    pad = bw / 2.0 + 0.5 * s
    draw.rounded_rectangle(
        [pad, pad, sw - 1 - pad, sw - 1 - pad],
        radius=4.5 * s,
        fill=_rgb(fill),
        outline=_rgb(outline),
        width=bw,
    )

    if check_color is not None:
        pts = [
            (sw * 0.27, sw * 0.53),
            (sw * 0.43, sw * 0.69),
            (sw * 0.74, sw * 0.34),
        ]
        draw.line(pts, fill=check_color, width=max(2, round(2.1 * s)), joint="curve")
        r = max(1, round(1.0 * s))
        for px, py in (pts[0], pts[2]):
            draw.ellipse([px - r, py - r, px + r, py + r], fill=check_color)

    out = img.resize((size + right_gap, size), Image.Resampling.LANCZOS)
    return _keep_image(root, out)


def _make_slider_trough_img(root: tk.Misc, w: int = 32, h: int = 18) -> ImageTk.PhotoImage:
    s = _SUPERSAMPLE
    sw, sh = w * s, h * s
    img = Image.new("RGBA", (sw, sh), _rgb(SIDEBAR_PALETTE["CARD_BG"]))
    draw = ImageDraw.Draw(img)
    track_h = 4 * s
    y0 = (sh - track_h) / 2.0
    draw.rounded_rectangle(
        [0, y0, sw - 1, y0 + track_h],
        radius=track_h / 2.0,
        fill=_rgb(SIDEBAR_PALETTE["SLIDER_TRACK"]),
    )
    out = img.resize((w, h), Image.Resampling.LANCZOS)
    return _keep_image(root, out)


def _make_slider_thumb_img(
    root: tk.Misc, color: str, w: int = 13, h: int = 18
) -> ImageTk.PhotoImage:
    s = _SUPERSAMPLE
    sw, sh = w * s, h * s
    # Transparent outside so pill floats cleanly over the track
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = 0.5 * s
    draw.rounded_rectangle(
        [pad, pad, sw - 1 - pad, sh - 1 - pad],
        radius=(w - 1) * s / 2.0,
        fill=_rgb(color),
    )
    out = img.resize((w, h), Image.Resampling.LANCZOS)
    return _keep_image(root, out)


def _make_arrow_img(
    root: tk.Misc,
    direction: str = "down",
    w: int = 18,
    h: int = 18,
    color: Optional[str] = _UNSET,
    bg: Optional[str] = _UNSET,
) -> ImageTk.PhotoImage:
    if color is _UNSET:
        color = SIDEBAR_PALETTE["TEXT_PRIMARY"]
    if bg is _UNSET:
        bg = SIDEBAR_PALETTE["INPUT_BG"]
    s = _SUPERSAMPLE
    sw, sh = w * s, h * s
    bg_rgba = _rgb(bg) if bg else (0, 0, 0, 0)
    img = Image.new("RGBA", (sw, sh), bg_rgba)
    draw = ImageDraw.Draw(img)

    cx, cy = sw / 2.0, sh / 2.0
    dx = min(sw, sh) * 0.24
    dy = min(sw, sh) * 0.14
    lw = max(1, round(1.8 * s))

    if direction == "down":
        pts = [(cx - dx, cy - dy), (cx, cy + dy), (cx + dx, cy - dy)]
    else:
        pts = [(cx - dx, cy + dy), (cx, cy - dy), (cx + dx, cy + dy)]

    draw.line(pts, fill=_rgb(color), width=lw, joint="curve")
    r = lw * 0.48
    for px, py in (pts[0], pts[2]):
        draw.ellipse([px - r, py - r, px + r, py + r], fill=_rgb(color))

    out = img.resize((w, h), Image.Resampling.LANCZOS)
    return _keep_image(root, out)


def _make_scroll_thumb_img(
    root: tk.Misc, color: str, w: int = 10, h: int = 24
) -> ImageTk.PhotoImage:
    s = _SUPERSAMPLE
    sw, sh = w * s, h * s
    img = Image.new("RGBA", (sw, sh), _rgb(SIDEBAR_PALETTE["SIDEBAR_BG"]))
    draw = ImageDraw.Draw(img)
    pad_x = 2.0 * s
    pad_y = 1.0 * s
    pill_w = sw - 2 * pad_x
    draw.rounded_rectangle(
        [pad_x, pad_y, sw - 1 - pad_x, sh - 1 - pad_y],
        radius=pill_w / 2.0,
        fill=_rgb(color),
    )
    out = img.resize((w, h), Image.Resampling.LANCZOS)
    return _keep_image(root, out)


def _create_element(style: ttk.Style, name: str, *args, **kwargs) -> None:
    if name not in style.element_names():
        style.element_create(name, *args, **kwargs)


def apply_theme(
    root: tk.Misc,
    mode: Optional[str] = None,
    padding_size: Optional[str] = None,
) -> str:
    """Apply the ThermaliZed ttk theme for the detected system appearance."""
    active_mode = mode if mode in ("light", "dark") else detect_system_theme()
    active_padding = set_padding_size(PADDING_SIZE if padding_size is None else padding_size)
    if (
        getattr(root, "_thermalized_theme_applied", False)
        and getattr(root, "_thermalized_theme_mode", None) == active_mode
        and getattr(root, "_thermalized_theme_padding", None) == active_padding
    ):
        return active_mode

    set_theme_palette(active_mode)
    setattr(root, "_thermalized_theme_applied", True)
    setattr(root, "_thermalized_theme_mode", active_mode)
    setattr(root, "_thermalized_theme_padding", active_padding)

    p = SIDEBAR_PALETTE
    style = ttk.Style(root)
    style.theme_use("clam")

    # Root window background matches sidebar slate for clean resizing seams
    try:
        root.configure(background=p["SIDEBAR_BG"])
    except tk.TclError:
        pass

    # Clean Combobox dropdown listbox styling
    root.option_add("*TCombobox*Listbox*Background", p["INPUT_BG"])
    root.option_add("*TCombobox*Listbox*Foreground", p["TEXT_PRIMARY"])
    root.option_add("*TCombobox*Listbox*selectBackground", p["ACCENT"])
    root.option_add("*TCombobox*Listbox*selectForeground", "#FFFFFF")
    root.option_add("*TCombobox*Listbox*Font", FONTS["label"])

    # --- Base defaults ---
    style.configure("TFrame", background=p["SIDEBAR_BG"])
    style.configure("TLabel", background=p["SIDEBAR_BG"], foreground=p["TEXT_BODY"], font=FONTS["label"])
    style.configure("TPanedwindow", background=p["SIDEBAR_BG"])
    style.configure("Sash", sashthickness=5, gripcount=0, background=p["CARD_BORDER"])

    # --- Sidebar & Card Frames ---
    style.configure("Sidebar.TFrame", background=p["SIDEBAR_BG"])
    style.configure("CardInner.TFrame", background=p["CARD_BG"])

    card_img = _make_rounded_rect_img(
        root, 36, 36, radius=10, fill=p["CARD_BG"], outline=p["CARD_BORDER"], outer_bg=p["SIDEBAR_BG"], border_width=1
    )
    _create_element(style, "Card.border", "image", card_img, border=12, padding=pad(12), sticky="nswe")
    style.layout(
        "Card.TFrame",
        [("Card.border", {"sticky": "nswe", "children": [("Frame.padding", {"sticky": "nswe"})]})],
    )
    style.configure("Card.TFrame", background=p["SIDEBAR_BG"], padding=PADDING["card"])

    # --- Labels & Separator ---
    style.configure("Card.TLabel", background=p["CARD_BG"], foreground=p["TEXT_BODY"], font=FONTS["label"])
    style.configure("CardBold.TLabel", background=p["CARD_BG"], foreground=p["TEXT_PRIMARY"], font=FONTS["label_bold"])
    style.configure("CardTitle.TLabel", background=p["CARD_BG"], foreground=p["TEXT_PRIMARY"], font=FONTS["card_title"])
    style.configure("CardMuted.TLabel", background=p["CARD_BG"], foreground=p["TEXT_MUTED"], font=FONTS["muted"])
    style.configure("Card.TSeparator", background=p["DIVIDER"])

    # --- Status Badge pill frames & labels ---
    for variant, bg_key, fg_key in (
        ("Neutral", "BADGE_NEUTRAL_BG", "BADGE_NEUTRAL_FG"),
        ("Success", "BADGE_OK_BG", "BADGE_OK_FG"),
        ("Error", "BADGE_ERR_BG", "BADGE_ERR_FG"),
    ):
        badge_img = _make_rounded_rect_img(
            root, 28, 22, radius=10, fill=p[bg_key], outline=None, outer_bg=p["CARD_BG"], border_width=0
        )
        elem_name = f"StatusBadge{variant}.border"
        _create_element(style, elem_name, "image", badge_img, border=10, padding=pad(10), sticky="nswe")
        style_name = f"StatusBadge{variant}.TFrame"
        style.layout(
            style_name,
            [(elem_name, {"sticky": "nswe", "children": [("Frame.padding", {"sticky": "nswe"})]})],
        )
        style.configure(style_name, background=p["CARD_BG"], padding=PADDING["badge"])
        style.configure(
            f"StatusBadge{variant}.TLabel",
            background=p[bg_key],
            foreground=p[fg_key],
            font=FONTS["badge"],
        )

    # --- Primary Button (Blue CTA) ---
    btn_p_norm = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["ACCENT"], outer_bg=p["CARD_BG"])
    btn_p_hov = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["ACCENT_HOVER"], outer_bg=p["CARD_BG"])
    btn_p_prs = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["ACCENT_PRESSED"], outer_bg=p["CARD_BG"])
    btn_p_dis = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["ACCENT_DISABLED"], outer_bg=p["CARD_BG"])
    _create_element(
        style,
        "Primary.Button.bg",
        "image",
        btn_p_norm,
        ("disabled", btn_p_dis),
        ("pressed", btn_p_prs),
        ("active", btn_p_hov),
        border=9,
        padding=pad(9),
        sticky="nswe",
    )
    style.layout(
        "Primary.TButton",
        [("Primary.Button.bg", {"sticky": "nswe", "children": [("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})],
    )
    style.configure(
        "Primary.TButton",
        font=FONTS["button"],
        foreground="#FFFFFF",
        background=p["ACCENT"],
        padding=PADDING["btn_primary"],
        anchor="center",
        relief="flat",
        borderwidth=0,
    )
    style.map(
        "Primary.TButton",
        foreground=[("disabled", "#FFFFFF"), ("active", "#FFFFFF"), ("pressed", "#FFFFFF")],
    )

    # --- Danger Button (Red CTA / Stop Recording) ---
    btn_d_norm = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["DANGER"], outer_bg=p["CARD_BG"])
    btn_d_hov = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["DANGER_HOVER"], outer_bg=p["CARD_BG"])
    btn_d_prs = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["DANGER_PRESSED"], outer_bg=p["CARD_BG"])
    btn_d_dis = _make_rounded_rect_img(root, 26, 26, radius=7, fill="#FCA5A5", outer_bg=p["CARD_BG"])
    _create_element(
        style,
        "Danger.Button.bg",
        "image",
        btn_d_norm,
        ("disabled", btn_d_dis),
        ("pressed", btn_d_prs),
        ("active", btn_d_hov),
        border=9,
        padding=pad(9),
        sticky="nswe",
    )
    style.layout(
        "Danger.TButton",
        [("Danger.Button.bg", {"sticky": "nswe", "children": [("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})],
    )
    style.configure(
        "Danger.TButton",
        font=FONTS["button"],
        foreground="#FFFFFF",
        background=p["DANGER"],
        padding=PADDING["btn_primary"],
        anchor="center",
        relief="flat",
        borderwidth=0,
    )
    style.map(
        "Danger.TButton",
        foreground=[("disabled", "#FFFFFF"), ("active", "#FFFFFF"), ("pressed", "#FFFFFF")],
    )

    # --- Secondary Button (White Outlined) ---
    btn_s_norm = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["BTN_BG"], outline=p["BTN_BORDER"], outer_bg=p["CARD_BG"])
    btn_s_hov = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["BTN_HOVER"], outline=p["BTN_BORDER"], outer_bg=p["CARD_BG"])
    btn_s_prs = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["BTN_PRESSED"], outline=p["BTN_BORDER"], outer_bg=p["CARD_BG"])
    btn_s_dis = _make_rounded_rect_img(root, 26, 26, radius=7, fill=p["BTN_DISABLED_BG"], outline=p["BTN_DISABLED_BORDER"], outer_bg=p["CARD_BG"])
    _create_element(
        style,
        "Secondary.Button.bg",
        "image",
        btn_s_norm,
        ("disabled", btn_s_dis),
        ("pressed", btn_s_prs),
        ("active", btn_s_hov),
        border=9,
        padding=pad(9),
        sticky="nswe",
    )
    style.layout(
        "Secondary.TButton",
        [("Secondary.Button.bg", {"sticky": "nswe", "children": [("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})],
    )
    style.configure(
        "Secondary.TButton",
        font=FONTS["button"],
        foreground=p["TEXT_PRIMARY"],
        background=p["BTN_BG"],
        padding=PADDING["btn_secondary"],
        anchor="center",
        relief="flat",
        borderwidth=0,
    )
    style.map(
        "Secondary.TButton",
        foreground=[("disabled", p["TEXT_DISABLED"]), ("active", p["TEXT_PRIMARY"]), ("pressed", p["TEXT_PRIMARY"])],
    )

    # --- Icon Button (Compact square white outlined) ---
    style.layout(
        "Icon.TButton",
        [("Secondary.Button.bg", {"sticky": "nswe", "children": [("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})],
    )
    style.configure(
        "Icon.TButton",
        font=FONTS["button"],
        foreground=p["TEXT_PRIMARY"],
        background=p["BTN_BG"],
        padding=PADDING["btn_icon"],
        anchor="center",
        relief="flat",
        borderwidth=0,
    )
    style.map(
        "Icon.TButton",
        foreground=[("disabled", p["TEXT_DISABLED"]), ("active", p["TEXT_PRIMARY"])],
    )

    # --- Checkbutton (Rounded square + blue check) ---
    cb_off = _make_checkbox_img(root, checked=False)
    cb_off_hov = _make_checkbox_img(root, checked=False, hover=True)
    cb_off_dis = _make_checkbox_img(root, checked=False, disabled=True)
    cb_on = _make_checkbox_img(root, checked=True)
    cb_on_hov = _make_checkbox_img(root, checked=True, hover=True)
    cb_on_dis = _make_checkbox_img(root, checked=True, disabled=True)
    _create_element(
        style,
        "Card.Checkbutton.indicator",
        "image",
        cb_off,
        ("selected", "disabled", cb_on_dis),
        ("selected", "active", cb_on_hov),
        ("selected", cb_on),
        ("disabled", cb_off_dis),
        ("active", cb_off_hov),
        sticky="w",
        padding=PADDING["checkbutton_indicator"],
    )
    style.layout(
        "Card.TCheckbutton",
        [
            (
                "Checkbutton.padding",
                {
                    "sticky": "nswe",
                    "children": [
                        ("Card.Checkbutton.indicator", {"side": "left", "sticky": ""}),
                        ("Checkbutton.label", {"side": "left", "sticky": ""}),
                    ],
                },
            )
        ],
    )
    style.configure(
        "Card.TCheckbutton",
        background=p["CARD_BG"],
        foreground=p["TEXT_BODY"],
        font=FONTS["label"],
        padding=PADDING["checkbutton"],
    )
    style.map(
        "Card.TCheckbutton",
        background=[("active", p["CARD_BG"])],
        foreground=[("disabled", p["TEXT_DISABLED"])],
    )

    # --- Horizontal Scale (Slim gray track + blue pill thumb) ---
    trough_img = _make_slider_trough_img(root, w=32, h=18)
    thumb_norm = _make_slider_thumb_img(root, p["ACCENT"], w=13, h=18)
    thumb_hov = _make_slider_thumb_img(root, p["ACCENT_HOVER"], w=13, h=18)
    thumb_dis = _make_slider_thumb_img(root, p["TEXT_DISABLED"], w=13, h=18)
    _create_element(style, "Card.Horizontal.Scale.trough", "image", trough_img, border=(4, 0, 4, 0), sticky="ew")
    _create_element(
        style,
        "Card.Horizontal.Scale.slider",
        "image",
        thumb_norm,
        ("disabled", thumb_dis),
        ("pressed", thumb_hov),
        ("active", thumb_hov),
        sticky="",
    )
    style.layout(
        "Card.Horizontal.TScale",
        [
            (
                "Scale.padding",
                {
                    "sticky": "nswe",
                    "children": [
                        (
                            "Card.Horizontal.Scale.trough",
                            {
                                "sticky": "nswe",
                                "children": [("Card.Horizontal.Scale.slider", {"side": "left", "sticky": ""})],
                            },
                        )
                    ],
                },
            )
        ],
    )
    style.configure("Card.Horizontal.TScale", background=p["CARD_BG"], troughrelief="flat", padding=0)

    # --- Combobox (Rounded white field + crisp chevron) ---
    field_norm = _make_rounded_rect_img(root, 32, 28, radius=6, fill=p["INPUT_BG"], outline=p["INPUT_BORDER"], outer_bg=p["CARD_BG"])
    field_focus = _make_rounded_rect_img(root, 32, 28, radius=6, fill=p["INPUT_BG"], outline=p["INPUT_FOCUS_BORDER"], outer_bg=p["CARD_BG"])
    field_dis = _make_rounded_rect_img(root, 32, 28, radius=6, fill=p["BTN_DISABLED_BG"], outline=p["BTN_DISABLED_BORDER"], outer_bg=p["CARD_BG"])
    _create_element(
        style,
        "Card.Combobox.field",
        "image",
        field_norm,
        ("disabled", field_dis),
        ("focus", field_focus),
        border=8,
        padding=pad(8),
        sticky="nswe",
    )
    cb_arrow_norm = _make_arrow_img(root, "down", w=18, h=18, color=p["TEXT_PRIMARY"], bg=None)
    cb_arrow_dis = _make_arrow_img(root, "down", w=18, h=18, color=p["TEXT_DISABLED"], bg=None)
    _create_element(
        style,
        "Card.Combobox.downarrow",
        "image",
        cb_arrow_norm,
        ("disabled", cb_arrow_dis),
        sticky="",
        padding=PADDING["combobox_arrow"],
    )
    style.layout(
        "Card.TCombobox",
        [
            (
                "Card.Combobox.field",
                {
                    "sticky": "nswe",
                    "children": [
                        ("Card.Combobox.downarrow", {"side": "right", "sticky": "ns"}),
                        (
                            "Combobox.padding",
                            {
                                "expand": "1",
                                "sticky": "nswe",
                                "children": [("Combobox.textarea", {"sticky": "nswe"})],
                            },
                        ),
                    ],
                },
            )
        ],
    )
    style.configure(
        "Card.TCombobox",
        font=FONTS["label"],
        foreground=p["TEXT_PRIMARY"],
        fieldbackground=p["INPUT_BG"],
        background=p["INPUT_BG"],
        padding=PADDING["combobox"],
    )
    style.map(
        "Card.TCombobox",
        fieldbackground=[("readonly", p["INPUT_BG"]), ("disabled", p["BTN_DISABLED_BG"])],
        foreground=[("disabled", p["TEXT_DISABLED"]), ("readonly", p["TEXT_PRIMARY"])],
        selectbackground=[("readonly", p["INPUT_BG"])],
        selectforeground=[("readonly", p["TEXT_PRIMARY"])],
    )

    # --- Spinbox (Rounded white field + crisp stacked chevrons) ---
    _create_element(
        style,
        "Card.Spinbox.field",
        "image",
        field_norm,
        ("disabled", field_dis),
        ("focus", field_focus),
        border=8,
        padding=pad(8),
        sticky="nswe",
    )
    sp_up_norm = _make_arrow_img(root, "up", w=14, h=11, color=p["TEXT_PRIMARY"], bg=None)
    sp_up_dis = _make_arrow_img(root, "up", w=14, h=11, color=p["TEXT_DISABLED"], bg=None)
    sp_dn_norm = _make_arrow_img(root, "down", w=14, h=11, color=p["TEXT_PRIMARY"], bg=None)
    sp_dn_dis = _make_arrow_img(root, "down", w=14, h=11, color=p["TEXT_DISABLED"], bg=None)
    _create_element(
        style, "Card.Spinbox.uparrow", "image", sp_up_norm, ("disabled", sp_up_dis), sticky="", padding=PADDING["spinbox_up"]
    )
    _create_element(
        style, "Card.Spinbox.downarrow", "image", sp_dn_norm, ("disabled", sp_dn_dis), sticky="", padding=PADDING["spinbox_down"]
    )
    style.layout(
        "Card.TSpinbox",
        [
            (
                "Card.Spinbox.field",
                {
                    "side": "top",
                    "sticky": "nswe",
                    "children": [
                        (
                            "null",
                            {
                                "side": "right",
                                "sticky": "ns",
                                "children": [
                                    ("Card.Spinbox.uparrow", {"side": "top", "sticky": "e"}),
                                    ("Card.Spinbox.downarrow", {"side": "bottom", "sticky": "e"}),
                                ],
                            },
                        ),
                        (
                            "Spinbox.padding",
                            {
                                "sticky": "nswe",
                                "children": [("Spinbox.textarea", {"sticky": "nswe"})],
                            },
                        ),
                    ],
                },
            )
        ],
    )
    style.configure(
        "Card.TSpinbox",
        font=FONTS["label"],
        foreground=p["TEXT_PRIMARY"],
        fieldbackground=p["INPUT_BG"],
        background=p["INPUT_BG"],
        padding=PADDING["spinbox"],
    )
    style.map(
        "Card.TSpinbox",
        foreground=[("disabled", p["TEXT_DISABLED"])],
        selectbackground=[("focus", p["ACCENT"])],
        selectforeground=[("focus", "#FFFFFF")],
    )

    # --- Slim Borderless Vertical Scrollbar (No Arrows) ---
    sb_thumb_norm = _make_scroll_thumb_img(root, p["SCROLL_THUMB"], w=10, h=24)
    sb_thumb_hov = _make_scroll_thumb_img(root, p["SCROLL_THUMB_HOVER"], w=10, h=24)
    _create_element(
        style,
        "Sidebar.Scrollbar.thumb",
        "image",
        sb_thumb_norm,
        ("pressed", sb_thumb_hov),
        ("active", sb_thumb_hov),
        border=(0, 6, 0, 6),
        sticky="ns",
    )
    style.layout(
        "Sidebar.Vertical.TScrollbar",
        [
            (
                "Vertical.Scrollbar.trough",
                {
                    "sticky": "ns",
                    "children": [("Sidebar.Scrollbar.thumb", {"expand": "1", "sticky": "ns"})],
                },
            )
        ],
    )
    style.configure(
        "Sidebar.Vertical.TScrollbar",
        troughcolor=p["SIDEBAR_BG"],
        background=p["SIDEBAR_BG"],
        bordercolor=p["SIDEBAR_BG"],
        lightcolor=p["SIDEBAR_BG"],
        darkcolor=p["SIDEBAR_BG"],
        relief="flat",
        borderwidth=0,
        width=10,
    )

    # --- Console Styles ---
    style.configure("Console.TFrame", background=p["CONSOLE_BG"])
    style.configure("Console.TLabel", background=p["CONSOLE_BG"], foreground=p["TEXT_BODY"], font=FONTS["mono"])
    return active_mode

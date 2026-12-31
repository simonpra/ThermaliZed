"""Crisp 4x-supersampled monochrome vector icons rendered via Pillow."""

from __future__ import annotations

import math
import tkinter as tk
from typing import Callable

from PIL import Image, ImageColor, ImageDraw, ImageTk

_SCALE = 4
_BASE = 24  # Logical drawing coordinate space (0..24)


def _rgba(color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    r, g, b = ImageColor.getrgb(color)
    return (r, g, b, alpha)


def _s(val: float, factor: float) -> float:
    return val * factor


def _pt(x: float, y: float, factor: float) -> tuple[float, float]:
    return (x * factor, y * factor)


def _box(x0: float, y0: float, x1: float, y1: float, factor: float) -> list[float]:
    return [x0 * factor, y0 * factor, x1 * factor, y1 * factor]


def _draw_arc_polyline(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    radius: float,
    start_deg: float,
    end_deg: float,
    factor: float,
    color: tuple[int, int, int, int],
    width: float,
    steps: int = 40,
) -> tuple[float, float]:
    pts = []
    for i in range(steps + 1):
        t = i / steps
        ang = math.radians(start_deg + (end_deg - start_deg) * t)
        pts.append((cx * factor + math.cos(ang) * radius * factor, cy * factor + math.sin(ang) * radius * factor))
    draw.line(pts, fill=color, width=max(1, round(width * factor)), joint="curve")
    return pts[-1]


def _draw_device(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    # Camera body (filled rounded silhouette matching Device Status header)
    draw.rounded_rectangle(_box(2, 6, 22, 20, f), radius=3 * f, fill=c)
    draw.polygon([_pt(7, 6, f), _pt(9, 3.2, f), _pt(15, 3.2, f), _pt(17, 6, f)], fill=c)
    # Lens cutout
    clear = (0, 0, 0, 0)
    draw.ellipse(_box(8.2, 9.2, 15.8, 16.8, f), fill=clear)
    draw.ellipse(_box(10.0, 11.0, 14.0, 15.0, f), fill=c)
    # Small indicator dot
    draw.ellipse(_box(17.5, 8.2, 19.3, 10.0, f), fill=clear)


def _draw_palette(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    clear = (0, 0, 0, 0)
    draw.ellipse(_box(2.2, 2.6, 21.8, 21.4, f), fill=c)
    # Thumb notch on bottom-right
    draw.ellipse(_box(13.2, 13.8, 22.8, 22.5, f), fill=clear)
    # Paint dots
    for cx, cy, r in ((7.6, 11.5, 1.55), (9.8, 7.0, 1.55), (14.8, 7.4, 1.55), (17.2, 11.4, 1.55)):
        draw.ellipse(_box(cx - r, cy - r, cx + r, cy + r, f), fill=clear)
    # Small notch rounding dot
    draw.ellipse(_box(13.0, 14.0, 16.5, 17.5, f), fill=clear)


def _draw_sliders(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    w = max(1, round(2.0 * f))
    rows = [(6.0, 9.0), (12.0, 16.0), (18.0, 11.0)]
    for y, kx in rows:
        draw.line([_pt(3.0, y, f), _pt(21.0, y, f)], fill=c, width=w)
        # Round ends
        for ex in (3.0, 21.0):
            draw.ellipse(_box(ex - 1.0, y - 1.0, ex + 1.0, y + 1.0, f), fill=c)
        # Vertical pill knob
        draw.rounded_rectangle(_box(kx - 1.5, y - 2.6, kx + 1.5, y + 2.6, f), radius=1.2 * f, fill=c)


def _draw_monitor(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    w = max(1, round(2.0 * f))
    draw.rounded_rectangle(_box(2.5, 3.8, 21.5, 16.6, f), radius=2.2 * f, outline=c, width=w)
    # Stand stem + base
    draw.line([_pt(12.0, 16.6, f), _pt(12.0, 20.0, f)], fill=c, width=w)
    draw.line([_pt(7.8, 20.2, f), _pt(16.2, 20.2, f)], fill=c, width=w)
    for ex in (7.8, 16.2):
        draw.ellipse(_box(ex - 1.0, 19.2, ex + 1.0, 21.2, f), fill=c)


def _draw_layers(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    w = max(1, round(1.9 * f))
    # Top diamond
    top = [_pt(12, 3.2, f), _pt(21, 8.2, f), _pt(12, 13.2, f), _pt(3, 8.2, f)]
    draw.polygon(top, outline=c, width=w)
    # Middle chevron
    mid = [_pt(3, 12.2, f), _pt(12, 17.2, f), _pt(21, 12.2, f)]
    draw.line(mid, fill=c, width=w, joint="curve")
    # Bottom chevron
    bot = [_pt(3, 16.2, f), _pt(12, 21.2, f), _pt(21, 16.2, f)]
    draw.line(bot, fill=c, width=w, joint="curve")


def _draw_video(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    clear = (0, 0, 0, 0)
    # Main rounded camcorder body
    draw.rounded_rectangle(_box(2, 5.5, 16.5, 18.5, f), radius=2.6 * f, fill=c)
    # Side lens trapezoid
    draw.polygon(
        [_pt(16.5, 9.8, f), _pt(22.2, 6.6, f), _pt(22.2, 17.4, f), _pt(16.5, 14.2, f)],
        fill=c,
    )
    # Inner tiny highlight dot
    draw.ellipse(_box(5.0, 9.2, 7.6, 11.8, f), fill=clear)


def _draw_camera(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    clear = (0, 0, 0, 0)
    draw.rounded_rectangle(_box(2, 6.2, 22, 19.6, f), radius=2.6 * f, fill=c)
    draw.polygon([_pt(7.2, 6.2, f), _pt(9.0, 3.4, f), _pt(15.0, 3.4, f), _pt(16.8, 6.2, f)], fill=c)
    draw.ellipse(_box(8.0, 8.8, 16.0, 16.8, f), fill=clear)
    draw.ellipse(_box(9.8, 10.6, 14.2, 15.0, f), fill=c)


def _four_point_star(cx: float, cy: float, r_out: float, r_in: float, f: float) -> list[tuple[float, float]]:
    pts = []
    for i in range(8):
        ang = math.radians(-90 + i * 45)
        r = r_out if i % 2 == 0 else r_in
        pts.append(((cx + math.cos(ang) * r) * f, (cy + math.sin(ang) * r) * f))
    return pts


def _draw_sparkles(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    draw.polygon(_four_point_star(10.0, 12.2, 7.4, 2.0, f), fill=c)
    draw.polygon(_four_point_star(18.5, 6.5, 3.8, 1.0, f), fill=c)
    draw.polygon(_four_point_star(18.8, 17.5, 2.6, 0.7, f), fill=c)


def _draw_refresh(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    # Circular open arc (~290 deg) with crisp arrowhead
    end_x, end_y = _draw_arc_polyline(draw, 12, 12, 7.6, 30, 315, f, c, width=2.2, steps=48)
    # Arrowhead pointing roughly down-right at 315 deg
    tip = (end_x + 2.0 * f, end_y + 1.8 * f)
    p1 = (end_x - 3.6 * f, end_y + 1.0 * f)
    p2 = (end_x + 1.4 * f, end_y - 3.8 * f)
    draw.polygon([tip, p1, p2], fill=c)


def _draw_folder(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    # Folder tab + body
    draw.rounded_rectangle(_box(2.2, 5.2, 10.6, 10.5, f), radius=1.8 * f, fill=c)
    draw.rounded_rectangle(_box(2.2, 7.6, 21.8, 19.6, f), radius=2.2 * f, fill=c)


def _draw_image(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    w = max(1, round(2.0 * f))
    draw.rounded_rectangle(_box(2.6, 3.6, 21.4, 20.4, f), radius=2.4 * f, outline=c, width=w)
    # Sun dot
    draw.ellipse(_box(7.2, 7.6, 10.4, 10.8, f), fill=c)
    # Mountain silhouette
    draw.polygon(
        [_pt(4.6, 18.8, f), _pt(9.6, 12.6, f), _pt(13.0, 16.0, f), _pt(16.2, 11.4, f), _pt(20.0, 18.8, f)],
        fill=c,
    )


def _draw_play(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    draw.polygon([_pt(6.2, 4.4, f), _pt(19.6, 12.0, f), _pt(6.2, 19.6, f)], fill=c)


def _draw_pause(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    for x in (5.6, 13.6):
        draw.rounded_rectangle(_box(x, 4.4, x + 4.8, 19.6, f), radius=1.4 * f, fill=c)


def _draw_step_forward(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    draw.polygon([_pt(5.4, 4.8, f), _pt(15.6, 12.0, f), _pt(5.4, 19.2, f)], fill=c)
    draw.rounded_rectangle(_box(15.8, 4.8, 18.6, 19.2, f), radius=1.2 * f, fill=c)


def _draw_step_backward(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    draw.polygon([_pt(18.6, 4.8, f), _pt(8.4, 12.0, f), _pt(18.6, 19.2, f)], fill=c)
    draw.rounded_rectangle(_box(5.4, 4.8, 8.2, 19.2, f), radius=1.2 * f, fill=c)


def _draw_record(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    w = max(1, round(2.0 * f))
    draw.ellipse(_box(3.0, 3.0, 21.0, 21.0, f), outline=c, width=w)
    draw.ellipse(_box(7.2, 7.2, 16.8, 16.8, f), fill=c)


def _draw_stop(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    draw.rounded_rectangle(_box(5.0, 5.0, 19.0, 19.0, f), radius=2.6 * f, fill=c)


def _draw_dot(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    draw.ellipse(_box(4.0, 4.0, 20.0, 20.0, f), fill=c)


def _draw_chevron_down(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    w = max(1, round(2.6 * f))
    draw.line([_pt(5.2, 8.6, f), _pt(12.0, 15.6, f), _pt(18.8, 8.6, f)], fill=c, width=w, joint="curve")
    for ex, ey in ((5.2, 8.6), (18.8, 8.6)):
        draw.ellipse(_box(ex - 1.2, ey - 1.2, ex + 1.2, ey + 1.2, f), fill=c)


def _draw_chevron_up(draw: ImageDraw.ImageDraw, f: float, c: tuple[int, int, int, int]) -> None:
    w = max(1, round(2.6 * f))
    draw.line([_pt(5.2, 15.4, f), _pt(12.0, 8.4, f), _pt(18.8, 15.4, f)], fill=c, width=w, joint="curve")
    for ex, ey in ((5.2, 15.4), (18.8, 15.4)):
        draw.ellipse(_box(ex - 1.2, ey - 1.2, ex + 1.2, ey + 1.2, f), fill=c)


_ICON_DRAWERS: dict[str, Callable[[ImageDraw.ImageDraw, float, tuple[int, int, int, int]], None]] = {
    "device": _draw_device,
    "palette": _draw_palette,
    "sliders": _draw_sliders,
    "monitor": _draw_monitor,
    "layers": _draw_layers,
    "video": _draw_video,
    "camera": _draw_camera,
    "sparkles": _draw_sparkles,
    "refresh": _draw_refresh,
    "folder": _draw_folder,
    "image": _draw_image,
    "play": _draw_play,
    "pause": _draw_pause,
    "step_forward": _draw_step_forward,
    "step_backward": _draw_step_backward,
    "record": _draw_record,
    "stop": _draw_stop,
    "dot": _draw_dot,
    "chevron_up": _draw_chevron_up,
    "chevron_down": _draw_chevron_down,
}

AVAILABLE_ICONS = tuple(_ICON_DRAWERS.keys())


def _get_toplevel(widget: tk.Misc) -> tk.Misc:
    try:
        return widget.winfo_toplevel()
    except tk.TclError:
        return widget


def get_icon(root: tk.Misc, name: str, size: int = 16, color: str = "#1E293B") -> ImageTk.PhotoImage:
    """Return a cached, crisp anti-aliased PhotoImage icon scoped to *root*.

    Args:
        root: Any Tk widget (the image cache is attached to its toplevel).
        name: Icon name from :data:`AVAILABLE_ICONS`.
        size: Output square size in pixels.
        color: Hex or named fill/stroke color.
    """
    if name not in _ICON_DRAWERS:
        raise ValueError(f"Unknown icon name: {name!r}. Available: {AVAILABLE_ICONS}")

    master = _get_toplevel(root)
    cache = getattr(master, "_thermalized_icon_cache", None)
    if cache is None:
        cache = {}
        setattr(master, "_thermalized_icon_cache", cache)

    key = (id(master), name, int(size), color)
    cached = cache.get(key)
    if cached is not None:
        return cached

    hi_size = max(16, int(size) * _SCALE)
    img = Image.new("RGBA", (hi_size, hi_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    factor = hi_size / _BASE
    _ICON_DRAWERS[name](draw, factor, _rgba(color))

    out = img.resize((int(size), int(size)), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(out, master=master)
    cache[key] = photo
    return photo

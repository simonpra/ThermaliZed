"""PNG export and cross-platform PIL canvas overlay compositor.

Renders the currently displayed thermal heatmap to a Pillow ``Image`` at its
rendered display resolution, optionally compositing all visible canvas
overlays (frosted-glass gradient scale, HUD readout panel, HUDEngine
crosshairs/labels/rounded-rects, pinned pixels, and calibration handles)
without relying on OS screen-capture permissions.
"""
from __future__ import annotations

import base64
import io
import math
import os
import sys
import tkinter as tk
from tkinter import font as tkfont
from typing import Optional, Tuple

from PIL import Image, ImageColor, ImageDraw, ImageFont

# Cross-platform TrueType font cache: (size_px, bold, italic) -> ImageFont
_FONT_CACHE: dict[tuple[int, bool, bool], ImageFont.ImageFont] = {}

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _load_font(size_px: int, bold: bool = False, italic: bool = False) -> ImageFont.ImageFont:
    """Load a crisp TrueType sans-serif font matching the requested style."""
    size_px = max(8, int(round(size_px)))
    key = (size_px, bool(bold), bool(italic))
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached

    candidates: list[str] = []
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        fonts_dir = os.path.join(windir, "Fonts")
        if bold and italic:
            names = ("segoeuiz.ttf", "arialbi.ttf", "segoeuib.ttf", "arial.ttf")
        elif bold:
            names = ("segoeuib.ttf", "arialbd.ttf", "segoeui.ttf", "arial.ttf")
        elif italic:
            names = ("segoeuii.ttf", "ariali.ttf", "segoeui.ttf", "arial.ttf")
        else:
            names = ("segoeui.ttf", "arial.ttf")
        candidates.extend(os.path.join(fonts_dir, n) for n in names)
    elif sys.platform == "darwin":
        if bold and italic:
            candidates.extend([
                "/Library/Fonts/Arial Bold Italic.ttf",
                "/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf",
                "/System/Library/Fonts/HelveticaNeue.ttc",
                "/System/Library/Fonts/Helvetica.ttc",
                "/System/Library/Fonts/SFNS.ttf",
            ])
        elif bold:
            candidates.extend([
                "/Library/Fonts/Arial Bold.ttf",
                "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                "/System/Library/Fonts/SFNS.ttf",
                "/System/Library/Fonts/HelveticaNeue.ttc",
                "/System/Library/Fonts/Helvetica.ttc",
            ])
        elif italic:
            candidates.extend([
                "/Library/Fonts/Arial Italic.ttf",
                "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
                "/System/Library/Fonts/HelveticaNeue.ttc",
                "/System/Library/Fonts/Helvetica.ttc",
                "/System/Library/Fonts/SFNS.ttf",
            ])
        else:
            candidates.extend([
                "/System/Library/Fonts/Helvetica.ttc",
                "/System/Library/Fonts/HelveticaNeue.ttc",
                "/System/Library/Fonts/SFNS.ttf",
                "/Library/Fonts/Arial.ttf",
                "/System/Library/Fonts/Supplemental/Arial.ttf",
            ])
    else:
        if bold and italic:
            candidates.extend([
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ])
        elif bold:
            candidates.extend([
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ])
        elif italic:
            candidates.extend([
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ])
        else:
            candidates.extend([
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            ])

    font: Optional[ImageFont.ImageFont] = None
    for path in candidates:
        if os.path.exists(path):
            try:
                font = ImageFont.truetype(path, size=size_px)
                break
            except OSError:
                continue

    if font is None:
        try:
            font = ImageFont.load_default(size=size_px)
        except TypeError:
            font = ImageFont.load_default()

    _FONT_CACHE[key] = font
    return font


def _resolve_tk_color(canvas: tk.Canvas, color: str, alpha: int = 255) -> Optional[Tuple[int, int, int, int]]:
    """Convert any Tkinter color string to an ``(r, g, b, a)`` tuple."""
    if not color:
        return None
    try:
        r16, g16, b16 = canvas.winfo_rgb(color)
        return (r16 >> 8, g16 >> 8, b16 >> 8, alpha)
    except tk.TclError:
        try:
            r, g, b = ImageColor.getrgb(color)
            return (r, g, b, alpha)
        except ValueError:
            return None


def _resolve_tk_font(canvas: tk.Canvas, font_spec) -> ImageFont.ImageFont:
    """Resolve a Tkinter font specification to a Pillow ``ImageFont``."""
    size_px = 12
    bold = False
    italic = False
    try:
        actual = tkfont.Font(canvas, font=font_spec).actual()
        raw_size = int(actual.get("size", 10))
        if raw_size < 0:
            size_px = abs(raw_size)
        else:
            try:
                scaling = float(canvas.tk.call("tk", "scaling"))
            except (tk.TclError, ValueError):
                scaling = 1.0
            size_px = max(8, int(round(raw_size * max(scaling, 0.5))))
        bold = str(actual.get("weight", "normal")).lower() == "bold"
        italic = str(actual.get("slant", "roman")).lower() == "italic"
    except (tk.TclError, ValueError, TypeError):
        pass
    return _load_font(size_px, bold=bold, italic=italic)


def _alpha_paste(dst: Image.Image, src: Image.Image, x: int, y: int) -> None:
    """Alpha-composite *src* onto *dst* at *(x, y)*, clipping cleanly to *dst*."""
    if src.mode != "RGBA":
        src = src.convert("RGBA")

    ix1 = max(0, x)
    iy1 = max(0, y)
    ix2 = min(dst.width, x + src.width)
    iy2 = min(dst.height, y + src.height)
    if ix2 <= ix1 or iy2 <= iy1:
        return

    sx1 = ix1 - x
    sy1 = iy1 - y
    sx2 = sx1 + (ix2 - ix1)
    sy2 = sy1 + (iy2 - iy1)
    dst.alpha_composite(src, dest=(ix1, iy1), source=(sx1, sy1, sx2, sy2))


def _extract_tk_photo_rgba(canvas: tk.Canvas, img_name: str) -> Optional[Image.Image]:
    """Extract an RGBA Pillow image from a Tkinter PhotoImage name."""
    if not img_name:
        return None
    try:
        data = canvas.tk.call(img_name, "data", "-format", "png")
    except tk.TclError:
        return None

    try:
        if isinstance(data, (bytes, bytearray)):
            raw = bytes(data)
            if not raw.startswith(_PNG_SIGNATURE):
                raw = base64.b64decode(raw)
        else:
            raw = base64.b64decode(str(data))
        with Image.open(io.BytesIO(raw)) as decoded:
            return decoded.convert("RGBA")
    except Exception:
        return None


def _parse_dash(dash_str: str) -> list[float]:
    """Parse a Tk dash specification into a list of positive segment lengths."""
    if not dash_str:
        return []
    parts: list[float] = []
    for token in str(dash_str).replace(",", " ").split():
        try:
            val = float(token)
            if val > 0:
                parts.append(val)
        except ValueError:
            continue
    return parts


def _draw_dashed_segment(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    pattern: list[float],
    fill: Tuple[int, int, int, int],
    width: int,
) -> None:
    """Draw a dashed line segment following a Tk dash pattern."""
    dx = x1 - x0
    dy = y1 - y0
    length = math.hypot(dx, dy)
    if length <= 1e-6:
        return
    ux, uy = dx / length, dy / length
    dist = 0.0
    idx = 0
    drawing = True
    while dist < length:
        seg_len = pattern[idx % len(pattern)]
        end_dist = min(length, dist + seg_len)
        if drawing:
            draw.line(
                [(x0 + ux * dist, y0 + uy * dist), (x0 + ux * end_dist, y0 + uy * end_dist)],
                fill=fill,
                width=width,
            )
        dist = end_dist
        idx += 1
        drawing = not drawing


def _draw_arrow_head(
    draw: ImageDraw.ImageDraw,
    tip_x: float,
    tip_y: float,
    from_x: float,
    from_y: float,
    arrowshape: Tuple[float, float, float],
    fill: Tuple[int, int, int, int],
) -> None:
    """Draw a Tk-style arrowhead polygon pointing from *(from_x, from_y)* to *(tip_x, tip_y)*."""
    dx = tip_x - from_x
    dy = tip_y - from_y
    length = math.hypot(dx, dy)
    if length <= 1e-6:
        return
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    d1, d2, d3 = arrowshape
    base_center = (tip_x - ux * d1, tip_y - uy * d1)
    wing1 = (tip_x - ux * d2 + px * d3, tip_y - uy * d2 + py * d3)
    wing2 = (tip_x - ux * d2 - px * d3, tip_y - uy * d2 - py * d3)
    draw.polygon([(tip_x, tip_y), wing1, base_center, wing2], fill=fill)


def _draw_line_item(canvas: tk.Canvas, item_id: int, draw: ImageDraw.ImageDraw) -> None:
    coords = canvas.coords(item_id)
    if len(coords) < 4:
        return
    fill = _resolve_tk_color(canvas, canvas.itemcget(item_id, "fill"))
    if fill is None:
        return

    try:
        width = max(1, int(round(float(canvas.itemcget(item_id, "width")))))
    except (tk.TclError, ValueError):
        width = 1

    dash_pattern = _parse_dash(canvas.itemcget(item_id, "dash"))
    pts = [(coords[i], coords[i + 1]) for i in range(0, len(coords) - 1, 2)]

    if dash_pattern:
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            _draw_dashed_segment(draw, x0, y0, x1, y1, dash_pattern, fill, width)
    else:
        draw.line(pts, fill=fill, width=width)

    arrow = str(canvas.itemcget(item_id, "arrow") or "none").lower()
    if arrow in ("last", "first", "both"):
        raw_shape = str(canvas.itemcget(item_id, "arrowshape") or "8 10 3").split()
        try:
            shape = (float(raw_shape[0]), float(raw_shape[1]), float(raw_shape[2]))
        except (IndexError, ValueError):
            shape = (8.0, 10.0, 3.0)
        if arrow in ("last", "both"):
            _draw_arrow_head(draw, pts[-1][0], pts[-1][1], pts[-2][0], pts[-2][1], shape, fill)
        if arrow in ("first", "both"):
            _draw_arrow_head(draw, pts[0][0], pts[0][1], pts[1][0], pts[1][1], shape, fill)


def _draw_shape_item(
    canvas: tk.Canvas,
    item_id: int,
    item_type: str,
    draw: ImageDraw.ImageDraw,
) -> None:
    coords = canvas.coords(item_id)
    if len(coords) < 4:
        return

    fill = _resolve_tk_color(canvas, canvas.itemcget(item_id, "fill"))
    outline = _resolve_tk_color(canvas, canvas.itemcget(item_id, "outline"))
    try:
        width = max(1, int(round(float(canvas.itemcget(item_id, "width")))))
    except (tk.TclError, ValueError):
        width = 1

    if item_type == "rectangle":
        x1, y1, x2, y2 = min(coords[0], coords[2]), min(coords[1], coords[3]), max(coords[0], coords[2]), max(coords[1], coords[3])
        draw.rectangle([x1, y1, x2, y2], fill=fill, outline=outline, width=width if outline else 0)
    elif item_type == "oval":
        x1, y1, x2, y2 = min(coords[0], coords[2]), min(coords[1], coords[3]), max(coords[0], coords[2]), max(coords[1], coords[3])
        draw.ellipse([x1, y1, x2, y2], fill=fill, outline=outline, width=width if outline else 0)
    elif item_type == "polygon":
        pts = [(coords[i], coords[i + 1]) for i in range(0, len(coords) - 1, 2)]
        if len(pts) >= 3:
            draw.polygon(pts, fill=fill, outline=outline, width=width if outline else 0)


_TK_TO_PIL_ANCHOR = {
    "nw": "la",
    "n": "ma",
    "ne": "ra",
    "w": "lm",
    "center": "mm",
    "e": "rm",
    "sw": "ld",
    "s": "md",
    "se": "rd",
}


def _draw_text_item(canvas: tk.Canvas, item_id: int, draw: ImageDraw.ImageDraw) -> None:
    text = canvas.itemcget(item_id, "text")
    if not text:
        return
    fill = _resolve_tk_color(canvas, canvas.itemcget(item_id, "fill"))
    if fill is None:
        return

    font = _resolve_tk_font(canvas, canvas.itemcget(item_id, "font"))
    bbox = canvas.bbox(item_id)
    if bbox is not None:
        cx = (bbox[0] + bbox[2]) / 2.0
        cy = (bbox[1] + bbox[3]) / 2.0
        if "\n" in text:
            draw.multiline_text((cx, cy), text, font=font, fill=fill, anchor="mm")
        else:
            draw.text((cx, cy), text, font=font, fill=fill, anchor="mm")
        return

    coords = canvas.coords(item_id)
    if len(coords) < 2:
        return
    anchor = _TK_TO_PIL_ANCHOR.get(str(canvas.itemcget(item_id, "anchor") or "center").lower(), "mm")
    if "\n" in text:
        draw.multiline_text((coords[0], coords[1]), text, font=font, fill=fill, anchor=anchor)
    else:
        draw.text((coords[0], coords[1]), text, font=font, fill=fill, anchor=anchor)


def _collect_label_widgets(widget: tk.Misc) -> list[tk.Misc]:
    """Recursively collect Label/ttk.Label descendants in packing order."""
    labels: list[tk.Misc] = []
    for child in widget.winfo_children():
        if not child.winfo_exists():
            continue
        cls_name = child.winfo_class()
        if cls_name in ("TLabel", "Label"):
            labels.append(child)
        else:
            labels.extend(_collect_label_widgets(child))
    return labels


def _draw_window_item(
    canvas: tk.Canvas,
    item_id: int,
    composite: Image.Image,
    draw: ImageDraw.ImageDraw,
) -> Optional[Tuple[int, int, int, int]]:
    """Render read-only label-based CanvasOverlay frames (e.g. HudOverlay)."""
    try:
        win_name = canvas.itemcget(item_id, "window")
        if not win_name:
            return None
        widget = canvas.nametowidget(win_name)
    except (tk.TclError, KeyError):
        return None

    if not widget.winfo_exists() or getattr(widget, "_exclude_from_export", False):
        return None

    labels = _collect_label_widgets(widget)
    entries: list[tuple[str, Tuple[int, int, int, int], ImageFont.ImageFont, Optional[Tuple[int, int, int, int]]]] = []
    panel_bg: Optional[Tuple[int, int, int, int]] = None

    for lbl in labels:
        try:
            text = str(lbl.cget("text") or "").strip()
        except tk.TclError:
            continue
        if not text:
            continue

        fg_str = ""
        bg_str = ""
        font_spec = ""
        try:
            fg_str = str(lbl.cget("foreground") or "")
        except tk.TclError:
            pass
        try:
            bg_str = str(lbl.cget("background") or "")
        except tk.TclError:
            pass
        try:
            font_spec = lbl.cget("font")
        except tk.TclError:
            pass

        fg_rgba = _resolve_tk_color(canvas, fg_str) or (255, 255, 255, 255)
        bg_rgba = _resolve_tk_color(canvas, bg_str)
        if panel_bg is None and bg_rgba is not None:
            panel_bg = bg_rgba
        font = _resolve_tk_font(canvas, font_spec) if font_spec else _load_font(11)
        entries.append((text, fg_rgba, font, bg_rgba))

    if not entries:
        return None

    panel_bg = panel_bg or (26, 26, 26, 235)
    pad_x = 10
    pad_y = 8
    line_gap = 4

    line_sizes: list[tuple[int, int]] = []
    max_w = 0
    total_h = 0
    for text, _, font, _ in entries:
        tb = draw.textbbox((0, 0), text, font=font)
        lw = tb[2] - tb[0]
        lh = tb[3] - tb[1]
        line_sizes.append((lw, lh))
        max_w = max(max_w, lw)
        total_h += lh
    total_h += line_gap * max(0, len(entries) - 1)

    box_w = max_w + 2 * pad_x
    box_h = total_h + 2 * pad_y

    item_bbox = canvas.bbox(item_id)
    if item_bbox is not None and (item_bbox[2] - item_bbox[0]) > 4 and (item_bbox[3] - item_bbox[1]) > 4:
        x1, y1 = int(item_bbox[0]), int(item_bbox[1])
    else:
        coords = canvas.coords(item_id)
        if len(coords) < 2:
            return None
        cx, cy = int(round(coords[0])), int(round(coords[1]))
        anchor = str(canvas.itemcget(item_id, "anchor") or "center").lower()
        x1 = cx - box_w if "e" in anchor else (cx if "w" in anchor else cx - box_w // 2)
        y1 = cy - box_h if "s" in anchor else (cy if "n" in anchor else cy - box_h // 2)

    panel = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(panel)
    pdraw.rounded_rectangle(
        [0, 0, box_w - 1, box_h - 1],
        radius=6,
        fill=panel_bg,
        outline=(255, 255, 255, 45),
        width=1,
    )

    cur_y = pad_y
    for (text, fg_rgba, font, _), (_, lh) in zip(entries, line_sizes):
        pdraw.text((pad_x, cur_y), text, font=font, fill=fg_rgba, anchor="la")
        cur_y += lh + line_gap

    _alpha_paste(composite, panel, x1, y1)
    return (x1, y1, x1 + box_w, y1 + box_h)


def _extends_outside(
    item_bbox: Optional[Tuple[float, float, float, float]],
    base_bbox: Optional[Tuple[int, int, int, int]],
) -> bool:
    if item_bbox is None or base_bbox is None:
        return False
    return (
        item_bbox[0] < base_bbox[0]
        or item_bbox[1] < base_bbox[1]
        or item_bbox[2] > base_bbox[2]
        or item_bbox[3] > base_bbox[3]
    )


def render_export_image(
    context,
    include_overlays: bool = True,
) -> Optional[Image.Image]:
    """Build an RGB Pillow ``Image`` ready to be saved as PNG.

    Args:
        context: ``AppContext`` (or compatible namespace) exposing ``state`` and
            ``get_service('renderer_canvas')``.
        include_overlays: If ``False``, returns the clean colorized heatmap at
            its rendered display resolution. If ``True``, composites all
            visible canvas overlays (gradient scale, HUD, min/max & pinned
            markers, calibration handles) onto the rendered view, excluding
            interactive playback transport bars.

    Returns:
        ``PIL.Image.Image`` in ``"RGB"`` mode, or ``None`` if no frame has been
        rendered yet.
    """
    rendered = context.state.get("rendered_frame")
    if not isinstance(rendered, dict):
        return None
    rgb = rendered.get("rgb")
    if rgb is None or getattr(rgb, "size", 0) == 0:
        return None

    base_img = Image.fromarray(rgb, mode="RGB")

    if not include_overlays:
        return base_img

    canvas: Optional[tk.Canvas] = None
    if hasattr(context, "get_service"):
        canvas = context.get_service("renderer_canvas")
    if canvas is None or not canvas.winfo_exists():
        return base_img

    try:
        canvas.update_idletasks()
    except tk.TclError:
        pass

    bbox = rendered.get("bbox")
    base_image_id = rendered.get("image_id")

    cw = canvas.winfo_width()
    ch = canvas.winfo_height()
    if cw <= 1:
        try:
            cw = int(round(float(canvas.cget("width"))))
        except (tk.TclError, ValueError):
            cw = base_img.width
    if ch <= 1:
        try:
            ch = int(round(float(canvas.cget("height"))))
        except (tk.TclError, ValueError):
            ch = base_img.height

    if bbox is not None:
        cw = max(cw, int(bbox[2]))
        ch = max(ch, int(bbox[3]))
    cw = max(cw, base_img.width, 1)
    ch = max(ch, base_img.height, 1)

    bg_rgba = _resolve_tk_color(canvas, str(canvas.cget("bg") or "black")) or (0, 0, 0, 255)
    composite = Image.new("RGBA", (cw, ch), bg_rgba)
    draw = ImageDraw.Draw(composite, "RGBA")

    items = canvas.find_all()
    overlay_outside_bbox = False
    window_items: list[int] = []

    # Pre-draw the base heatmap if its canvas item isn't in `items` (e.g. headless/synthetic canvas).
    if base_image_id is None or base_image_id not in items:
        if bbox is not None:
            _alpha_paste(composite, base_img.convert("RGBA"), int(bbox[0]), int(bbox[1]))
        else:
            _alpha_paste(composite, base_img.convert("RGBA"), 0, 0)

    for item_id in items:
        try:
            if str(canvas.itemcget(item_id, "state")).lower() == "hidden":
                continue
            item_type = canvas.type(item_id)
        except tk.TclError:
            continue

        if item_type == "window":
            # Tk always renders embedded widget windows above all native canvas
            # items regardless of canvas display-list order.
            window_items.append(item_id)
            continue

        if item_type == "image":
            if base_image_id is not None and item_id == base_image_id:
                bx, by = (int(bbox[0]), int(bbox[1])) if bbox is not None else (0, 0)
                _alpha_paste(composite, base_img.convert("RGBA"), bx, by)
                continue

            img_name = canvas.itemcget(item_id, "image")
            overlay_img = _extract_tk_photo_rgba(canvas, img_name)
            if overlay_img is None:
                continue

            item_bbox = canvas.bbox(item_id)
            if item_bbox is not None:
                ix, iy = int(item_bbox[0]), int(item_bbox[1])
                ib = (ix, iy, ix + overlay_img.width, iy + overlay_img.height)
            else:
                coords = canvas.coords(item_id)
                if len(coords) < 2:
                    continue
                cx, cy = int(round(coords[0])), int(round(coords[1]))
                anchor = str(canvas.itemcget(item_id, "anchor") or "center").lower()
                ix = cx - overlay_img.width if "e" in anchor else (cx if "w" in anchor else cx - overlay_img.width // 2)
                iy = cy - overlay_img.height if "s" in anchor else (cy if "n" in anchor else cy - overlay_img.height // 2)
                ib = (ix, iy, ix + overlay_img.width, iy + overlay_img.height)

            _alpha_paste(composite, overlay_img, ix, iy)
            if _extends_outside(ib, bbox):
                overlay_outside_bbox = True

        elif item_type == "line":
            _draw_line_item(canvas, item_id, draw)
            if _extends_outside(canvas.bbox(item_id), bbox):
                overlay_outside_bbox = True

        elif item_type in ("rectangle", "oval", "polygon"):
            _draw_shape_item(canvas, item_id, item_type, draw)
            if _extends_outside(canvas.bbox(item_id), bbox):
                overlay_outside_bbox = True

        elif item_type == "text":
            _draw_text_item(canvas, item_id, draw)
            if _extends_outside(canvas.bbox(item_id), bbox):
                overlay_outside_bbox = True

    for item_id in window_items:
        win_bbox = _draw_window_item(canvas, item_id, composite, draw)
        if _extends_outside(win_bbox, bbox):
            overlay_outside_bbox = True

    # If every visible overlay fits within the rendered thermal image bbox,
    # crop cleanly to bbox so there are no wasted black letterbox margins.
    if bbox is not None and not overlay_outside_bbox:
        x1 = max(0, int(bbox[0]))
        y1 = max(0, int(bbox[1]))
        x2 = min(composite.width, int(bbox[2]))
        y2 = min(composite.height, int(bbox[3]))
        if x2 > x1 and y2 > y1:
            composite = composite.crop((x1, y1, x2, y2))

    return composite.convert("RGB")

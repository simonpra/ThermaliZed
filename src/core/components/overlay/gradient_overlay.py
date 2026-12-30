"""Dark frosted-glass vertical temperature scale overlay rendered via RGBA canvas image."""

from __future__ import annotations

import math
import os
import sys
import tkinter as tk
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageTk

from src.utils.constants import COLORMAPS
from src.utils.functions import to_degrees_c
from .canvas_overlay import CanvasOverlay

# --- Layout & glass appearance constants ---
CARD_WIDTH = 114
CARD_HEIGHT = 224
CARD_RADIUS = 12

BAR_X = 11
BAR_Y = 12
BAR_WIDTH = 16
BAR_HEIGHT = 200
BAR_RADIUS = 6

TICK_X0 = BAR_X + BAR_WIDTH + 3
TICK_X1 = TICK_X0 + 4
TEXT_X = TICK_X1 + 5

BLUR_PAD = 16
BLUR_SIGMA = 12.0
TINT_COLOR = np.array([10.0, 14.0, 22.0], dtype=np.float32)  # Deep cool slate #0A0E16
TINT_OPACITY = 0.72  # Darker frosted tint for crisp number legibility

_SUPERSAMPLE = 4


def _load_label_font(size: int = 12) -> ImageFont.ImageFont:
    """Load a crisp sans-serif TrueType font across Windows, macOS, and Linux."""
    candidates: list[str] = []
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        fonts_dir = os.path.join(windir, "Fonts")
        candidates.extend([
            os.path.join(fonts_dir, "segoeuib.ttf"),
            os.path.join(fonts_dir, "segoeui.ttf"),
            os.path.join(fonts_dir, "arialbd.ttf"),
            os.path.join(fonts_dir, "arial.ttf"),
        ])
    elif sys.platform == "darwin":
        candidates.extend([
            "/System/Library/Fonts/SFNS.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/Library/Fonts/Arial Bold.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ])
    else:
        candidates.extend([
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ])

    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue

    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _make_rounded_mask(w: int, h: int, radius: float) -> Image.Image:
    """Create a 4x-supersampled anti-aliased grayscale rounded-rectangle mask."""
    s = _SUPERSAMPLE
    mask_hi = Image.new("L", (w * s, h * s), 0)
    draw = ImageDraw.Draw(mask_hi)
    draw.rounded_rectangle(
        [0, 0, w * s - 1, h * s - 1],
        radius=radius * s,
        fill=255,
    )
    return mask_hi.resize((w, h), Image.Resampling.LANCZOS)


def _make_rounded_border(
    w: int, h: int, radius: float, color: tuple[int, int, int, int], stroke: float = 1.0
) -> Image.Image:
    """Create a 4x-supersampled anti-aliased translucent rounded border image."""
    s = _SUPERSAMPLE
    img_hi = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img_hi)
    bw = max(1, int(round(stroke * s)))
    half = bw / 2.0
    draw.rounded_rectangle(
        [half, half, w * s - 1 - half, h * s - 1 - half],
        radius=max(1.0, radius * s - half),
        outline=color,
        width=bw,
    )
    return img_hi.resize((w, h), Image.Resampling.LANCZOS)


class GradientOverlay(CanvasOverlay):
    """Displays the active cv2 colormap as a dark frosted-glass vertical scale.

    Composites a real Gaussian-blurred crop of the thermal image underneath a
    deep cool-slate translucent tint, masked to smooth anti-aliased rounded
    corners, using a single RGBA ``canvas.create_image(...)`` item.
    """

    def __init__(self, context, **kwargs):
        super().__init__(**kwargs)
        self._context = context
        self._image_item_id: Optional[int] = None
        self._photo: Optional[ImageTk.PhotoImage] = None

        # Thermal scale state
        params = context.state.get('params', {})
        colormap_idx = params.get('colormap_index', 0)
        self._cv2_colormap: int = COLORMAPS[colormap_idx][0]
        self._min_c: float = 0.0
        self._max_c: float = 0.0
        self._steps: int = 0
        self._gamma: float = float(params.get('gamma', 1.0))
        self._alpha: float = float(params.get('alpha', 1.0))

        # Cached backdrop reference
        self._backdrop_rgb: Optional[np.ndarray] = None
        self._backdrop_bbox: Optional[tuple[int, int, int, int]] = None

        # Precomputed anti-aliased glass geometry & font
        self._card_mask = _make_rounded_mask(CARD_WIDTH, CARD_HEIGHT, CARD_RADIUS)
        self._card_border = _make_rounded_border(
            CARD_WIDTH, CARD_HEIGHT, CARD_RADIUS, (255, 255, 255, 62), stroke=1.0
        )
        self._bar_mask = _make_rounded_mask(BAR_WIDTH, BAR_HEIGHT, BAR_RADIUS)
        self._bar_border = _make_rounded_border(
            BAR_WIDTH, BAR_HEIGHT, BAR_RADIUS, (255, 255, 255, 72), stroke=1.0
        )
        self._font = _load_label_font(size=12)

        # Precomputed top glass sheen (subtle +10 luminance fade over top 42%)
        sheen_h = int(CARD_HEIGHT * 0.42)
        sheen_col = np.zeros((CARD_HEIGHT, 1, 1), dtype=np.float32)
        sheen_col[:sheen_h, 0, 0] = np.linspace(10.0, 0.0, sheen_h, dtype=np.float32)
        self._sheen = sheen_col

        # Foreground cache
        self._fg_cache_key: Optional[tuple] = None
        self._fg_cache_img: Optional[Image.Image] = None

        # Subscribe to pipeline events
        context.event_bus.subscribe('COLORMAP_CHANGED', self._on_colormap_changed)
        context.event_bus.subscribe('METADATA_READY', self._on_hud_data)
        context.event_bus.subscribe('HUD_DRAW', self._on_hud_draw)

    # ------------------------------------------------------------------
    # CanvasOverlay lifecycle overrides
    # ------------------------------------------------------------------

    def show(self, canvas: tk.Canvas) -> None:
        """Display the frosted-glass scale overlay on *canvas*."""
        if self._image_item_id is not None and self._canvas is canvas:
            return

        self._canvas = canvas
        if self._bound_canvas is not canvas:
            canvas.bind("<Configure>", self._on_canvas_resize, add='+')
            self._bound_canvas = canvas

        # Pull latest rendered frame if already available
        rendered = self._context.state.get('rendered_frame')
        if isinstance(rendered, dict):
            self._backdrop_rgb = rendered.get('rgb')
            self._backdrop_bbox = rendered.get('bbox')

        self._update_canvas_image()

    def hide(self) -> None:
        """Remove the frosted-glass overlay from the canvas."""
        if self._image_item_id is not None and self._canvas is not None:
            try:
                self._canvas.delete(self._image_item_id)
            except tk.TclError:
                pass
        self._image_item_id = None
        self._photo = None

    def cleanup(self) -> None:
        """Hide the overlay and unsubscribe from all EventBus events."""
        self.hide()
        self._context.event_bus.unsubscribe('COLORMAP_CHANGED', self._on_colormap_changed)
        self._context.event_bus.unsubscribe('METADATA_READY', self._on_hud_data)
        self._context.event_bus.unsubscribe('HUD_DRAW', self._on_hud_draw)

    @property
    def visible(self) -> bool:
        return self._image_item_id is not None and self._canvas is not None and self._canvas.winfo_exists()

    def _on_canvas_resize(self, _event: tk.Event) -> None:
        if self.visible:
            self._update_canvas_image()

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_colormap_changed(self, cv2_colormap: int) -> None:
        self._cv2_colormap = cv2_colormap
        params = self._context.state.get('params', {})
        self._gamma = float(params.get('gamma', 1.0))
        self._alpha = float(params.get('alpha', 1.0))
        if self.visible:
            self._update_canvas_image()

    def _on_hud_data(self, hud_data: dict) -> None:
        min_raw = hud_data.get('norm_min', float('nan'))
        max_raw = hud_data.get('norm_max', float('nan'))
        self._min_c = to_degrees_c(min_raw)
        self._max_c = to_degrees_c(max_raw)

        gradient_step = hud_data.get('gradient_step', 0.0)
        temp_range = self._max_c - self._min_c
        if gradient_step > 0 and not math.isnan(temp_range) and temp_range > 0:
            self._steps = max(1, round(temp_range / gradient_step))
        else:
            self._steps = 0

        params = self._context.state.get('params', {})
        self._gamma = float(params.get('gamma', 1.0))
        self._alpha = float(params.get('alpha', 1.0))
        # No redraw here: the renderer publishes HUD_DRAW right after this.

    def _on_hud_draw(self, hud_context: dict) -> None:
        rendered_rgb = hud_context.get('rendered_rgb')
        bbox = hud_context.get('bbox')
        if rendered_rgb is not None:
            self._backdrop_rgb = rendered_rgb
            self._backdrop_bbox = bbox
        if self.visible:
            self._update_canvas_image()

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _compute_overlay_rect(self, canvas_w: int, canvas_h: int) -> tuple[int, int, int, int]:
        """Compute overlay top-left and bottom-right corners in canvas coords."""
        cx, cy = self._compute_canvas_xy(canvas_w, canvas_h)
        if self._anchor == 'center':
            ox1 = cx - CARD_WIDTH // 2
            oy1 = cy - CARD_HEIGHT // 2
        else:
            if 'e' in self._anchor:
                ox1 = cx - CARD_WIDTH
            elif 'w' in self._anchor:
                ox1 = cx
            else:
                ox1 = cx - CARD_WIDTH // 2

            if 's' in self._anchor:
                oy1 = cy - CARD_HEIGHT
            elif 'n' in self._anchor:
                oy1 = cy
            else:
                oy1 = cy - CARD_HEIGHT // 2

        return ox1, oy1, ox1 + CARD_WIDTH, oy1 + CARD_HEIGHT

    def _format_labels(self) -> tuple[str, str, str, str]:
        if math.isnan(self._min_c) or math.isnan(self._max_c):
            return ("--°C", "--°C", "--°C", "--°C")
        span = self._max_c - self._min_c
        vals = (
            self._max_c,
            self._min_c + span * (2.0 / 3.0),
            self._min_c + span / 3.0,
            self._min_c,
        )
        return tuple(f"{v:.1f}°C" for v in vals)  # type: ignore[return-value]

    def _build_gradient_bar(self) -> Image.Image:
        """Build the rounded RGBA vertical colormap bar matching pipeline math."""
        ramp = np.arange(256, dtype=np.uint8).reshape(1, 256)
        colored_bgr = cv2.applyColorMap(ramp, self._cv2_colormap)
        colored_rgb = colored_bgr[0, :, ::-1]  # (256, 3) RGB

        t = 1.0 - np.arange(BAR_HEIGHT, dtype=np.float32) / max(BAR_HEIGHT - 1, 1)
        if self._alpha != 1.0:
            t = 0.5 + (t - 0.5) * self._alpha
        if self._gamma != 1.0:
            t = np.power(np.clip(t, 0.0, 1.0), 1.0 / self._gamma)
        if self._steps > 0:
            t = np.round(t * self._steps) / self._steps

        idx = np.clip((t * 255.0).astype(np.int32), 0, 255)
        bar_col = colored_rgb[idx]  # (BAR_HEIGHT, 3)
        bar_rgb = np.repeat(bar_col[:, np.newaxis, :], BAR_WIDTH, axis=1)

        bar_img = Image.fromarray(bar_rgb, mode="RGB").convert("RGBA")
        bar_img.putalpha(self._bar_mask)
        bar_img = Image.alpha_composite(bar_img, self._bar_border)
        return bar_img

    def _get_foreground_layer(self) -> Image.Image:
        """Return cached RGBA foreground (rounded bar + ticks + shadowed labels)."""
        labels = self._format_labels()
        cache_key = (
            self._cv2_colormap,
            self._steps,
            round(self._gamma, 2),
            round(self._alpha, 2),
            labels,
        )
        if cache_key == self._fg_cache_key and self._fg_cache_img is not None:
            return self._fg_cache_img

        fg = Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (0, 0, 0, 0))
        bar_img = self._build_gradient_bar()
        fg.paste(bar_img, (BAR_X, BAR_Y), bar_img)

        draw = ImageDraw.Draw(fg)
        y_positions = (
            BAR_Y + 6,
            BAR_Y + int(round(BAR_HEIGHT / 3.0)),
            BAR_Y + int(round(BAR_HEIGHT * 2.0 / 3.0)),
            BAR_Y + BAR_HEIGHT - 6,
        )
        tick_color = (255, 255, 255, 118)
        shadow_color = (0, 0, 0, 180)
        text_color = (248, 250, 252, 255)

        for label, y in zip(labels, y_positions):
            draw.line([(TICK_X0, y), (TICK_X1, y)], fill=tick_color, width=1)
            # Subtle drop shadow for razor-sharp readability over any tint
            draw.text((TEXT_X, y + 1), label, font=self._font, fill=shadow_color, anchor="lm")
            draw.text((TEXT_X, y), label, font=self._font, fill=text_color, anchor="lm")

        self._fg_cache_key = cache_key
        self._fg_cache_img = fg
        return fg

    def _build_glass_backdrop(
        self,
        backdrop_rgb: Optional[np.ndarray],
        backdrop_bbox: Optional[tuple[int, int, int, int]],
        canvas_size: tuple[int, int],
    ) -> Image.Image:
        """Crop, Gaussian-blur, darken, mask, and rim the frosted-glass background."""
        pad = BLUR_PAD
        padded = np.zeros((CARD_HEIGHT + 2 * pad, CARD_WIDTH + 2 * pad, 3), dtype=np.uint8)

        if backdrop_rgb is not None and backdrop_bbox is not None and backdrop_rgb.ndim == 3:
            cw, ch = canvas_size
            ox1, oy1, _, _ = self._compute_overlay_rect(cw, ch)
            px1, py1 = ox1 - pad, oy1 - pad
            px2, py2 = ox1 + CARD_WIDTH + pad, oy1 + CARD_HEIGHT + pad

            bx1, by1, bx2, by2 = (int(v) for v in backdrop_bbox)
            ix1 = max(px1, bx1)
            iy1 = max(py1, by1)
            ix2 = min(px2, bx2)
            iy2 = min(py2, by2)

            if ix2 > ix1 and iy2 > iy1:
                bh, bw = backdrop_rgb.shape[:2]
                src_x1 = max(0, min(bw, ix1 - bx1))
                src_y1 = max(0, min(bh, iy1 - by1))
                copy_w = min(ix2 - ix1, bw - src_x1)
                copy_h = min(iy2 - iy1, bh - src_y1)
                if copy_w > 0 and copy_h > 0:
                    dst_x1 = ix1 - px1
                    dst_y1 = iy1 - py1
                    padded[dst_y1:dst_y1 + copy_h, dst_x1:dst_x1 + copy_w] = backdrop_rgb[
                        src_y1:src_y1 + copy_h, src_x1:src_x1 + copy_w, :3
                    ]

        blurred = cv2.GaussianBlur(padded, (0, 0), sigmaX=BLUR_SIGMA)
        cropped = blurred[pad:pad + CARD_HEIGHT, pad:pad + CARD_WIDTH].astype(np.float32)

        # Dark cool-slate frosted tint + subtle upper sheen
        tinted = cropped * (1.0 - TINT_OPACITY) + TINT_COLOR * TINT_OPACITY + self._sheen
        tinted_u8 = np.clip(tinted, 0, 255).astype(np.uint8)

        glass = Image.fromarray(tinted_u8, mode="RGB").convert("RGBA")
        glass.putalpha(self._card_mask)
        glass = Image.alpha_composite(glass, self._card_border)
        return glass

    def render_overlay_image(
        self,
        backdrop_rgb: Optional[np.ndarray] = None,
        backdrop_bbox: Optional[tuple[int, int, int, int]] = None,
        canvas_size: Optional[tuple[int, int]] = None,
    ) -> Image.Image:
        """Render the complete RGBA frosted-glass scale overlay image."""
        if canvas_size is None:
            if self._canvas is not None and self._canvas.winfo_exists():
                canvas_size = (max(1, self._canvas.winfo_width()), max(1, self._canvas.winfo_height()))
            else:
                canvas_size = (CARD_WIDTH + 24, CARD_HEIGHT + 24)

        glass = self._build_glass_backdrop(backdrop_rgb, backdrop_bbox, canvas_size)
        fg = self._get_foreground_layer()
        return Image.alpha_composite(glass, fg)

    def _update_canvas_image(self) -> None:
        if self._canvas is None or not self._canvas.winfo_exists():
            return

        cw = max(1, self._canvas.winfo_width())
        ch = max(1, self._canvas.winfo_height())
        composite = self.render_overlay_image(
            backdrop_rgb=self._backdrop_rgb,
            backdrop_bbox=self._backdrop_bbox,
            canvas_size=(cw, ch),
        )
        self._photo = ImageTk.PhotoImage(composite, master=self._canvas)

        cx, cy = self._compute_canvas_xy(cw, ch)
        if self._image_item_id is None:
            self._image_item_id = self._canvas.create_image(
                cx, cy, image=self._photo, anchor=self._anchor
            )
        else:
            self._canvas.coords(self._image_item_id, cx, cy)
            self._canvas.itemconfig(self._image_item_id, image=self._photo)

        self._canvas.tag_raise(self._image_item_id)

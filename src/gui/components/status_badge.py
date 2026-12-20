"""Rounded pill status badge widget (e.g. '● Not Connected', '● Connected')."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from src.gui.icons import get_icon
from src.gui.theme import SIDEBAR_PALETTE

_VARIANTS = {
    "neutral": ("StatusBadgeNeutral", "BADGE_NEUTRAL_DOT"),
    "success": ("StatusBadgeSuccess", "BADGE_OK_DOT"),
    "error": ("StatusBadgeError", "BADGE_ERR_DOT"),
}


class StatusBadge(ttk.Frame):
    """Compact rounded status pill with a colored indicator dot and crisp text."""

    def __init__(self, parent, text: str = "Not Connected", variant: str = "neutral", **kwargs):
        style_prefix, _ = _VARIANTS.get(variant, _VARIANTS["neutral"])
        kwargs.setdefault("style", f"{style_prefix}.TFrame")
        kwargs.setdefault("padding", (9, 3))
        super().__init__(parent, **kwargs)

        self._variant = variant if variant in _VARIANTS else "neutral"
        self._text = text

        self._dot_label = ttk.Label(self, style=f"{style_prefix}.TLabel")
        self._dot_label.pack(side=tk.LEFT, padx=(0, 4))

        self._text_label = ttk.Label(self, text=text, style=f"{style_prefix}.TLabel")
        self._text_label.pack(side=tk.LEFT)

        self.set_status(text, variant=self._variant)

    def set_status(self, text: str, variant: str = "neutral") -> None:
        """Update displayed badge text and color variant."""
        if variant not in _VARIANTS:
            variant = "neutral"
        self._variant = variant
        self._text = text

        style_prefix, dot_key = _VARIANTS[variant]
        self.configure(style=f"{style_prefix}.TFrame")

        dot_img = get_icon(self, "dot", size=7, color=SIDEBAR_PALETTE[dot_key])
        self._dot_label._dot_img = dot_img  # type: ignore[attr-defined]
        self._dot_label.configure(image=dot_img, style=f"{style_prefix}.TLabel")
        self._text_label.configure(text=text, style=f"{style_prefix}.TLabel")

    @property
    def variant(self) -> str:
        return self._variant

    @property
    def text(self) -> str:
        return self._text

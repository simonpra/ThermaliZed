"""Wrapped ttk.Button with variant styling and automatic icon rendering."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Optional

from src.gui.icons import get_icon
from src.gui.theme import SIDEBAR_PALETTE

_VARIANT_STYLES = {
    "secondary": "Secondary.TButton",
    "primary": "Primary.TButton",
    "icon": "Icon.TButton",
    "danger": "Danger.TButton",
}


class Button(ttk.Button):
    """Wrapped ttk.Button supporting ``variant`` and ``icon`` options."""

    def __init__(
        self,
        parent,
        variant: str = "secondary",
        icon: Optional[str] = None,
        icon_size: int = 14,
        **kwargs,
    ):
        self._variant = variant if variant in _VARIANT_STYLES else "secondary"
        self._icon_name = icon
        self._icon_size = icon_size
        self._icon_photo = None
        self._raw_text = kwargs.get("text", "")

        kwargs.setdefault("style", _VARIANT_STYLES[self._variant])
        super().__init__(parent, **kwargs)

        if self._icon_name:
            self._refresh_icon()

    def _is_disabled(self) -> bool:
        try:
            return self.instate(["disabled"])
        except tk.TclError:
            return False

    def _icon_color(self) -> str:
        if self._variant in ("primary", "danger"):
            return "#FFFFFF"
        if self._is_disabled():
            return SIDEBAR_PALETTE["TEXT_DISABLED"]
        return SIDEBAR_PALETTE["TEXT_PRIMARY"]

    def _refresh_icon(self) -> None:
        if not self._icon_name:
            return
        normal_color = "#FFFFFF" if self._variant in ("primary", "danger") else SIDEBAR_PALETTE["TEXT_PRIMARY"]
        disabled_color = "#FFFFFF" if self._variant in ("primary", "danger") else SIDEBAR_PALETTE["TEXT_DISABLED"]

        normal_photo = get_icon(self, self._icon_name, size=self._icon_size, color=normal_color)
        disabled_photo = get_icon(self, self._icon_name, size=self._icon_size, color=disabled_color)
        self._icon_photo = disabled_photo if self._is_disabled() else normal_photo
        self._icon_photo_normal = normal_photo
        self._icon_photo_disabled = disabled_photo

        # Supply explicit disabled image so Tk 8.6 doesn't apply its gray box stipple
        img_spec = (normal_photo, "disabled", disabled_photo)
        if self._raw_text:
            super().configure(image=img_spec, compound=tk.LEFT, text=f"  {self._raw_text}")
        else:
            super().configure(image=img_spec, text="")

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            merged = dict(cnf)
            merged.update(kw)
            cnf = None
            kw = merged

        variant = kw.pop("variant", None)
        icon = kw.pop("icon", None)
        icon_size = kw.pop("icon_size", None)
        if variant is not None and variant in _VARIANT_STYLES:
            self._variant = variant
            kw.setdefault("style", _VARIANT_STYLES[variant])
        if icon is not None:
            self._icon_name = icon
        if icon_size is not None:
            self._icon_size = icon_size
        if "text" in kw:
            self._raw_text = kw["text"]
            if self._icon_name and kw["text"]:
                kw["text"] = f"  {kw['text']}"

        res = super().configure(cnf, **kw) if cnf is not None else super().configure(**kw)
        if self._icon_name and (variant is not None or icon is not None or icon_size is not None or "state" in kw):
            self._refresh_icon()
        return res

    config = configure

    @property
    def variant(self) -> str:
        return self._variant

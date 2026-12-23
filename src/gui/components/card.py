"""Reusable rounded card container for sidebar sections."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional, Union

from src.gui.icons import get_icon
from src.gui.theme import PADDING, SIDEBAR_PALETTE


class CardFrame(ttk.Frame):
    """Rounded white/slate card container styled with ``Card.TFrame``."""

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("style", "Card.TFrame")
        kwargs.setdefault("padding", PADDING["card"])
        super().__init__(parent, **kwargs)
        self.columnconfigure(0, weight=1)

    def add_header(
        self,
        row: int,
        title: str,
        icon: Optional[str] = None,
        right_widget: Optional[Union[tk.Widget, Callable[[ttk.Frame], tk.Widget]]] = None,
        divider: bool = False,
        columnspan: int = 1,
        pady: Optional[tuple[int, int]] = None,
    ) -> ttk.Frame:
        """Place a standardized icon + title header row inside the card.

        Args:
            row: Grid row index.
            title: Bold header title text.
            icon: Optional icon name from :mod:`src.gui.icons`.
            right_widget: Optional widget or factory ``(header_frame) -> widget``
                placed flush-right on the header row.
            divider: If True, places a 1px horizontal divider directly below.
            columnspan: Number of card columns the header spans.
            pady: Vertical padding around the header.

        Returns:
            The header ``ttk.Frame`` instance.
        """
        if pady is None:
            pady = PADDING["card_header"]
        header = ttk.Frame(self, style="CardInner.TFrame")
        header.grid(row=row, column=0, columnspan=columnspan, sticky=tk.EW, pady=pady)
        header.columnconfigure(0, weight=1)

        title_lbl = ttk.Label(
            header,
            text=title,
            style="CardTitle.TLabel",
            anchor=tk.W,
        )
        if icon:
            img = get_icon(self, icon, size=16, color=SIDEBAR_PALETTE["TEXT_PRIMARY"])
            title_lbl._card_icon = img  # type: ignore[attr-defined]
            title_lbl.configure(image=img, compound=tk.LEFT)
            # Small gap between icon and text using unicode/padding shim via tk option?
            # In ttk.Label, text padding is cleanest with a leading thin space when compound=left
            title_lbl.configure(text=f"  {title}")

        title_lbl.grid(row=0, column=0, sticky=tk.W)

        if right_widget is not None:
            rw = right_widget(header) if callable(right_widget) else right_widget
            if rw is not None:
                rw.grid(row=0, column=1, sticky=tk.E, padx=PADDING["card_header_right"])

        if divider:
            line = tk.Frame(header, height=1, bg=SIDEBAR_PALETTE["DIVIDER"], bd=0, highlightthickness=0)
            line.grid(row=1, column=0, columnspan=2, sticky=tk.EW, pady=PADDING["card_header_divider"])

        return header

    def add_divider(
        self,
        row: int,
        columnspan: int = 1,
        pady: Optional[tuple[int, int]] = None,
        below_header: bool = False,
    ) -> tk.Frame:
        """Add a crisp 1px horizontal divider inside the card."""
        if pady is None:
            pady = PADDING["card_divider"]
        line = tk.Frame(self, height=1, bg=SIDEBAR_PALETTE["DIVIDER"], bd=0, highlightthickness=0)
        if below_header:
            # Place directly below header content by packing inside a tiny sibling frame?
            # Avoid conflicting grid row: callers with divider=True should use row+1 if separate,
            # so we simply place a subtle bottom border inside row's header via south-sticky frame.
            line.grid(row=row, column=0, columnspan=columnspan, sticky="swe", pady=(0, max(0, pady[1] - 4)))
        else:
            line.grid(row=row, column=0, columnspan=columnspan, sticky=tk.EW, pady=pady)
        return line

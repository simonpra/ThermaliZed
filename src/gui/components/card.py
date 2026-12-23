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
        self._header_frame: Optional[ttk.Frame] = None
        self._header_divider: Optional[tk.Frame] = None
        self._header_pady: tuple[int, int] = PADDING["card_header"]
        self._chevron_lbl: Optional[ttk.Label] = None
        self._collapsible: bool = False
        self._expanded: bool = True
        self._collapsed_children: list[tk.Widget] = []
        self._initial_collapse_pending: bool = False

    @property
    def is_expanded(self) -> bool:
        """Whether the card body is currently expanded."""
        return self._expanded

    def add_header(
        self,
        row: int,
        title: str,
        icon: Optional[str] = None,
        right_widget: Optional[Union[tk.Widget, Callable[[ttk.Frame], tk.Widget]]] = None,
        divider: bool = True,
        columnspan: int = 1,
        pady: Optional[tuple[int, int]] = None,
        collapsible: bool = True,
        expanded: bool = False,
    ) -> ttk.Frame:
        """Place a standardized uppercase icon + title header row inside the card.

        Args:
            row: Grid row index.
            title: Header title text (automatically uppercased).
            icon: Optional icon name from :mod:`src.gui.icons`.
            right_widget: Optional widget or factory ``(header_frame) -> widget``
                placed flush-right on the header row.
            divider: If True (default), places a 1px horizontal divider directly below.
            columnspan: Number of card columns the header spans.
            pady: Vertical padding around the header.
            collapsible: If True (default), clicking the header toggles the card body.
            expanded: Initial open/closed state when ``collapsible`` is True.

        Returns:
            The header ``ttk.Frame`` instance.
        """
        if pady is None:
            pady = PADDING["card_header"] if (collapsible or divider) else (0, 0)

        self._header_pady = pady
        self._collapsible = collapsible
        self._expanded = True if not collapsible else bool(expanded)
        self._collapsed_children = []
        self._initial_collapse_pending = False

        header = ttk.Frame(self, style="CardInner.TFrame")
        header.grid(row=row, column=0, columnspan=columnspan, sticky=tk.EW, pady=pady)
        header.columnconfigure(0, weight=1)
        self._header_frame = header

        display_title = title.upper()
        title_lbl = ttk.Label(
            header,
            text=display_title,
            style="CardTitle.TLabel",
            anchor=tk.W,
        )
        if icon:
            img = get_icon(self, icon, size=16, color=SIDEBAR_PALETTE["TEXT_PRIMARY"])
            title_lbl._card_icon = img  # type: ignore[attr-defined]
            title_lbl.configure(image=img, compound=tk.LEFT)
            title_lbl.configure(text=f"  {display_title}")

        title_lbl.grid(row=0, column=0, sticky=tk.W)

        if right_widget is not None:
            rw = right_widget(header) if callable(right_widget) else right_widget
            if rw is not None:
                rw.grid(row=0, column=1, sticky=tk.E, padx=PADDING["card_header_right"])

        self._chevron_lbl = None
        if collapsible:
            chevron_lbl = ttk.Label(header, style="CardTitle.TLabel", anchor=tk.E)
            chevron_lbl.grid(row=0, column=2, sticky=tk.E, padx=(PADDING["row_label_x"][1], 0))
            self._chevron_lbl = chevron_lbl
            self._update_chevron()

            for clickable in (header, title_lbl, chevron_lbl):
                clickable.bind("<Button-1>", self._on_header_click, add="+")

        self._header_divider = None
        if divider:
            line = tk.Frame(header, height=1, bg=SIDEBAR_PALETTE["DIVIDER"], bd=0, highlightthickness=0)
            line.grid(row=1, column=0, columnspan=3, sticky=tk.EW, pady=PADDING["card_header_divider"])
            self._header_divider = line

        if collapsible and not self._expanded:
            self._initial_collapse_pending = True
            self.after_idle(self._apply_initial_collapse)

        return header

    def _update_chevron(self) -> None:
        if self._chevron_lbl is None or not self._chevron_lbl.winfo_exists():
            return
        icon_name = "chevron_up" if self._expanded else "chevron_down"
        img = get_icon(self, icon_name, size=12, color=SIDEBAR_PALETTE["TEXT_MUTED"])
        self._chevron_lbl._chevron_icon = img  # type: ignore[attr-defined]
        self._chevron_lbl.configure(image=img)

    def _on_header_click(self, _event: tk.Event) -> None:
        self.toggle()

    def _apply_initial_collapse(self) -> None:
        if self._initial_collapse_pending and self.winfo_exists():
            self.set_expanded(False)

    def toggle(self) -> None:
        """Toggle the card between expanded and collapsed states."""
        if self._collapsible:
            self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool) -> None:
        """Expand or collapse the card body, preserving dynamically hidden widgets."""
        if not self._collapsible:
            return

        self._initial_collapse_pending = False
        target = bool(expanded)
        self._expanded = target

        if not target:
            newly_mapped = [
                w
                for w in self.winfo_children()
                if w is not self._header_frame and w.winfo_manager() == "grid"
            ]
            for w in newly_mapped:
                w.grid_remove()
                if w not in self._collapsed_children:
                    self._collapsed_children.append(w)

            if self._header_divider is not None and self._header_divider.winfo_exists():
                self._header_divider.grid_remove()
            if self._header_frame is not None and self._header_frame.winfo_exists():
                self._header_frame.grid_configure(pady=(0, 0))
        else:
            for w in self._collapsed_children:
                if w.winfo_exists():
                    w.grid()
            self._collapsed_children.clear()

            if self._header_divider is not None and self._header_divider.winfo_exists():
                self._header_divider.grid()
            if self._header_frame is not None and self._header_frame.winfo_exists():
                self._header_frame.grid_configure(pady=self._header_pady)

        self._update_chevron()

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

import sys
import tkinter as tk

import cv2
import numpy as np
import PIL

from src.gui.components import Button, CardFrame, Frame, Label
from src.gui.theme import FONTS, SIDEBAR_PALETTE, get_font_family


def _get_dependency_versions(parent) -> list[tuple[str, str]]:
    """Collect runtime and optional dependency version strings."""
    try:
        tk_version = str(parent.tk.call("info", "patchlevel"))
    except tk.TclError:
        tk_version = str(tk.TkVersion)

    try:
        import pandas
        pandas_version = getattr(pandas, "__version__", "Unknown")
    except ImportError:
        pandas_version = "Not installed"

    try:
        import openpyxl
        openpyxl_version = getattr(openpyxl, "__version__", "Unknown")
    except ImportError:
        openpyxl_version = "Not installed"

    return [
        ("Python:", sys.version.split(' ')[0]),
        ("Tk:", tk_version),
        ("OpenCV:", cv2.__version__),
        ("NumPy:", np.__version__),
        ("Pillow:", PIL.__version__),
        ("pandas:", pandas_version),
        ("openpyxl:", openpyxl_version),
    ]


def show_about_dialog(parent, app_version):
    """Shows the About dialog."""
    about_win = tk.Toplevel(parent)
    about_win.title("About ThermaliZed")
    about_win.configure(bg=SIDEBAR_PALETTE["SIDEBAR_BG"])
    about_win.resizable(False, False)

    # Make it modal and dismissible with Escape
    about_win.transient(parent)
    about_win.grab_set()
    about_win.bind("<Escape>", lambda _e: about_win.destroy())

    card = CardFrame(about_win)
    card.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)

    # Title
    lbl_title = Label(
        card,
        text="ThermaliZed",
        style="CardTitle.TLabel",
        font=(get_font_family(), 16, "bold"),
    )
    lbl_title.pack(pady=(6, 2))

    # Version
    lbl_version = Label(card, text=f"Version {app_version}", style="CardMuted.TLabel")
    lbl_version.pack(pady=0)

    # Author
    lbl_author = Label(card, text="Created by Simon Pra", style="Card.TLabel")
    lbl_author.pack(pady=(10, 0))

    # License
    lbl_license = Label(card, text="MIT License", style="CardMuted.TLabel")
    lbl_license.pack(pady=0)

    # Divider
    tk.Frame(
        card,
        height=1,
        bg=SIDEBAR_PALETTE["DIVIDER"],
        bd=0,
        highlightthickness=0,
    ).pack(fill=tk.X, padx=8, pady=14)

    # Dependencies
    lbl_deps = Label(card, text="System & Dependencies", style="CardBold.TLabel")
    lbl_deps.pack(pady=(0, 8))

    deps_frame = Frame(card, style="CardInner.TFrame")
    deps_frame.pack(fill=tk.X, padx=16)

    for row, (name, ver) in enumerate(_get_dependency_versions(about_win)):
        Label(deps_frame, text=name, style="CardBold.TLabel").grid(
            row=row, column=0, sticky="w", pady=2
        )
        Label(deps_frame, text=ver, style="Card.TLabel", font=FONTS["mono"]).grid(
            row=row, column=1, sticky="e", padx=(24, 0), pady=2
        )

    deps_frame.columnconfigure(1, weight=1)

    # Close button (inside CardFrame so Secondary.TButton outer_bg matches CARD_BG)
    btn_close = Button(card, text="Close", variant="secondary", command=about_win.destroy)
    btn_close.pack(side=tk.BOTTOM, pady=(16, 4))

    # Size and center over parent
    about_win.update_idletasks()
    w = max(360, about_win.winfo_reqwidth())
    h = about_win.winfo_reqheight()
    x = parent.winfo_x() + (parent.winfo_width() - w) // 2
    y = parent.winfo_y() + (parent.winfo_height() - h) // 2
    about_win.geometry(f"{w}x{h}+{x}+{y}")

    return about_win

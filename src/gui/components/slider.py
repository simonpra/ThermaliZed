import tkinter as tk
from tkinter import ttk


class Slider(ttk.Scale):
    """Wrapped ttk.Scale (Slider) for uniform styling and future framework decoupling."""

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("orient", tk.HORIZONTAL)
        kwargs.setdefault("style", "Card.Horizontal.TScale")
        super().__init__(parent, **kwargs)

from tkinter import ttk


class Spinbox(ttk.Spinbox):
    """Wrapped ttk.Spinbox for uniform styling and future framework decoupling."""

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("width", 5)
        kwargs.setdefault("style", "Card.TSpinbox")
        super().__init__(parent, **kwargs)

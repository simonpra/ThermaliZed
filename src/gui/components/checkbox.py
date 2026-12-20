from tkinter import ttk


class Checkbox(ttk.Checkbutton):
    """Wrapped ttk.Checkbutton for uniform styling and future framework decoupling."""

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("style", "Card.TCheckbutton")
        super().__init__(parent, **kwargs)

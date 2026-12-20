from tkinter import ttk


class Label(ttk.Label):
    """Wrapped ttk.Label for uniform styling and future framework decoupling."""

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("style", "Card.TLabel")
        super().__init__(parent, **kwargs)

from tkinter import ttk


class Combobox(ttk.Combobox):
    """Wrapped ttk.Combobox for uniform styling and future framework decoupling."""

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("state", "readonly")
        kwargs.setdefault("style", "Card.TCombobox")
        super().__init__(parent, **kwargs)

import tkinter as tk
from typing import Callable, Optional, Union

from src.gui.components import CardFrame, Frame, Label, LabelSlider
from src.gui.theme import PADDING, pad


class BaseControlFrame(CardFrame):
    """Abstract base class for all sidebar control panel sections.

    Inherits from :class:`CardFrame` so every built-in and third-party plugin
    control panel automatically renders inside a modern rounded card.
    """

    def __init__(self, parent, context=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.parent = parent
        self.context = context if context is not None else getattr(parent, 'context', None)
        if self.context:
            self.params = self.context.state['params']
        self.columnconfigure(0, weight=1)

    def add_section_header(
        self,
        row: int,
        text: str,
        top_pad: int = 0,
        icon: Optional[str] = None,
        right_widget: Optional[Union[tk.Widget, Callable]] = None,
        divider: bool = True,
        columnspan: int = 1,
        collapsible: bool = True,
        expanded: bool = False,
    ):
        """Standardized visual header for grouped card controls."""
        bottom_pad = PADDING["card_header"][1] if (collapsible or divider) else 0
        return self.add_header(
            row=row,
            title=text,
            icon=icon,
            right_widget=right_widget,
            divider=divider,
            columnspan=columnspan,
            pady=(pad(top_pad), bottom_pad),
            collapsible=collapsible,
            expanded=expanded,
        )

    def add_label_slider(
        self,
        row: int,
        label_text: str,
        variable,
        from_,
        to,
        resolution=1.0,
        command=None,
        inline: bool = True,
        label_width: Optional[int] = None,
        columnspan: int = 1,
    ):
        """Create and grid a standardized Label + LabelSlider control.

        Args:
            row: Grid row index.
            label_text: Descriptive text for the slider.
            variable: Tkinter variable to bind.
            from_: Minimum value.
            to: Maximum value.
            resolution: Step size for rounding and the spinbox.
            command: Optional callback when the value changes.
            inline: If True (default), places label, scale, and spinbox on one row.
                If False, stacks the label above the slider row.
            label_width: Optional fixed character width for aligning inline labels.
            columnspan: Number of card columns spanned by this row.
        """
        if inline:
            row_frame = Frame(self, style="CardInner.TFrame")
            row_frame.grid(row=row, column=0, columnspan=columnspan, sticky=tk.EW, pady=PADDING["row_y"])
            row_frame.columnconfigure(0, weight=0)
            row_frame.columnconfigure(1, weight=1)

            lbl_kwargs = {"text": label_text, "style": "Card.TLabel", "anchor": tk.W}
            if label_width is not None:
                lbl_kwargs["width"] = label_width
            Label(row_frame, **lbl_kwargs).grid(row=0, column=0, sticky=tk.W, padx=PADDING["row_label_x"])

            slider = LabelSlider(
                row_frame,
                variable=variable,
                from_=from_,
                to=to,
                resolution=resolution,
                command=command,
            )
            slider.grid(row=0, column=1, sticky=tk.EW)
            return slider

        Label(
            self,
            text=label_text,
            style="Card.TLabel",
            anchor=tk.W,
        ).grid(row=row, column=0, columnspan=columnspan, sticky=tk.W, pady=(2, 2))

        slider = LabelSlider(
            self,
            variable=variable,
            from_=from_,
            to=to,
            resolution=resolution,
            command=command,
        )
        slider.grid(row=row + 1, column=0, columnspan=columnspan, sticky=tk.EW, pady=(0, 2))
        return slider

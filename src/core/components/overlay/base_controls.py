import tkinter as tk
from typing import Optional

from .canvas_overlay import CanvasOverlay
from src.core.components.controls.base import BaseControlFrame
from src.gui.components import Checkbox


class BaseOverlayControl(BaseControlFrame):
    """
    Base class for sidebar panels that manage a :class:`CanvasOverlay`.

    Responsibilities
    ----------------
    - Creates a "Show <title>" checkbutton bound to a ``tk.BooleanVar``.
    - Acquires the renderer canvas lazily via
      ``context.get_service('renderer_canvas')``.
    - Keeps ``context.state['params'][param_key]`` in sync with the
      checkbox so the value is available for future save/load of params.
    - Calls :meth:`_build_controls` **after** the checkbutton so subclasses
      can append their own widgets without touching ``__init__``.

    Parameters
    ----------
    parent:
        Parent Tkinter widget.
    context:
        Application ``AppContext`` instance.
    overlay:
        A :class:`CanvasOverlay` (or subclass) that this panel controls.
    title:
        Human-readable name used in the checkbox label ("Show <title>").
    param_key:
        Key in ``context.state['params']`` where visibility is stored.
        Registered with a default of ``False`` if absent.
    icon:
        Optional icon name passed to :meth:`add_section_header`.
    """

    def __init__(
        self,
        parent,
        context,
        overlay: CanvasOverlay,
        title: str,
        param_key: str,
        icon: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(parent, context=context, **kwargs)
        self._overlay = overlay
        self._param_key = param_key
        self._canvas: Optional[tk.Canvas] = None

        # Register the key in params if not present yet.
        if param_key not in self.params:
            self.params[param_key] = False

        # Initialise the BooleanVar from whatever is currently in params.
        self.overlay_visible = tk.BooleanVar(value=bool(self.params[param_key]))

        row = 0
        single_checkbox = type(self)._build_controls is BaseOverlayControl._build_controls
        if single_checkbox:
            self.add_section_header(
                row,
                title,
                icon=icon,
                right_widget=lambda h: Checkbox(
                    h,
                    text="Show",
                    variable=self.overlay_visible,
                    command=self._toggle_overlay,
                ),
                divider=False,
                collapsible=False,
            )
            self.current_row = row + 1
        else:
            self.add_section_header(row, f"{title} Controls", icon=icon)
            row += 1

            Checkbox(
                self,
                text=f"Show {title}",
                variable=self.overlay_visible,
                command=self._toggle_overlay,
            ).grid(row=row, column=0, sticky=tk.W, pady=(2, 4), padx=0)
            row += 1
            self.current_row = row

        # Schedule _toggle_overlay to set the initial state of the overlay
        # using Tkinter native method after_idle wich fires
        # once the main loop starts, ensuring the canvas is available
        self._init_idle_id: Optional[str] = None
        if self.params[param_key]:
            self._init_idle_id = self.after_idle(self._toggle_overlay)

        # Let subclasses add their own widgets below the checkbutton.
        self._build_controls()

    # ------------------------------------------------------------------
    # Override in subclasses
    # ------------------------------------------------------------------

    def _build_controls(self) -> None:
        """Add feature-specific widgets below the visibility checkbutton.

        Called automatically at the end of ``__init__``.  Override in
        subclasses — no need to call ``super()._build_controls()``.
        """

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_canvas(self) -> Optional[tk.Canvas]:
        """Return the renderer canvas, resolving it lazily if needed."""
        if not self._canvas:
            self._canvas = self.context.get_service('renderer_canvas')
        return self._canvas

    def _toggle_overlay(self) -> None:
        """Called when the user clicks the visibility checkbutton."""
        self._init_idle_id = None
        if not self.winfo_exists():
            return

        canvas = self._get_canvas()
        if canvas is None:
            self.context.event_bus.publish('LOG_MESSAGE', "Error: Renderer canvas not found.")
            self.overlay_visible.set(False)
            return

        visible = self.overlay_visible.get()
        # Persist to params so future save/load can restore the value.
        self.params[self._param_key] = visible

        if visible:
            self._overlay.show(canvas)
            self.context.event_bus.publish('LOG_MESSAGE', "Overlay shown.")
        else:
            self._overlay.hide()
            self.context.event_bus.publish('LOG_MESSAGE', "Overlay hidden.")

    def cleanup(self) -> None:
        """Cancel pending idle init and clean up the managed overlay."""
        if self._init_idle_id is not None:
            try:
                self.after_cancel(self._init_idle_id)
            except tk.TclError:
                pass
            self._init_idle_id = None

        if hasattr(self._overlay, 'cleanup'):
            self._overlay.cleanup()
        else:
            self._overlay.hide()

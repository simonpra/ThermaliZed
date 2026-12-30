"""Open snapshots and recordings dropped on the thermal image.

Needs the ``tkinterdnd2`` package. Without it, the app works as before.
"""
from __future__ import annotations

import logging
import os
import tkinter as tk

logger = logging.getLogger(__name__)

REQUESTS = {
    '.npz': 'LOAD_SNAPSHOT_REQUEST',
    '.csv': 'LOAD_SNAPSHOT_REQUEST',
    '.xlsx': 'LOAD_SNAPSHOT_REQUEST',
    '.trv': 'LOAD_RECORDING_REQUEST',
}


def enable_file_drop(canvas: tk.Misc, context) -> bool:
    """Accept files dropped on ``canvas``. Return False if this is not possible."""
    try:
        from tkinterdnd2 import COPY, DND_FILES, TkinterDnD
        TkinterDnD.require(canvas.winfo_toplevel())
        canvas.drop_target_register(DND_FILES)
    except (ImportError, RuntimeError, tk.TclError) as e:
        logger.info("Drag and drop is not available: %s", e)
        return False

    def on_drop(event):
        paths = canvas.tk.splitlist(event.data)
        # Answer first: the file manager waits for this function to return.
        canvas.after_idle(open_dropped_files, context, paths)
        return COPY

    canvas.dnd_bind('<<Drop>>', on_drop)
    return True


def open_dropped_files(context, paths) -> None:
    """Open the first supported file. Only one image can be shown at a time."""
    path = next((p for p in paths if _extension(p) in REQUESTS and os.path.isfile(p)), None)
    if path is None:
        context.event_bus.publish(
            'LOG_MESSAGE', f"Cannot open this. Drop one of these files: {', '.join(REQUESTS)}."
        )
        return
    context.event_bus.publish(REQUESTS[_extension(path)], path)
    if len(paths) > 1:
        context.event_bus.publish(
            'LOG_MESSAGE', f"Opened only {os.path.basename(path)}: one file at a time."
        )


def _extension(path: str) -> str:
    return os.path.splitext(path)[1].lower()

"""Cross-platform writable user data directory resolution.

Avoids writing next to ``sys.executable`` in frozen bundles (e.g. macOS ``.app``
bundles or Windows ``Program Files`` installs), where the install directory is
typically read-only.
"""
from __future__ import annotations

import os
import sys

APP_NAME = "ThermaliZed"


def get_source_root() -> str:
    """Return the repository root directory for unfrozen source checkouts."""
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def get_user_data_dir(*, ensure_exists: bool = False) -> str:
    """Return the writable user data directory for ThermaliZed.

    Resolution precedence:
      1. ``THERMALIZED_DATA_DIR`` environment variable (if non-empty).
      2. ``THERMALIZED_PORTABLE`` set to ``1``, ``true``, or ``yes``:
         directory containing ``sys.executable`` when frozen, else source root.
      3. OS-standard per-user writable directory:
         - macOS: ``~/Library/Application Support/ThermaliZed``
         - Windows: ``%APPDATA%\\ThermaliZed`` (fallback ``~/AppData/Roaming/ThermaliZed``)
         - Linux / POSIX: ``$XDG_CONFIG_HOME/thermalized`` (fallback ``~/.config/thermalized``)
    """
    override = os.environ.get("THERMALIZED_DATA_DIR", "").strip()
    if override:
        path = os.path.abspath(os.path.expanduser(override))
    elif os.environ.get("THERMALIZED_PORTABLE", "").strip().lower() in ("1", "true", "yes"):
        if getattr(sys, "frozen", False):
            path = os.path.dirname(os.path.abspath(sys.executable))
        else:
            path = get_source_root()
    elif sys.platform == "darwin":
        path = os.path.expanduser(f"~/Library/Application Support/{APP_NAME}")
    elif sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "").strip() or os.path.expanduser("~/AppData/Roaming")
        path = os.path.join(appdata, APP_NAME)
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME", "").strip() or os.path.expanduser("~/.config")
        path = os.path.join(xdg, APP_NAME.lower())

    path = os.path.abspath(path)
    if ensure_exists:
        os.makedirs(path, exist_ok=True)
    return path


def get_user_plugins_dir() -> str:
    """Return the folder where users can put their own plugins (it may not exist yet)."""
    return os.path.join(get_user_data_dir(), "plugins")

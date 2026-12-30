"""Logging setup: one rotating file in the user data folder, plus stderr when there is one.

Modules use ``logger = logging.getLogger(__name__)``. Messages meant for the user go
through the ``LOG_MESSAGE`` event, which ``AppContext`` also copies to the log file.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import threading
import time

from src.utils.paths import get_user_data_dir

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 2
REPEAT_WINDOW_S = 10.0


class RepeatFilter(logging.Filter):
    """Let an identical warning or error through once per window.

    Frame code runs 30 times per second, so one fault would otherwise flood the log.
    """

    def __init__(self, window_s: float = REPEAT_WINDOW_S) -> None:
        super().__init__()
        self._window_s = window_s
        self._last_seen: dict[tuple, float] = {}

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno < logging.WARNING:
            return True
        now = time.monotonic()
        if len(self._last_seen) > 200:
            self._last_seen = {
                key: seen for key, seen in self._last_seen.items()
                if now - seen < self._window_s
            }
        key = (record.name, record.lineno, record.getMessage())
        last = self._last_seen.get(key)
        if last is not None and now - last < self._window_s:
            return False
        self._last_seen[key] = now
        return True


def get_log_path() -> str:
    return os.path.join(get_user_data_dir(), "logs", "thermalized.log")


def setup_logging(debug: bool = False) -> None:
    """Send the ``src``/``plugins`` logs and all uncaught exceptions to the log file."""
    root = logging.getLogger()
    root.setLevel(logging.INFO)  # third-party libraries stay quiet, even with --debug
    for name in ("src", "plugins"):
        logging.getLogger(name).setLevel(logging.DEBUG if debug else logging.INFO)

    handlers: list[logging.Handler] = []
    if sys.stderr is not None:  # None in the packaged Windows app
        handlers.append(logging.StreamHandler())
    file_error = None
    try:
        path = get_log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        ))
    except OSError as e:  # read-only or full disk: the app must still start
        file_error = e

    for handler in handlers:
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        handler.addFilter(RepeatFilter())
        root.addHandler(handler)

    sys.excepthook = _log_uncaught
    threading.excepthook = _log_uncaught_in_thread
    if file_error is not None:
        logging.getLogger(__name__).warning("No log file: %s", file_error)


def _log_uncaught(exc_type, exc, tb) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    logging.getLogger(__name__).critical("Uncaught exception", exc_info=(exc_type, exc, tb))


def _log_uncaught_in_thread(args) -> None:
    if args.exc_type is SystemExit:
        return
    logging.getLogger(__name__).error(
        "Uncaught exception in thread %s", args.thread.name if args.thread else "?",
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )

"""``--smoke-test``: check that the app starts, loads its plugins, draws frames and closes.

CI runs it on the packaged apps. It uses the simulated camera, never a real one.
"""
from __future__ import annotations

import logging
import time

from src.gui.app import ThermalApp

logger = logging.getLogger(__name__)

RUN_S = 3.0
TIMEOUT_S = 30.0
MIN_IMAGES = 10


class _ErrorCollector(logging.Handler):
    """The event bus logs plugin errors and carries on: they must fail the test."""

    def __init__(self) -> None:
        super().__init__(logging.ERROR)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def run_smoke_test(run_s: float = RUN_S, timeout_s: float = TIMEOUT_S) -> int:
    """Return 0 if the app drew images without any error, 1 otherwise."""
    errors = _ErrorCollector()
    logging.getLogger().addHandler(errors)
    images = 0

    def count_image(_hud_context) -> None:
        nonlocal images
        images += 1

    try:
        app = ThermalApp(simulate=True)
        app.context.event_bus.subscribe('HUD_DRAW', count_image)
        started = time.monotonic()

        def check() -> None:
            elapsed = time.monotonic() - started
            if elapsed > timeout_s or (elapsed > run_s and images >= MIN_IMAGES):
                app._on_closing()
            else:
                app.after(100, check)

        app.after(100, check)
        app.mainloop()
    finally:
        logging.getLogger().removeHandler(errors)

    problems = list(dict.fromkeys(errors.messages))
    if images < MIN_IMAGES:
        problems.append(f"only {images} image(s) drawn")
    if problems:
        logger.error("Smoke test failed: %s", "; ".join(problems))
        return 1
    logger.info("Smoke test passed: %d images drawn", images)
    return 0

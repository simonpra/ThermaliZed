import argparse
import logging
import os
import sys

# OpenCV reads these once, when the first module imports cv2. Keep them above the src imports.
os.environ.setdefault("OPENCV_LOG_LEVEL", "FATAL")
# Windows: with hardware transforms, some webcams take several seconds per setting.
# The app needs raw frames, so it has no use for them.
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")

from src.utils.log import get_log_path, setup_logging

logger = logging.getLogger("src.main")


def _show_startup_error(error):
    """The packaged app has no console, so a dialog is the only thing the user can see."""
    try:
        from tkinter import messagebox
        messagebox.showerror(
            "ThermaliZed could not start",
            f"{type(error).__name__}: {error}\n\nDetails are in the log file:\n{get_log_path()}",
        )
    except Exception:  # Tk itself may be what failed
        logger.exception("Could not show the error dialog")


def main() -> int:
    parser = argparse.ArgumentParser(description='ThermaliZed - Thermal Camera Viewer')
    parser.add_argument('--debug', action='store_true', help='Write detailed messages to the log')
    parser.add_argument('--simulate', action='store_true', help='Use a simulated camera (no hardware needed)')
    parser.add_argument('--smoke-test', action='store_true',
                        help='Run with the simulated camera for a few seconds, then exit '
                             'with 0 if everything worked, 1 otherwise')
    args = parser.parse_args()
    setup_logging(debug=args.debug)

    try:
        if args.smoke_test:
            from src.gui.smoke_test import run_smoke_test
            return run_smoke_test()

        from src.gui.app import ThermalApp
        ThermalApp(simulate=args.simulate).mainloop()
        return 0
    except Exception as e:
        logger.critical("The application stopped", exc_info=True)
        if not args.smoke_test:
            _show_startup_error(e)
        return 1


if __name__ == '__main__':
    sys.exit(main())

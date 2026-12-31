"""Run the GUI tests in the background on macOS. Import this before the first ``tk.Tk()``.

Tk turns every process that opens a window into a regular app: it gets a Dock icon and
takes the focus. macOS has no virtual display like Xvfb, so the windows are still created
and drawn, but the process stays a background one and its windows are transparent.
Nothing changes on the other systems.
"""
import ctypes
import sys
import tkinter as tk

_BACKGROUND_ONLY = 2  # both NSApplicationActivationPolicyProhibited and the process type


class _ProcessSerialNumber(ctypes.Structure):
    _fields_ = [("high", ctypes.c_uint32), ("low", ctypes.c_uint32)]


def _stay_in_background():
    import objc
    from AppKit import NSApplication

    # Python itself can start as a regular app. NSApplication cannot change that here:
    # Tk needs to be the one that creates the shared instance.
    services = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
    current_process = _ProcessSerialNumber(0, 2)
    services.TransformProcessType(ctypes.byref(current_process), ctypes.c_uint32(_BACKGROUND_ONLY))

    original = NSApplication.instanceMethodForSelector_(b"setActivationPolicy:")

    def setActivationPolicy_(self, _policy):
        return original(self, _BACKGROUND_ONLY)

    objc.classAddMethods(NSApplication, [
        objc.selector(setActivationPolicy_, selector=b"setActivationPolicy:", signature=b"Z@:q"),
    ])


def _make_transparent(window_class):
    original = window_class.__init__

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.attributes("-alpha", 0.0)

    window_class.__init__ = __init__


if sys.platform == "darwin":
    try:
        _stay_in_background()
    except ImportError:  # no PyObjC: the tests work, but they take the focus
        pass
    _make_transparent(tk.Tk)
    _make_transparent(tk.Toplevel)

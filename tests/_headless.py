"""Set up the GUI tests. Import this before the first ``tk.Tk()``.

On macOS, it runs them in the background. Tk turns every process that opens a window into
a regular app: it gets a Dock icon and takes the focus. There is no virtual display like
Xvfb, so the windows are still created and drawn, but the process stays a background one
and its windows are transparent. Clicks go through them: otherwise a click of the user
could land in a test instead of the app below.

On every system, it keeps the garbage collector in the main thread. Tests leave many closed
windows behind, and Tk aborts the process if a worker thread is the one that deletes them.
"""
import ctypes
import gc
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


def _let_clicks_through(_event):
    try:
        from AppKit import NSApplication
    except ImportError:
        return
    for window in NSApplication.sharedApplication().windows():
        window.setIgnoresMouseEvents_(True)


def _hide(window):
    window.attributes("-alpha", 0.0)
    window.bind("<Map>", _let_clicks_through, add="+")


def _after_init(window_class, action):
    original = window_class.__init__

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        action(self)

    window_class.__init__ = __init__


gc.disable()
_after_init(tk.Tk, lambda _window: gc.collect())

if sys.platform == "darwin":
    try:
        _stay_in_background()
    except ImportError:  # no PyObjC: the tests work, but they take the focus
        pass
    _after_init(tk.Tk, _hide)
    _after_init(tk.Toplevel, _hide)

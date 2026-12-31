"""Unit tests for the themed About dialog, HudOverlay, and PlaybackOverlay."""

from __future__ import annotations

import builtins
import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.core.components.hud import (
    HUD_BG,
    HUD_BORDER,
    HUD_FG,
    HudOverlay,
    PluginClass as HudPlugin,
)
from src.core.components.recorder.ui import PlaybackOverlay
from src.core.events import EventBus
from src.gui.about import show_about_dialog
from src.gui.components import CardFrame
from src.gui.theme import FONTS, SIDEBAR_PALETTE, apply_theme
import tests._headless  # noqa: F401


def _has_tk_display() -> bool:
    try:
        probe = tk.Tk()
        probe.withdraw()
        probe.destroy()
        return True
    except tk.TclError:
        return False


_HAS_TK_DISPLAY = _has_tk_display()


def _collect_texts(widget: tk.Widget) -> list[str]:
    texts: list[str] = []
    for child in widget.winfo_children():
        try:
            text = str(child.cget("text"))
        except tk.TclError:
            text = ""
        if text:
            texts.append(text)
        texts.extend(_collect_texts(child))
    return texts


def _is_zero_padding(value) -> bool:
    if isinstance(value, (tuple, list)):
        return all(str(v) in ("0", "0.0", "") for v in value)
    text = str(value).strip()
    return text == "" or all(part in ("0", "0.0") for part in text.split())


def _font_matches(widget: tk.Misc, expected_spec: tuple) -> bool:
    actual = tkfont.Font(widget, font=widget.cget("font")).actual()
    expected = tkfont.Font(widget, font=expected_spec).actual()
    return (
        actual.get("family") == expected.get("family")
        and actual.get("size") == expected.get("size")
    )


def _make_context() -> SimpleNamespace:
    event_bus = EventBus()
    services = {}
    return SimpleNamespace(
        state={'params': {}},
        event_bus=event_bus,
        register_service=lambda name, svc: services.__setitem__(name, svc),
        get_service=lambda name, default=None: services.get(name, default),
    )


@unittest.skipUnless(_HAS_TK_DISPLAY, "Tk display not available")
class TestAboutAndOverlays(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        apply_theme(self.root, mode="light")

    def tearDown(self):
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def test_about_dialog_light_and_dark_themes(self):
        expected_deps = ("Python:", "Tk:", "OpenCV:", "NumPy:", "Pillow:", "openpyxl:")
        for mode in ("light", "dark"):
            with self.subTest(mode=mode):
                apply_theme(self.root, mode=mode)
                win = show_about_dialog(self.root, "1.2.3-test")
                try:
                    self.root.update_idletasks()
                    self.assertEqual(win.cget("bg"), SIDEBAR_PALETTE["SIDEBAR_BG"])

                    cards = [w for w in win.winfo_children() if isinstance(w, CardFrame)]
                    self.assertEqual(len(cards), 1)

                    texts = _collect_texts(win)
                    for dep in expected_deps:
                        self.assertIn(dep, texts)
                    self.assertIn("Version 1.2.3-test", texts)
                finally:
                    if win.winfo_exists():
                        win.destroy()

    def test_about_dialog_optional_deps_not_installed(self):
        real_import = builtins.__import__

        def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "openpyxl":
                raise ImportError(f"Blocked {name}")
            return real_import(name, globals, locals, fromlist, level)

        with patch("builtins.__import__", side_effect=fake_import):
            win = show_about_dialog(self.root, "0.2.3-alpha")
            try:
                self.root.update_idletasks()
                texts = _collect_texts(win)
                self.assertEqual(texts.count("Not installed"), 1)
            finally:
                if win.winfo_exists():
                    win.destroy()

    def test_about_dialog_escape_closes_window(self):
        self.root.deiconify()
        win = show_about_dialog(self.root, "0.2.3-alpha")
        self.root.update()
        self.assertTrue(win.winfo_exists())

        win.focus_force()
        win.event_generate("<Escape>")
        self.root.update()
        self.assertFalse(win.winfo_exists())

    def test_hud_overlay_styling_and_updates(self):
        canvas = tk.Canvas(self.root, width=320, height=240)
        canvas.pack()
        overlay = HudOverlay()
        overlay.show(canvas)
        self.root.update_idletasks()
        try:
            outer = overlay.overlay_frame
            self.assertIsNotNone(outer)
            self.assertTrue(_is_zero_padding(outer.cget("padding")))

            inner_frames = [w for w in outer.winfo_children() if isinstance(w, tk.Frame)]
            self.assertEqual(len(inner_frames), 1)
            inner = inner_frames[0]
            self.assertEqual(inner.cget("bg"), HUD_BG)
            self.assertEqual(inner.cget("highlightbackground"), HUD_BORDER)
            self.assertEqual(str(inner.cget("highlightthickness")), "1")

            lbl_fps = overlay._labels["fps"]
            self.assertIsInstance(lbl_fps, tk.Label)
            self.assertEqual(lbl_fps.cget("bg"), HUD_BG)
            self.assertEqual(lbl_fps.cget("fg"), HUD_FG)
            self.assertTrue(_font_matches(lbl_fps, FONTS["mono"]))

            overlay.update({
                "fps": 29.5,
                "min_raw": 19000,
                "max_raw": 19500,
                "min_c": float("nan"),
                "gamma": 1.4,
            })
            self.assertEqual(lbl_fps.cget("text"), "FPS: 29.5")
            self.assertEqual(overlay._labels["min_raw"].cget("text"), "Raw: 19000 – 19500")
            self.assertEqual(overlay._labels["min_c"].cget("text"), "")
            self.assertEqual(overlay._labels["gamma"].cget("text"), "Texture: 1.4")

            # Destroyed label is skipped cleanly
            overlay._labels["blur"].destroy()
            overlay.update({"blur": 3})
        finally:
            overlay.hide()

    def test_hud_plugin_on_unload_unsubscribes_and_hides_overlay(self):
        canvas = tk.Canvas(self.root, width=320, height=240)
        canvas.pack()
        ctx = _make_context()
        ctx.register_service("renderer_canvas", canvas)

        plugin = HudPlugin()
        plugin.on_load(ctx)
        ui = plugin.get_ui(self.root, "left_sidebar")
        self.assertIsNotNone(ui)

        plugin._overlay.show(canvas)
        self.assertTrue(plugin._overlay.visible)
        self.assertIn(ui._on_metadata, ctx.event_bus._listeners.get("METADATA_READY", []))

        plugin.on_unload(ctx)
        self.assertNotIn(ui._on_metadata, ctx.event_bus._listeners.get("METADATA_READY", []))
        self.assertFalse(plugin._overlay.visible)

    def test_playback_overlay_styling_and_export_exclusion(self):
        canvas = tk.Canvas(self.root, width=320, height=240)
        canvas.pack()
        overlay = PlaybackOverlay(controller=SimpleNamespace(player=None))
        overlay.show(canvas)
        self.root.update_idletasks()
        try:
            outer = overlay.overlay_frame
            self.assertIsNotNone(outer)
            self.assertTrue(getattr(outer, "_exclude_from_export", False))
            self.assertTrue(_is_zero_padding(outer.cget("padding")))

            bars = [w for w in outer.winfo_children() if isinstance(w, tk.Frame)]
            self.assertEqual(len(bars), 1)
            bar = bars[0]
            self.assertEqual(bar.cget("bg"), "#141923")
            self.assertEqual(bar.cget("highlightbackground"), "#334155")
            self.assertEqual(str(bar.cget("highlightthickness")), "1")

            self.assertEqual(overlay.lbl_frame_counter.cget("bg"), "#141923")
            self.assertEqual(overlay.lbl_frame_counter.cget("fg"), "#E2E8F0")
            self.assertTrue(_font_matches(overlay.lbl_frame_counter, FONTS["mono"]))
        finally:
            overlay.hide()


if __name__ == "__main__":
    unittest.main()

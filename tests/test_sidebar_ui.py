"""Unit and smoke tests for the redesigned sidebar UI, theme, icons, console, and scrolling."""

from __future__ import annotations

import os
import sys
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import tests._headless  # noqa: F401
from tests._isolation import use_temp_data_dir
from src.gui.components import (
    Button,
    CardFrame,
    ScrollableFrame,
    StatusBadge,
)
from src.gui.components.scrollable_frame import _dispatch_root_mousewheel
from src.gui.components.button_icon import ICONS as BUTTON_ICONS, ButtonIcon
from src.gui.icons import AVAILABLE_ICONS, get_icon
from src.gui.theme import (
    BASE_PADDING,
    DARK_PALETTE,
    LIGHT_PALETTE,
    PADDING,
    PADDING_SIZE,
    SIDEBAR_PALETTE,
    apply_theme,
    detect_system_theme,
    pad,
    set_padding_size,
)
from src.core.components.console import ConsoleFrame


def _has_tk_display() -> bool:
    try:
        probe = tk.Tk()
        probe.withdraw()
        probe.destroy()
        return True
    except tk.TclError:
        return False


_HAS_TK_DISPLAY = _has_tk_display()


def _make_root() -> tk.Tk:
    root = tk.Tk()
    root.withdraw()
    apply_theme(root)
    return root


class TestSystemTheme(unittest.TestCase):
    def test_palettes_have_matching_keys(self):
        self.assertEqual(set(LIGHT_PALETTE), set(DARK_PALETTE))

    def test_dark_palette_uses_dark_backgrounds(self):
        self.assertEqual(DARK_PALETTE["SIDEBAR_BG"], "#111827")
        self.assertEqual(DARK_PALETTE["CARD_BG"], "#1F2937")
        self.assertNotEqual(DARK_PALETTE["TEXT_PRIMARY"], DARK_PALETTE["CARD_BG"])

    def test_macos_dark_detection(self):
        completed = SimpleNamespace(
            returncode=0,
            stdout="Dark\n",
        )
        with patch.object(sys, "platform", "darwin"), patch(
            "src.gui.theme.subprocess.run",
            return_value=completed,
        ):
            self.assertEqual(detect_system_theme(), "dark")

    def test_macos_light_detection(self):
        completed = SimpleNamespace(
            returncode=0,
            stdout="Light\n",
        )
        with patch.object(sys, "platform", "darwin"), patch(
            "src.gui.theme.subprocess.run",
            return_value=completed,
        ):
            self.assertEqual(detect_system_theme(), "light")

    def test_linux_environment_dark_hint(self):
        with patch.object(sys, "platform", "linux"), patch.dict(
            os.environ,
            {"GTK_THEME": "Adwaita:dark"},
            clear=False,
        ):
            self.assertEqual(detect_system_theme(), "dark")

    def test_linux_light_fallback(self):
        with patch.object(sys, "platform", "linux"), patch.dict(
            os.environ,
            {
                "GTK_THEME": "",
                "QT_STYLE_OVERRIDE": "",
                "COLOR_SCHEME": "",
            },
            clear=True,
        ), patch(
            "src.gui.theme.subprocess.run",
            return_value=SimpleNamespace(returncode=1, stdout=""),
        ):
            self.assertEqual(detect_system_theme(), "light")


class TestPaddingSystem(unittest.TestCase):
    def setUp(self):
        self._orig_size = PADDING_SIZE

    def tearDown(self):
        set_padding_size(self._orig_size)

    def test_lg_matches_baseline_exact(self):
        set_padding_size("lg")
        for key, base_val in BASE_PADDING.items():
            self.assertEqual(PADDING[key], base_val)

    def test_md_is_half_of_lg_and_sm_is_half_of_md(self):
        self.assertEqual(pad(12, size="lg"), 12)
        self.assertEqual(pad(12, size="md"), 6)
        self.assertEqual(pad(12, size="sm"), 3)

        self.assertEqual(pad((12, 8), size="lg"), (12, 8))
        self.assertEqual(pad((12, 8), size="md"), (6, 4))
        self.assertEqual(pad((12, 8), size="sm"), (3, 2))

        set_padding_size("md")
        self.assertEqual(PADDING["card"], pad(BASE_PADDING["card"], size="md"))
        self.assertEqual(PADDING["sidebar_card_gap"], pad(BASE_PADDING["sidebar_card_gap"], size="md"))

        set_padding_size("sm")
        self.assertEqual(PADDING["card"], pad(BASE_PADDING["card"], size="sm"))
        self.assertEqual(PADDING["sidebar_card_gap"], pad(BASE_PADDING["sidebar_card_gap"], size="sm"))

    def test_invalid_padding_size_raises(self):
        with self.assertRaises(ValueError):
            set_padding_size("xl")
        with self.assertRaises(ValueError):
            pad(8, size="tiny")


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestThemeAndIcons(unittest.TestCase):
    def setUp(self):
        self.root = _make_root()

    def tearDown(self):
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def test_apply_theme_idempotent(self):
        count_before = len(getattr(self.root, "_thermalized_theme_images", []))
        apply_theme(self.root)
        count_after = len(getattr(self.root, "_thermalized_theme_images", []))
        self.assertEqual(count_before, count_after)
        self.assertGreater(count_after, 0)

    def test_all_icons_render_and_cache(self):
        for name in AVAILABLE_ICONS:
            img1 = get_icon(self.root, name, size=16, color=SIDEBAR_PALETTE["TEXT_PRIMARY"])
            img2 = get_icon(self.root, name, size=16, color=SIDEBAR_PALETTE["TEXT_PRIMARY"])
            self.assertIs(img1, img2, f"Icon {name!r} should be cached")
            self.assertEqual(img1.width(), 16)
            self.assertEqual(img1.height(), 16)

    def test_button_icons_are_images_without_svg_support(self):
        """Emoji characters instead of images can crash the app on Linux."""
        photo_image = tk.PhotoImage

        def without_svg(*args, **kwargs):
            if kwargs.get("format") == "svg":
                raise tk.TclError('image format "svg" is not supported')
            return photo_image(*args, **kwargs)

        with patch("src.gui.components.button_icon.tk.PhotoImage", without_svg):
            for name in BUTTON_ICONS:
                with self.subTest(name):
                    button = ButtonIcon(self.root, icon_name=name, size=24)
                    self.assertTrue(button.cget("image"))
                    self.assertEqual(button.cget("text"), "")

    def test_unknown_icon_raises(self):
        with self.assertRaises(ValueError):
            get_icon(self.root, "does-not-exist")

    def test_status_badge_transitions(self):
        badge = StatusBadge(self.root, text="Not Connected", variant="neutral")
        self.assertEqual(badge.variant, "neutral")
        self.assertEqual(badge.text, "Not Connected")

        badge.set_status("Connected", variant="success")
        self.assertEqual(badge.variant, "success")
        self.assertEqual(badge.text, "Connected")

        badge.set_status("Error", variant="error")
        self.assertEqual(badge.variant, "error")
        self.assertEqual(badge.text, "Error")

    def test_button_variants_and_disabled_icon(self):
        btn = Button(self.root, text="Load", variant="secondary", icon="folder")
        self.assertEqual(btn.variant, "secondary")
        normal_photo = btn._icon_photo
        self.assertIsNotNone(normal_photo)

        btn.configure(state=tk.DISABLED)
        disabled_photo = btn._icon_photo
        self.assertIsNot(normal_photo, disabled_photo)

        btn.configure(text="Disconnect", variant="danger", state=tk.NORMAL)
        self.assertEqual(btn.variant, "danger")
        self.assertIsNotNone(btn._icon_photo)


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestScrollableFrame(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry("360x300+0+0")
        apply_theme(self.root)

    def tearDown(self):
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def _populate_tall(self, sf: ScrollableFrame, count: int = 12):
        child_labels = []
        for i in range(count):
            card = CardFrame(sf.scrollable_content)
            card.pack(fill=tk.X, pady=(0, 8))
            card.add_header(0, f"Card {i}", icon="sliders", expanded=True)
            lbl = tk.Label(card, text=f"Row {i}")
            lbl.grid(row=1, column=0, sticky=tk.W, pady=12)
            child_labels.append(lbl)
        self.root.update_idletasks()
        self.root.update()
        return child_labels

    def test_mousewheel_scrolls_windows_and_touchpad_deltas(self):
        sf = ScrollableFrame(self.root, width=350)
        sf.pack(fill=tk.BOTH, expand=True)
        self._populate_tall(sf, count=12)

        y0 = sf.canvas.yview()[0]
        self.assertEqual(y0, 0.0)

        with patch.object(sys, "platform", "win32"):
            # Standard Windows notch down (-120)
            sf.handle_mousewheel(SimpleNamespace(delta=-120, num=0))
            y1 = sf.canvas.yview()[0]
            self.assertGreater(y1, y0)

            # Small precision touchpad deltas accumulating past threshold
            sf.handle_mousewheel(SimpleNamespace(delta=-25, num=0))
            sf.handle_mousewheel(SimpleNamespace(delta=-25, num=0))
            y2 = sf.canvas.yview()[0]
            self.assertGreater(y2, y1)

            # Standard Windows notch up (+120)
            sf.handle_mousewheel(SimpleNamespace(delta=120, num=0))
            y3 = sf.canvas.yview()[0]
            self.assertLess(y3, y2)

    def test_mousewheel_scrolls_linux_and_macos(self):
        sf = ScrollableFrame(self.root, width=350)
        sf.pack(fill=tk.BOTH, expand=True)
        self._populate_tall(sf, count=12)

        sf.handle_mousewheel(SimpleNamespace(delta=0, num=5))
        y1 = sf.canvas.yview()[0]
        self.assertGreater(y1, 0.0)

        sf.handle_mousewheel(SimpleNamespace(delta=0, num=4))
        self.assertEqual(sf.canvas.yview()[0], 0.0)

        with patch.object(sys, "platform", "darwin"):
            sf.handle_mousewheel(SimpleNamespace(delta=-2, num=0))
            self.assertGreater(sf.canvas.yview()[0], 0.0)

    def test_no_scroll_when_content_fits(self):
        sf = ScrollableFrame(self.root, width=350)
        sf.pack(fill=tk.BOTH, expand=True)
        self._populate_tall(sf, count=1)

        sf.handle_mousewheel(SimpleNamespace(delta=-120, num=0))
        self.assertEqual(sf.canvas.yview()[0], 0.0)
        self.assertFalse(sf._scrollbar_visible)

    def test_root_dispatcher_routes_nested_child_and_ignores_outside(self):
        sf = ScrollableFrame(self.root, width=350)
        sf.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        outside = tk.Label(self.root, text="Outside")
        outside.pack(side=tk.RIGHT)
        labels = self._populate_tall(sf, count=12)

        # Event targeting outside sibling should be ignored
        with patch.object(self.root, "winfo_containing", return_value=outside):
            res = _dispatch_root_mousewheel(self.root, SimpleNamespace(delta=-120, num=0, x_root=0, y_root=0, widget=outside))
            self.assertIsNone(res)
            self.assertEqual(sf.canvas.yview()[0], 0.0)

        # Event targeting deeply nested child label inside a CardFrame should scroll sidebar
        with patch.object(self.root, "winfo_containing", return_value=labels[0]):
            res = _dispatch_root_mousewheel(self.root, SimpleNamespace(delta=-120, num=0, x_root=0, y_root=0, widget=labels[0]))
            self.assertEqual(res, "break")
            self.assertGreater(sf.canvas.yview()[0], 0.0)

    def test_mousewheel_event_prefers_pointer_position_and_falls_back_to_widget(self):
        sf = ScrollableFrame(self.root, width=350)
        sf.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        outside = tk.Label(self.root, text="Outside")
        outside.pack(side=tk.RIGHT)
        labels = self._populate_tall(sf, count=12)

        # Pointer outside the sidebar should NOT scroll even if event was delivered to a child
        before = sf.canvas.yview()[0]
        with patch.object(self.root, "winfo_containing", return_value=outside), patch.object(
            sys, "platform", "darwin"
        ):
            labels[0].event_generate("<MouseWheel>", delta=-1)
            self.root.update()
        self.assertEqual(sf.canvas.yview()[0], before)

        # Pointer over the sidebar SHOULD scroll even if event was delivered to an outside widget
        with patch.object(self.root, "winfo_containing", return_value=labels[0]), patch.object(
            sys, "platform", "darwin"
        ):
            res = _dispatch_root_mousewheel(
                self.root,
                SimpleNamespace(delta=-1, num=0, x_root=10, y_root=10, widget=outside),
            )
            self.assertEqual(res, "break")
        after_pointer = sf.canvas.yview()[0]
        self.assertGreater(after_pointer, before)

        # When winfo_containing returns None, fall back to event.widget
        with patch.object(self.root, "winfo_containing", return_value=None), patch.object(
            sys, "platform", "darwin"
        ):
            labels[0].event_generate("<MouseWheel>", delta=-1)
            self.root.update()
        self.assertGreater(sf.canvas.yview()[0], after_pointer)

    def test_mousewheel_routes_before_widget_class_handlers(self):
        sf = ScrollableFrame(self.root, width=350)
        sf.pack(fill=tk.BOTH, expand=True)
        labels = self._populate_tall(sf, count=12)
        labels[0].bind("<MouseWheel>", lambda _event: "break")
        self.assertEqual(labels[0].bindtags()[0], "ThermaliZedScrollWheel")

        before = sf.canvas.yview()[0]
        with patch.object(self.root, "winfo_containing", return_value=labels[0]), patch.object(
            sys, "platform", "darwin"
        ):
            labels[0].event_generate("<MouseWheel>", delta=-1)
            self.root.update()

        self.assertGreater(sf.canvas.yview()[0], before)

    def test_destroy_unregisters_cleanly(self):
        sf = ScrollableFrame(self.root, width=350)
        sf.pack(fill=tk.BOTH, expand=True)
        self.root.update_idletasks()
        self.assertIn(sf, self.root._scrollable_frames)

        sf.destroy()
        self.root.update_idletasks()
        self.assertNotIn(sf, self.root._scrollable_frames)


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestConsoleFrame(unittest.TestCase):
    def setUp(self):
        self.root = _make_root()

        class DummyBus:
            def __init__(self):
                self.subs = {}

            def subscribe(self, name, cb):
                self.subs.setdefault(name, []).append(cb)

            def publish(self, name, payload):
                for cb in self.subs.get(name, []):
                    cb(payload)

        self.ctx = SimpleNamespace(event_bus=DummyBus())

    def tearDown(self):
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def test_log_and_toggle(self):
        console = ConsoleFrame(self.root, self.ctx)
        console.pack(fill=tk.BOTH, expand=True)
        self.assertFalse(console.is_expanded)

        self.ctx.event_bus.publish("LOG_MESSAGE", "Hello thermal world")
        self.assertEqual(console.status_var.get(), "Hello thermal world")
        self.assertIn("Hello thermal world", console.text_area.get("1.0", tk.END))

        console._toggle()
        self.assertTrue(console.is_expanded)
        self.assertEqual(console.toggle_btn._icon_name, "chevron_down")

        console._toggle()
        self.assertFalse(console.is_expanded)
        self.assertEqual(console.toggle_btn._icon_name, "chevron_up")


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestGradientOverlayFrostedGlass(unittest.TestCase):
    def setUp(self):
        self.root = _make_root()
        self.canvas = tk.Canvas(self.root, width=400, height=300, bg="black", highlightthickness=0)
        self.canvas.pack()
        self.root.update_idletasks()

        class DummyBus:
            def __init__(self):
                self.subs = {}

            def subscribe(self, name, cb):
                self.subs.setdefault(name, []).append(cb)

            def publish(self, name, payload):
                for cb in self.subs.get(name, []):
                    cb(payload)

        self.ctx = SimpleNamespace(
            state={"params": {"colormap_index": 0, "gamma": 1.0, "alpha": 1.0}},
            event_bus=DummyBus(),
        )

    def tearDown(self):
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def test_lifecycle_show_and_hide(self):
        from src.core.components.overlay.gradient_overlay import GradientOverlay

        ov = GradientOverlay(context=self.ctx, x=12, y=12, anchor="ne")
        self.assertFalse(ov.visible)
        ov.show(self.canvas)
        self.assertTrue(ov.visible)
        self.assertIsNotNone(ov._image_item_id)

        ov.hide()
        self.assertFalse(ov.visible)
        self.assertIsNone(ov._image_item_id)

    def test_rounded_alpha_and_dark_tint_over_white(self):
        import numpy as np
        from src.core.components.overlay.gradient_overlay import GradientOverlay

        ov = GradientOverlay(context=self.ctx, x=12, y=12, anchor="ne")
        white_bg = np.full((300, 400, 3), 255, dtype=np.uint8)
        img = ov.render_overlay_image(backdrop_rgb=white_bg, backdrop_bbox=(0, 0, 400, 300), canvas_size=(400, 300))

        # Corner outside rounded rect must be transparent; interior must be opaque
        self.assertEqual(img.getpixel((0, 0))[3], 0)
        self.assertEqual(img.getpixel((img.width // 2, img.height // 2))[3], 255)

        # Sample empty glass area near bottom-right (away from bar & text)
        arr = np.array(img, dtype=np.float32)
        patch_rgb = arr[150:190, 90:106, :3]
        mean_lum = float(patch_rgb.mean())
        self.assertLess(mean_lum, 115.0, f"Frosted glass should stay dark for legibility, got mean_lum={mean_lum:.1f}")

    def test_real_gaussian_backdrop_blur_across_split(self):
        import numpy as np
        from src.core.components.overlay.gradient_overlay import GradientOverlay

        ov = GradientOverlay(context=self.ctx, x=12, y=12, anchor="ne")
        # Split directly through middle of overlay (overlay x: 400-12-114=274 .. 388, mid=331)
        split_bg = np.zeros((300, 400, 3), dtype=np.uint8)
        split_bg[:, :331] = (255, 0, 0)  # red left
        split_bg[:, 331:] = (0, 0, 255)  # blue right
        img = ov.render_overlay_image(backdrop_rgb=split_bg, backdrop_bbox=(0, 0, 400, 300), canvas_size=(400, 300))
        arr = np.array(img)
        # Pixel right near split (card x=57 -> canvas x=331, y=170 away from text/bar)
        r, g, b, a = (int(v) for v in arr[170, 57])
        self.assertEqual(a, 255)
        # Both red and blue components should be blended together by Gaussian blur!
        self.assertGreater(r, 25)
        self.assertGreater(b, 25)

    def test_nan_steps_and_none_backdrop(self):
        from src.core.components.overlay.gradient_overlay import GradientOverlay

        ov = GradientOverlay(context=self.ctx, x=12, y=12, anchor="ne")
        self.ctx.event_bus.publish("METADATA_READY", {"norm_min": float("nan"), "norm_max": float("nan"), "gradient_step": 0.5})
        img = ov.render_overlay_image(backdrop_rgb=None, backdrop_bbox=None, canvas_size=(400, 300))
        self.assertEqual(img.mode, "RGBA")


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestAccordionCards(unittest.TestCase):
    def setUp(self):
        self.root = _make_root()

    def tearDown(self):
        if self.root and self.root.winfo_exists():
            self.root.destroy()

    def test_uppercase_title_divider_and_standard_cursor(self):
        card = CardFrame(self.root)
        header = card.add_header(0, "My Section", icon="sliders", expanded=True)
        body = tk.Label(card, text="Body")
        body.grid(row=1, column=0, sticky=tk.W)
        self.root.update_idletasks()
        self.root.update()

        title_lbl = header.winfo_children()[0]
        self.assertEqual(title_lbl.cget("text").strip(), "MY SECTION")
        self.assertEqual(header.cget("cursor"), "")
        self.assertEqual(title_lbl.cget("cursor"), "")
        self.assertIsNotNone(card._header_divider)
        self.assertEqual(card._header_divider.winfo_manager(), "grid")
        self.assertTrue(card.is_expanded)

    def test_toggle_hides_body_and_preserves_hidden_siblings(self):
        card = CardFrame(self.root)
        card.add_header(0, "Calibration", icon="sliders", expanded=True)
        visible_child = tk.Label(card, text="Visible")
        visible_child.grid(row=1, column=0, sticky=tk.W)
        hidden_child = tk.Label(card, text="Hidden")
        hidden_child.grid(row=2, column=0, sticky=tk.W)
        hidden_child.grid_forget()

        self.root.update_idletasks()
        self.root.update()

        # Collapse
        card.toggle()
        self.assertFalse(card.is_expanded)
        self.assertEqual(visible_child.winfo_manager(), "")
        self.assertEqual(hidden_child.winfo_manager(), "")
        self.assertEqual(card._header_divider.winfo_manager(), "")

        # Expand: only previously-visible child returns
        card.toggle()
        self.assertTrue(card.is_expanded)
        self.assertEqual(visible_child.winfo_manager(), "grid")
        self.assertEqual(hidden_child.winfo_manager(), "")
        self.assertEqual(card._header_divider.winfo_manager(), "grid")

    def test_collapsed_by_default_via_after_idle(self):
        card = CardFrame(self.root)
        card.add_header(0, "Leveling", icon="sliders")
        body = tk.Label(card, text="Slider row")
        body.grid(row=1, column=0, sticky=tk.W)

        self.root.update_idletasks()
        self.root.update()

        self.assertFalse(card.is_expanded)
        self.assertEqual(body.winfo_manager(), "")
        self.assertEqual(card._header_divider.winfo_manager(), "")

    def test_non_collapsible_single_row_card(self):
        card = CardFrame(self.root)
        header = card.add_header(0, "Color", icon="palette", divider=False, collapsible=False)
        self.root.update_idletasks()
        self.root.update()

        title_lbl = header.winfo_children()[0]
        self.assertEqual(title_lbl.cget("text").strip(), "COLOR")
        self.assertIsNone(card._header_divider)
        self.assertIsNone(card._chevron_lbl)
        self.assertTrue(card.is_expanded)
        card.toggle()
        self.assertTrue(card.is_expanded)


@unittest.skipUnless(_HAS_TK_DISPLAY, "No display available for Tk GUI tests")
class TestThermalAppSmoke(unittest.TestCase):
    def setUp(self):
        use_temp_data_dir(self)

    def test_app_mounts_sidebar_and_console_cleanly(self):
        from src.gui.app import ThermalApp

        # Avoid slow/hardware camera probing during smoke test
        with patch("src.core.device_manager.ThermalDeviceManager.get_device_names", return_value=[]):
            app = ThermalApp()
            try:
                app.update_idletasks()
                app.update()
                sidebar = app.zones["left_sidebar"]
                main_content = app.zones["main_content"]
                renderer_canvas = app.context.get_service("renderer_canvas")
                self.assertIsInstance(sidebar, ScrollableFrame)
                self.assertGreaterEqual(len(sidebar.scrollable_content.winfo_children()), 4)
                self.assertGreaterEqual(len(app._app_icons), 4)
                self.assertEqual(sidebar.winfo_rooty(), main_content.winfo_rooty())
                self.assertIsNotNone(renderer_canvas)
                self.assertEqual(sidebar.winfo_rooty(), renderer_canvas.winfo_rooty())

                # Verify default accordion states across mounted sidebar cards
                cards_by_cls = {}
                def _collect(w):
                    if isinstance(w, CardFrame):
                        cards_by_cls[type(w).__name__] = w
                    for child in w.winfo_children():
                        _collect(child)
                _collect(sidebar.scrollable_content)

                self.assertTrue(cards_by_cls["ControlDeviceFrame"].is_expanded)
                self.assertTrue(cards_by_cls["ImageEnhancementFrame"].is_expanded)
                self.assertFalse(cards_by_cls["ControlLevelingFrame"].is_expanded)
                self.assertFalse(cards_by_cls["CalibrationFrame"].is_expanded)
                self.assertFalse(cards_by_cls["SnapshotFrame"].is_expanded)
                self.assertFalse(cards_by_cls["RecorderFrame"].is_expanded)
                self.assertFalse(cards_by_cls["OverlayControls"].is_expanded)

                # Single-row compact cards have no divider and are non-collapsible
                for name in ("ControlColormapsFrame", "HudControls", "TempOverlayControls"):
                    self.assertFalse(cards_by_cls[name]._collapsible, f"{name} should be single-row non-collapsible")
                    self.assertIsNone(cards_by_cls[name]._header_divider, f"{name} should have no divider")
            finally:
                app._on_closing()


if __name__ == "__main__":
    unittest.main()

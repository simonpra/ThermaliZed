import os
import tempfile
import unittest
from unittest.mock import patch

from src.utils.paths import get_source_root, get_user_data_dir


class UserDataPathsTests(unittest.TestCase):
    def _clean_env(self, **overrides):
        """Return a dict for patch.dict that clears ThermaliZed/OS path vars before applying overrides."""
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("THERMALIZED_DATA_DIR", "THERMALIZED_PORTABLE", "APPDATA", "XDG_CONFIG_HOME")
        }
        env.update(overrides)
        return env

    def test_darwin_default_dir(self):
        with patch.dict(os.environ, self._clean_env(), clear=True), patch("sys.platform", "darwin"):
            expected = os.path.abspath(os.path.expanduser("~/Library/Application Support/ThermaliZed"))
            self.assertEqual(get_user_data_dir(), expected)

    def test_win32_with_appdata(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            appdata = os.path.join(tmpdir, "AppData", "Roaming")
            with patch.dict(os.environ, self._clean_env(APPDATA=appdata), clear=True), patch(
                "sys.platform", "win32"
            ):
                self.assertEqual(get_user_data_dir(), os.path.abspath(os.path.join(appdata, "ThermaliZed")))

    def test_win32_without_appdata_fallback(self):
        with patch.dict(os.environ, self._clean_env(), clear=True), patch("sys.platform", "win32"):
            expected = os.path.abspath(os.path.expanduser("~/AppData/Roaming/ThermaliZed"))
            self.assertEqual(get_user_data_dir(), expected)

    def test_win32_empty_appdata_fallback(self):
        with patch.dict(os.environ, self._clean_env(APPDATA="   "), clear=True), patch("sys.platform", "win32"):
            expected = os.path.abspath(os.path.expanduser("~/AppData/Roaming/ThermaliZed"))
            self.assertEqual(get_user_data_dir(), expected)

    def test_linux_with_xdg_config_home(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            xdg = os.path.join(tmpdir, "xdg-config")
            with patch.dict(os.environ, self._clean_env(XDG_CONFIG_HOME=xdg), clear=True), patch(
                "sys.platform", "linux"
            ):
                self.assertEqual(get_user_data_dir(), os.path.abspath(os.path.join(xdg, "thermalized")))

    def test_linux_without_xdg_config_home_fallback(self):
        with patch.dict(os.environ, self._clean_env(), clear=True), patch("sys.platform", "linux"):
            expected = os.path.abspath(os.path.expanduser("~/.config/thermalized"))
            self.assertEqual(get_user_data_dir(), expected)

    def test_data_dir_override_unfrozen_and_frozen(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            custom = os.path.join(tmpdir, "custom_data")
            fake_exe = os.path.join(tmpdir, "bundle", "ThermaliZed")
            with patch.dict(os.environ, self._clean_env(THERMALIZED_DATA_DIR=custom), clear=True):
                with patch("sys.frozen", False, create=True):
                    self.assertEqual(get_user_data_dir(), os.path.abspath(custom))
                with patch("sys.frozen", True, create=True), patch("sys.executable", fake_exe):
                    self.assertEqual(get_user_data_dir(), os.path.abspath(custom))

    def test_data_dir_takes_precedence_over_portable(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            custom = os.path.join(tmpdir, "custom_data")
            with patch.dict(
                os.environ,
                self._clean_env(THERMALIZED_DATA_DIR=custom, THERMALIZED_PORTABLE="1"),
                clear=True,
            ):
                self.assertEqual(get_user_data_dir(), os.path.abspath(custom))

    def test_portable_override_unfrozen_and_frozen(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_exe_dir = os.path.join(tmpdir, "portable_app")
            fake_exe = os.path.join(fake_exe_dir, "ThermaliZed")
            for val in ("1", "true", "YES"):
                with patch.dict(os.environ, self._clean_env(THERMALIZED_PORTABLE=val), clear=True):
                    with patch("sys.frozen", False, create=True):
                        self.assertEqual(get_user_data_dir(), get_source_root())
                    with patch("sys.frozen", True, create=True), patch("sys.executable", fake_exe):
                        self.assertEqual(get_user_data_dir(), os.path.abspath(fake_exe_dir))

    def test_portable_false_uses_os_default(self):
        with patch.dict(os.environ, self._clean_env(THERMALIZED_PORTABLE="0"), clear=True), patch(
            "sys.platform", "darwin"
        ):
            expected = os.path.abspath(os.path.expanduser("~/Library/Application Support/ThermaliZed"))
            self.assertEqual(get_user_data_dir(), expected)

    def test_ensure_exists_creates_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            nested = os.path.join(tmpdir, "a", "b", "data")
            with patch.dict(os.environ, self._clean_env(THERMALIZED_DATA_DIR=nested), clear=True):
                result_no_create = get_user_data_dir(ensure_exists=False)
                self.assertEqual(result_no_create, os.path.abspath(nested))
                self.assertFalse(os.path.exists(nested))

                result_create = get_user_data_dir(ensure_exists=True)
                self.assertEqual(result_create, os.path.abspath(nested))
                self.assertTrue(os.path.isdir(nested))


if __name__ == "__main__":
    unittest.main()

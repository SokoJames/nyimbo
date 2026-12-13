import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from core.windows_integration import (
    ALL_MEDIA_EXTENSIONS,
    AUDIO_PROG_ID,
    VIDEO_PROG_ID,
    register_windows_file_associations,
)
from ui.main_window import MainWindow
from ui.playlist_panel import PlaylistPanel


class WindowsIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_register_windows_file_associations_writes_open_with_and_capabilities(self):
        if sys.platform != "win32":
            self.skipTest("Windows registry integration test")

        stored = {}

        class FakeKey:
            def __init__(self, path):
                self.path = path

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        class FakeWinreg:
            HKEY_CURRENT_USER = object()
            KEY_READ = 1
            KEY_SET_VALUE = 2
            REG_SZ = 1
            REG_NONE = 0

            def OpenKey(self, _root, subkey, _reserved, _access):
                if subkey not in stored:
                    raise OSError("not found")
                return FakeKey(subkey)

            def CreateKeyEx(self, _root, subkey, _reserved, _access):
                stored.setdefault(subkey, {})
                return FakeKey(subkey)

            def QueryValueEx(self, key, name):
                bucket = stored.get(key.path, {})
                if name not in bucket:
                    raise OSError("not found")
                return bucket[name]

            def SetValueEx(self, key, name, _reserved, reg_type, value):
                stored.setdefault(key.path, {})[name] = (value, reg_type)

        with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as exe_file:
            exe_path = exe_file.name

        try:
            exe_name = os.path.basename(exe_path)
            shell32 = SimpleNamespace(SHChangeNotify=Mock())
            with (
                patch.dict("sys.modules", {"winreg": FakeWinreg()}),
                patch("core.windows_integration.ctypes.windll", SimpleNamespace(shell32=shell32)),
            ):
                ok = register_windows_file_associations(exe_path)

            self.assertTrue(ok)
            self.assertEqual(
                stored["Software\\RegisteredApplications"]["Nyimbo"],
                ("Software\\Nyimbo\\Capabilities", FakeWinreg.REG_SZ),
            )
            self.assertEqual(
                stored[f"Software\\Classes\\Applications\\{exe_name}\\shell\\open\\command"][""][0],
                f'"{exe_path}" "%1"',
            )
            for ext in ALL_MEDIA_EXTENSIONS:
                self.assertIn(
                    ext,
                    stored[f"Software\\Classes\\Applications\\{exe_name}\\SupportedTypes"],
                )
                expected_prog_id = (
                    VIDEO_PROG_ID if ext in (".mp4", ".avi", ".mkv", ".mov", ".webm", ".flv", ".wmv")
                    else AUDIO_PROG_ID
                )
                self.assertIn(
                    expected_prog_id,
                    stored[f"Software\\Classes\\{ext}\\OpenWithProgids"],
                )
                self.assertEqual(
                    stored["Software\\Nyimbo\\Capabilities\\FileAssociations"][ext][0],
                    expected_prog_id,
                )
            shell32.SHChangeNotify.assert_called_once()
        finally:
            if os.path.exists(exe_path):
                os.remove(exe_path)

    def test_open_external_paths_adds_media_and_autoplays(self):
        with tempfile.TemporaryDirectory() as directory:
            song_path = os.path.join(directory, "external.mp3")
            with open(song_path, "wb") as handle:
                handle.write(b"")

            with patch.object(PlaylistPanel, "start_library_scan"):
                window = MainWindow()
            try:
                with (
                    patch.object(window.playlist_panel, "add_item") as add_item,
                    patch.object(window, "load_audio") as load_audio,
                ):
                    window.open_external_paths([song_path])

                add_item.assert_called_once_with(song_path, select_tab=False)
                load_audio.assert_called_once_with(song_path, autoplay=True)
            finally:
                window.close()


if __name__ == "__main__":
    unittest.main()

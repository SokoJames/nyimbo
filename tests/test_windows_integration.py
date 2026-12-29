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
    THBN_CLICKED,
    THUMB_BTN_NEXT,
    THUMB_BTN_PLAY_PAUSE,
    THUMB_BTN_PREV,
    VIDEO_PROG_ID,
    WM_COMMAND,
    WM_SETTINGCHANGE,
    WindowsTaskbarToolbar,
    _MSG,
    _create_hicon_from_argb,
    _render_thumb_icon_argb,
    refresh_window_taskbar_icon,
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

    def test_main_window_has_explicit_non_null_window_icon(self):
        with patch.object(PlaylistPanel, "start_library_scan"):
            window = MainWindow()
        try:
            self.assertFalse(window.windowIcon().isNull())
        finally:
            window.close()

    def test_refresh_window_taskbar_icon_resends_existing_hicons(self):
        if sys.platform != "win32":
            self.skipTest("Windows HWND icon refresh test")

        calls = []

        def fake_send_message(_hwnd, msg, wparam, lparam):
            calls.append((msg, wparam, lparam))
            if msg == 0x007F:  # WM_GETICON
                return 100 + wparam
            return 0

        user32 = SimpleNamespace(SendMessageW=Mock(side_effect=fake_send_message))
        with patch("core.windows_integration.ctypes.windll", SimpleNamespace(user32=user32)):
            self.assertTrue(refresh_window_taskbar_icon(12345))

        self.assertIn((0x0080, 1, 101), calls)
        self.assertIn((0x0080, 0, 100), calls)

    def test_register_windows_file_associations_treats_none_reg_none_as_unchanged(self):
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
                val, reg_type = bucket[name]
                if reg_type == self.REG_NONE and val == b"":
                    return None, reg_type
                return val, reg_type

            def SetValueEx(self, key, name, _reserved, reg_type, value):
                stored.setdefault(key.path, {})[name] = (value, reg_type)

        with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as exe_file:
            exe_path = exe_file.name

        try:
            shell32 = SimpleNamespace(SHChangeNotify=Mock())
            with (
                patch.dict("sys.modules", {"winreg": FakeWinreg()}),
                patch("core.windows_integration.ctypes.windll", SimpleNamespace(shell32=shell32)),
            ):
                self.assertTrue(register_windows_file_associations(exe_path))
                shell32.SHChangeNotify.reset_mock()
                self.assertTrue(register_windows_file_associations(exe_path))
                shell32.SHChangeNotify.assert_not_called()
        finally:
            if os.path.exists(exe_path):
                os.remove(exe_path)

    def test_taskbar_toolbar_handles_prev_play_pause_and_next_commands(self):
        if sys.platform != "win32":
            self.skipTest("Windows taskbar thumbnail toolbar test")

        import ctypes

        toolbar = WindowsTaskbarToolbar()
        for btn_id, expected in (
            (THUMB_BTN_PREV, "prev"),
            (THUMB_BTN_PLAY_PAUSE, "play_pause"),
            (THUMB_BTN_NEXT, "next"),
        ):
            msg = _MSG()
            msg.message = WM_COMMAND
            msg.wParam = (THBN_CLICKED << 16) | btn_id
            self.assertEqual(
                toolbar.handle_native_message(ctypes.addressof(msg)),
                expected,
            )

        theme_msg = _MSG()
        theme_msg.message = WM_SETTINGCHANGE
        self.assertEqual(
            toolbar.handle_native_message(ctypes.addressof(theme_msg)),
            "theme_changed",
        )

        if toolbar._taskbar_created_msg:
            created_msg = _MSG()
            created_msg.message = toolbar._taskbar_created_msg
            self.assertEqual(
                toolbar.handle_native_message(ctypes.addressof(created_msg)),
                "taskbar_created",
            )

    def test_taskbar_toolbar_renders_valid_hicons_and_updates_play_state(self):
        if sys.platform != "win32":
            self.skipTest("Windows taskbar HICON test")

        for light in (True, False):
            for kind in ("prev", "play", "pause", "next"):
                raw = _render_thumb_icon_argb(kind, light_taskbar=light, size=32)
                self.assertEqual(len(raw), 32 * 32 * 4)
                hicon = _create_hicon_from_argb(raw, size=32)
                self.assertTrue(hicon)
                import ctypes
                ctypes.windll.user32.DestroyIcon(hicon)

        toolbar = WindowsTaskbarToolbar()
        calls = []

        def fake_call(slot, buttons, count):
            tips = [buttons[i].szTip for i in range(count)]
            ids = [buttons[i].iId for i in range(count)]
            calls.append((slot, ids, tips))
            return True

        with (
            patch.object(toolbar, "_ensure_com", return_value=True),
            patch.object(toolbar, "_call_thumb_method", side_effect=fake_call),
        ):
            try:
                self.assertTrue(toolbar.attach(12345))
                self.assertTrue(toolbar.set_playing(True))
                self.assertTrue(toolbar.set_playing(False))
            finally:
                toolbar.cleanup()

        self.assertEqual(
            calls[0],
            (15, [THUMB_BTN_PREV, THUMB_BTN_PLAY_PAUSE, THUMB_BTN_NEXT], ["Previous", "Play", "Next"]),
        )
        self.assertEqual(calls[1], (16, [THUMB_BTN_PLAY_PAUSE], ["Pause"]))
        self.assertEqual(calls[2], (16, [THUMB_BTN_PLAY_PAUSE], ["Play"]))

    def test_main_window_native_event_triggers_playback_controls(self):
        if sys.platform != "win32":
            self.skipTest("Windows nativeEvent test")

        import ctypes

        with patch.object(PlaylistPanel, "start_library_scan"):
            window = MainWindow()
        try:
            with (
                patch.object(window, "prev_song") as prev_mock,
                patch.object(window, "toggle_playback") as play_mock,
                patch.object(window, "next_song") as next_mock,
            ):
                for btn_id in (THUMB_BTN_PREV, THUMB_BTN_PLAY_PAUSE, THUMB_BTN_NEXT):
                    msg = _MSG()
                    msg.message = WM_COMMAND
                    msg.wParam = (THBN_CLICKED << 16) | btn_id
                    handled, result = window.nativeEvent(
                        b"windows_generic_MSG", ctypes.addressof(msg)
                    )
                    self.assertTrue(handled)
                    self.assertEqual(result, 0)
                unhandled_msg = _MSG()
                unhandled_msg.message = 0x0000
                handled, result = window.nativeEvent(
                    b"windows_generic_MSG", ctypes.addressof(unhandled_msg)
                )
                self.assertFalse(handled)
                self.assertIsInstance(result, int)
                self.app.processEvents()

            prev_mock.assert_called_once_with()
            play_mock.assert_called_once_with()
            next_mock.assert_called_once_with()
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()

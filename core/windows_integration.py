import ctypes
from ctypes import wintypes
import os
import sys

from core.media_library import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS

APP_USER_MODEL_ID = "SokoJames.Nyimbo"
APP_NAME = "Nyimbo"
APP_DESCRIPTION = "Desktop lyrics and media player"
AUDIO_PROG_ID = "Nyimbo.Audio"
VIDEO_PROG_ID = "Nyimbo.Video"
ALL_MEDIA_EXTENSIONS = AUDIO_EXTENSIONS + VIDEO_EXTENSIONS


def set_windows_app_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """Set the explicit Windows AppUserModelID for taskbar and shell grouping."""
    if sys.platform != "win32":
        return False
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        return True
    except Exception:
        return False


def refresh_window_taskbar_icon(hwnd: int) -> bool:
    """Re-send WM_SETICON on Windows so the taskbar refreshes the window icon."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        send_message = user32.SendMessageW
        if isinstance(send_message, ctypes._CFuncPtr):
            send_message.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            send_message.restype = wintypes.LPARAM
        wm_geticon = 0x007F
        wm_seticon = 0x0080
        updated = False
        for icon_type in (1, 0):  # ICON_BIG=1, ICON_SMALL=0
            hicon = send_message(hwnd, wm_geticon, icon_type, 0)
            if hicon:
                send_message(hwnd, wm_seticon, icon_type, hicon)
                updated = True
        return updated
    except Exception:
        return False


def _prog_id_for_extension(extension: str) -> str:
    return VIDEO_PROG_ID if extension.lower() in VIDEO_EXTENSIONS else AUDIO_PROG_ID


def _set_reg_value(winreg_mod, root, subkey: str, name: str, value, reg_type: int) -> bool:
    """Write a registry value only if it differs; return True if updated."""
    try:
        with winreg_mod.OpenKey(root, subkey, 0, winreg_mod.KEY_READ) as key:
            existing_val, existing_type = winreg_mod.QueryValueEx(key, name)
            if existing_type == reg_type:
                if existing_val == value:
                    return False
                if (
                    reg_type == getattr(winreg_mod, "REG_NONE", 0)
                    and not existing_val
                    and not value
                ):
                    return False
    except OSError:
        pass

    with winreg_mod.CreateKeyEx(root, subkey, 0, winreg_mod.KEY_SET_VALUE) as key:
        winreg_mod.SetValueEx(key, name, 0, reg_type, value)
    return True


def register_windows_file_associations(exe_path: str = None) -> bool:
    """
    Register Nyimbo in HKCU so Windows recognizes it as a media player in
    'Open with', Recommended apps, and Default Apps without modifying existing defaults.
    """
    if sys.platform != "win32":
        return False

    try:
        import winreg
    except ImportError:
        return False

    target_exe = os.path.abspath(exe_path or sys.executable)
    if not target_exe or not os.path.exists(target_exe):
        return False

    exe_name = os.path.basename(target_exe)
    open_command = f'"{target_exe}" "%1"'
    icon_ref = f'"{target_exe}",0'
    changed = False

    try:
        root = winreg.HKEY_CURRENT_USER

        for prog_id, label in (
            (AUDIO_PROG_ID, "Nyimbo Audio File"),
            (VIDEO_PROG_ID, "Nyimbo Video File"),
        ):
            base = f"Software\\Classes\\{prog_id}"
            changed |= _set_reg_value(winreg, root, base, "", label, winreg.REG_SZ)
            changed |= _set_reg_value(
                winreg, root, base, "FriendlyTypeName", label, winreg.REG_SZ
            )
            changed |= _set_reg_value(
                winreg, root, f"{base}\\DefaultIcon", "", icon_ref, winreg.REG_SZ
            )
            changed |= _set_reg_value(
                winreg,
                root,
                f"{base}\\shell\\open",
                "",
                "Play with Nyimbo",
                winreg.REG_SZ,
            )
            changed |= _set_reg_value(
                winreg,
                root,
                f"{base}\\shell\\open\\command",
                "",
                open_command,
                winreg.REG_SZ,
            )

        app_key = f"Software\\Classes\\Applications\\{exe_name}"
        changed |= _set_reg_value(
            winreg, root, app_key, "FriendlyAppName", APP_NAME, winreg.REG_SZ
        )
        changed |= _set_reg_value(
            winreg, root, f"{app_key}\\DefaultIcon", "", icon_ref, winreg.REG_SZ
        )
        changed |= _set_reg_value(
            winreg,
            root,
            f"{app_key}\\shell\\open",
            "",
            "Play with Nyimbo",
            winreg.REG_SZ,
        )
        changed |= _set_reg_value(
            winreg,
            root,
            f"{app_key}\\shell\\open",
            "FriendlyAppName",
            APP_NAME,
            winreg.REG_SZ,
        )
        changed |= _set_reg_value(
            winreg,
            root,
            f"{app_key}\\shell\\open\\command",
            "",
            open_command,
            winreg.REG_SZ,
        )

        cap_key = f"Software\\{APP_NAME}\\Capabilities"
        changed |= _set_reg_value(
            winreg, root, cap_key, "ApplicationName", APP_NAME, winreg.REG_SZ
        )
        changed |= _set_reg_value(
            winreg,
            root,
            cap_key,
            "ApplicationDescription",
            APP_DESCRIPTION,
            winreg.REG_SZ,
        )
        changed |= _set_reg_value(
            winreg, root, cap_key, "ApplicationIcon", icon_ref, winreg.REG_SZ
        )
        changed |= _set_reg_value(
            winreg,
            root,
            "Software\\RegisteredApplications",
            APP_NAME,
            cap_key,
            winreg.REG_SZ,
        )

        app_paths_key = (
            f"Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{exe_name}"
        )
        changed |= _set_reg_value(
            winreg, root, app_paths_key, "", target_exe, winreg.REG_SZ
        )
        changed |= _set_reg_value(
            winreg,
            root,
            app_paths_key,
            "Path",
            os.path.dirname(target_exe),
            winreg.REG_SZ,
        )

        for ext in ALL_MEDIA_EXTENSIONS:
            prog_id = _prog_id_for_extension(ext)
            changed |= _set_reg_value(
                winreg,
                root,
                f"{app_key}\\SupportedTypes",
                ext,
                "",
                winreg.REG_SZ,
            )
            changed |= _set_reg_value(
                winreg,
                root,
                f"Software\\Classes\\{ext}\\OpenWithProgids",
                prog_id,
                b"",
                winreg.REG_NONE,
            )
            changed |= _set_reg_value(
                winreg,
                root,
                f"{cap_key}\\FileAssociations",
                ext,
                prog_id,
                winreg.REG_SZ,
            )

        if changed:
            try:
                # SHCNE_ASSOCCHANGED (0x08000000), SHCNF_IDLIST (0x0000)
                ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
            except Exception:
                pass

        return True
    except OSError:
        return False

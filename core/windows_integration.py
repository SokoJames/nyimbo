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

# Windows Taskbar Thumbnail Toolbar (ITaskbarList3) constants
WM_COMMAND = 0x0111
WM_SETTINGCHANGE = 0x001A
THBN_CLICKED = 0x1800

THB_ICON = 0x00000002
THB_TOOLTIP = 0x00000004
THB_FLAGS = 0x00000008
THBF_ENABLED = 0x00000000

THUMB_BTN_PREV = 1001
THUMB_BTN_PLAY_PAUSE = 1002
THUMB_BTN_NEXT = 1003

_CLSCTX_INPROC_SERVER = 0x1
_CLSCTX_ALL = 0x17
_MSGFLT_ALLOW = 1
_COINIT_APARTMENTTHREADED = 0x2
_CO_E_NOTINITIALIZED = -2147221008  # 0x800401F0


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _THUMBBUTTON(ctypes.Structure):
    _fields_ = [
        ("dwMask", wintypes.DWORD),
        ("iId", wintypes.UINT),
        ("iBitmap", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 260),
        ("dwFlags", wintypes.DWORD),
    ]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


_CLSID_TaskbarList = _GUID(
    0x56FDF344,
    0xFD6D,
    0x11D0,
    (ctypes.c_ubyte * 8)(0x95, 0x8A, 0x00, 0x60, 0x97, 0xC9, 0xA0, 0x90),
)
_IID_ITaskbarList3 = _GUID(
    0xEA1AFB91,
    0x9E28,
    0x4B86,
    (ctypes.c_ubyte * 8)(0x90, 0xE9, 0x9E, 0x9F, 0x8A, 0x5E, 0xEF, 0xAF),
)


def is_windows_taskbar_light() -> bool:
    """Return True if the Windows taskbar is currently using Light theme."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            0,
            winreg.KEY_READ,
        ) as key:
            val, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return bool(val)
    except OSError:
        return False


def _render_thumb_icon_argb(kind: str, light_taskbar: bool, size: int = 32) -> bytes:
    """Render a crisp 32-bit BGRA icon buffer for a taskbar thumbnail button."""
    from PyQt6.QtCore import Qt, QPointF, QRectF
    from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)

    fg = QColor("#1a1a1a") if light_taskbar else QColor("#f5f5f5")
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 32.0, size / 32.0)

    if kind == "prev":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        painter.drawRoundedRect(QRectF(6.5, 7.5, 2.6, 17.0), 1.0, 1.0)
        tri = QPainterPath()
        tri.moveTo(24.5, 7.8)
        tri.lineTo(11.0, 16.0)
        tri.lineTo(24.5, 24.2)
        tri.closeSubpath()
        painter.drawPath(tri)
    elif kind == "next":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        tri = QPainterPath()
        tri.moveTo(7.5, 7.8)
        tri.lineTo(21.0, 16.0)
        tri.lineTo(7.5, 24.2)
        tri.closeSubpath()
        painter.drawPath(tri)
        painter.drawRoundedRect(QRectF(22.9, 7.5, 2.6, 17.0), 1.0, 1.0)
    elif kind == "play":
        painter.setPen(
            QPen(fg, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        painter.setBrush(fg)
        tri = QPainterPath()
        tri.moveTo(10.0, 7.0)
        tri.lineTo(24.5, 16.0)
        tri.lineTo(10.0, 25.0)
        tri.closeSubpath()
        painter.drawPath(tri)
    elif kind == "pause":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        painter.drawRoundedRect(QRectF(9.0, 7.2, 4.4, 17.6), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(18.6, 7.2, 4.4, 17.6), 1.2, 1.2)

    painter.end()

    ptr = image.constBits()
    ptr.setsize(image.sizeInBytes())
    return bytes(ptr)


def _create_hicon_from_argb(argb_bytes: bytes, size: int = 32) -> int:
    """Create a Win32 HICON from top-down 32-bit BGRA pixel bytes."""
    if sys.platform != "win32" or not argb_bytes:
        return 0
    try:
        gdi32 = ctypes.windll.gdi32
        user32 = ctypes.windll.user32

        gdi32.CreateDIBSection.argtypes = [
            wintypes.HDC,
            ctypes.POINTER(_BITMAPINFOHEADER),
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.HANDLE,
            wintypes.DWORD,
        ]
        gdi32.CreateDIBSection.restype = wintypes.HBITMAP

        gdi32.CreateBitmap.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.c_void_p,
        ]
        gdi32.CreateBitmap.restype = wintypes.HBITMAP

        gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        gdi32.DeleteObject.restype = wintypes.BOOL

        user32.CreateIconIndirect.argtypes = [ctypes.POINTER(_ICONINFO)]
        user32.CreateIconIndirect.restype = wintypes.HICON

        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = size
        bmi.biHeight = -size  # top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0  # BI_RGB

        bits_ptr = ctypes.c_void_p()
        color_bmp = gdi32.CreateDIBSection(
            None,
            ctypes.byref(bmi),
            0,  # DIB_RGB_COLORS
            ctypes.byref(bits_ptr),
            None,
            0,
        )
        if not color_bmp or not bits_ptr.value:
            return 0

        mask_bmp = gdi32.CreateBitmap(size, size, 1, 1, None)
        if not mask_bmp:
            gdi32.DeleteObject(color_bmp)
            return 0

        try:
            ctypes.memmove(bits_ptr.value, argb_bytes, len(argb_bytes))
            icon_info = _ICONINFO()
            icon_info.fIcon = True
            icon_info.hbmMask = mask_bmp
            icon_info.hbmColor = color_bmp
            hicon = user32.CreateIconIndirect(ctypes.byref(icon_info))
            return int(hicon or 0)
        finally:
            gdi32.DeleteObject(color_bmp)
            gdi32.DeleteObject(mask_bmp)
    except Exception:
        return 0


class WindowsTaskbarToolbar:
    """Manages Previous / Play-Pause / Next buttons in the Windows taskbar preview."""

    def __init__(self):
        self._hwnd = 0
        self._taskbar_ptr = ctypes.c_void_p()
        self._buttons_added = False
        self._is_playing = False
        self._light_taskbar = None
        self._icons = {}
        self._taskbar_created_msg = 0
        if sys.platform == "win32":
            try:
                user32 = ctypes.windll.user32
                user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
                user32.RegisterWindowMessageW.restype = wintypes.UINT
                self._taskbar_created_msg = int(
                    user32.RegisterWindowMessageW("TaskbarButtonCreated")
                )
            except Exception:
                self._taskbar_created_msg = 0

    def _ensure_com(self) -> bool:
        if sys.platform != "win32":
            return False
        if self._taskbar_ptr.value:
            return True
        try:
            ole32 = ctypes.windll.ole32
            ole32.CoCreateInstance.argtypes = [
                ctypes.POINTER(_GUID),
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(_GUID),
                ctypes.POINTER(ctypes.c_void_p),
            ]
            ole32.CoCreateInstance.restype = ctypes.c_long

            ptr = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(
                ctypes.byref(_CLSID_TaskbarList),
                None,
                _CLSCTX_ALL,
                ctypes.byref(_IID_ITaskbarList3),
                ctypes.byref(ptr),
            )
            if hr == _CO_E_NOTINITIALIZED:
                ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
                ole32.CoInitializeEx.restype = ctypes.c_long
                ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
                hr = ole32.CoCreateInstance(
                    ctypes.byref(_CLSID_TaskbarList),
                    None,
                    _CLSCTX_ALL,
                    ctypes.byref(_IID_ITaskbarList3),
                    ctypes.byref(ptr),
                )
            if hr < 0 or not ptr.value:
                return False

            vtbl_addr = ctypes.c_void_p.from_address(ptr.value).value
            vtbl = (ctypes.c_void_p * 21).from_address(vtbl_addr)
            hr_init = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[3])
            if hr_init(ptr) < 0:
                release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
                release(ptr)
                return False

            self._taskbar_ptr = ptr
            return True
        except Exception:
            return False

    def _destroy_icons(self):
        if sys.platform != "win32" or not self._icons:
            self._icons.clear()
            return
        try:
            user32 = ctypes.windll.user32
            user32.DestroyIcon.argtypes = [wintypes.HICON]
            user32.DestroyIcon.restype = wintypes.BOOL
            for hicon in self._icons.values():
                if hicon:
                    user32.DestroyIcon(hicon)
        except Exception:
            pass
        self._icons.clear()

    def _ensure_icons(self, force_rebuild: bool = False) -> bool:
        light = is_windows_taskbar_light()
        if not force_rebuild and self._icons and self._light_taskbar == light:
            return True
        self._destroy_icons()
        self._light_taskbar = light
        for kind in ("prev", "play", "pause", "next"):
            raw = _render_thumb_icon_argb(kind, light_taskbar=light, size=32)
            self._icons[kind] = _create_hicon_from_argb(raw, size=32)
        return all(self._icons.values())

    def _build_buttons(self):
        buttons = (_THUMBBUTTON * 3)()
        play_kind = "pause" if self._is_playing else "play"
        play_tip = "Pause" if self._is_playing else "Play"
        specs = (
            (THUMB_BTN_PREV, self._icons.get("prev", 0), "Previous"),
            (THUMB_BTN_PLAY_PAUSE, self._icons.get(play_kind, 0), play_tip),
            (THUMB_BTN_NEXT, self._icons.get("next", 0), "Next"),
        )
        for idx, (btn_id, hicon, tip) in enumerate(specs):
            btn = buttons[idx]
            btn.dwMask = THB_ICON | THB_TOOLTIP | THB_FLAGS
            btn.iId = btn_id
            btn.hIcon = hicon
            btn.szTip = tip
            btn.dwFlags = THBF_ENABLED
        return buttons

    def _call_thumb_method(self, slot_index: int, buttons, count: int) -> bool:
        if not self._taskbar_ptr.value or not self._hwnd:
            return False
        try:
            vtbl_addr = ctypes.c_void_p.from_address(self._taskbar_ptr.value).value
            vtbl = (ctypes.c_void_p * 21).from_address(vtbl_addr)
            fn = ctypes.WINFUNCTYPE(
                ctypes.c_long,
                ctypes.c_void_p,
                wintypes.HWND,
                wintypes.UINT,
                ctypes.POINTER(_THUMBBUTTON),
            )(vtbl[slot_index])
            hr = fn(self._taskbar_ptr, self._hwnd, count, buttons)
            return hr >= 0
        except Exception:
            return False

    def attach(self, hwnd: int, force_readd: bool = False) -> bool:
        """Attach thumbnail toolbar buttons to a Windows HWND."""
        if sys.platform != "win32" or not hwnd:
            return False
        if self._buttons_added and self._hwnd == hwnd and not force_readd:
            return True
        if not self._ensure_com() or not self._ensure_icons():
            return False
        self._hwnd = int(hwnd)
        try:
            user32 = ctypes.windll.user32
            if hasattr(user32, "ChangeWindowMessageFilterEx"):
                user32.ChangeWindowMessageFilterEx.argtypes = [
                    wintypes.HWND,
                    wintypes.UINT,
                    wintypes.DWORD,
                    ctypes.c_void_p,
                ]
                user32.ChangeWindowMessageFilterEx.restype = wintypes.BOOL
                if self._taskbar_created_msg:
                    user32.ChangeWindowMessageFilterEx(
                        self._hwnd, self._taskbar_created_msg, _MSGFLT_ALLOW, None
                    )
                user32.ChangeWindowMessageFilterEx(
                    self._hwnd, WM_COMMAND, _MSGFLT_ALLOW, None
                )
        except Exception:
            pass
        buttons = self._build_buttons()
        # ITaskbarList3::ThumbBarAddButtons = vtable slot 15
        if self._call_thumb_method(15, buttons, 3):
            self._buttons_added = True
            return True
        # If buttons were already added for this HWND, update them in place
        if self._call_thumb_method(16, buttons, 3):
            self._buttons_added = True
            return True
        return False

    def set_playing(self, is_playing: bool) -> bool:
        """Update the Play/Pause button icon and tooltip in the taskbar preview."""
        is_playing = bool(is_playing)
        if is_playing == self._is_playing and self._buttons_added:
            return True
        self._is_playing = is_playing
        if not self._buttons_added or not self._hwnd:
            return False
        if not self._ensure_icons():
            return False
        btn = (_THUMBBUTTON * 1)()
        btn[0].dwMask = THB_ICON | THB_TOOLTIP | THB_FLAGS
        btn[0].iId = THUMB_BTN_PLAY_PAUSE
        btn[0].hIcon = self._icons.get("pause" if is_playing else "play", 0)
        btn[0].szTip = "Pause" if is_playing else "Play"
        btn[0].dwFlags = THBF_ENABLED
        # ITaskbarList3::ThumbBarUpdateButtons = vtable slot 16
        return self._call_thumb_method(16, btn, 1)

    def refresh_theme(self) -> bool:
        """Rebuild icons if the Windows taskbar light/dark theme changed."""
        if not self._buttons_added or not self._hwnd:
            return False
        light = is_windows_taskbar_light()
        if light == self._light_taskbar:
            return True
        if not self._ensure_icons(force_rebuild=True):
            return False
        buttons = self._build_buttons()
        return self._call_thumb_method(16, buttons, 3)

    def handle_native_message(self, msg_ptr: int):
        """Parse a Win32 MSG pointer and return an action name or None."""
        if sys.platform != "win32" or not msg_ptr:
            return None
        try:
            msg = _MSG.from_address(int(msg_ptr))
        except Exception:
            return None
        if self._taskbar_created_msg and msg.message == self._taskbar_created_msg:
            return "taskbar_created"
        if msg.message == WM_SETTINGCHANGE:
            return "theme_changed"
        if msg.message == WM_COMMAND:
            notify_code = (int(msg.wParam) >> 16) & 0xFFFF
            if notify_code == THBN_CLICKED:
                btn_id = int(msg.wParam) & 0xFFFF
                if btn_id == THUMB_BTN_PREV:
                    return "prev"
                if btn_id == THUMB_BTN_PLAY_PAUSE:
                    return "play_pause"
                if btn_id == THUMB_BTN_NEXT:
                    return "next"
        return None

    def cleanup(self):
        """Release COM interface and destroy created HICON handles."""
        self._destroy_icons()
        self._buttons_added = False
        self._hwnd = 0
        if self._taskbar_ptr.value:
            try:
                vtbl_addr = ctypes.c_void_p.from_address(self._taskbar_ptr.value).value
                vtbl = (ctypes.c_void_p * 21).from_address(vtbl_addr)
                release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
                release(self._taskbar_ptr)
            except Exception:
                pass
            self._taskbar_ptr = ctypes.c_void_p()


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

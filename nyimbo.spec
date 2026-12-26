# -*- mode: python ; coding: utf-8 -*-
import os
import re
import sys

from PyInstaller.utils.hooks import collect_all


def _read_app_version():
    if os.path.isfile("version.txt"):
        with open("version.txt", "r", encoding="utf-8-sig") as handle:
            raw = handle.read().strip().lstrip("vV")
        if raw:
            return raw
    return "0.0.0"


def _build_windows_version_info(version_str):
    if sys.platform != "win32":
        return None
    try:
        from PyInstaller.utils.win32.versioninfo import (
            FixedFileInfo, StringFileInfo, StringStruct, StringTable,
            VarFileInfo, VarStruct, VSVersionInfo,
        )
        nums = [int(x) for x in re.findall(r"\d+", version_str)[:4]]
        while len(nums) < 4:
            nums.append(0)
        filevers = tuple(nums)
        return VSVersionInfo(
            ffi=FixedFileInfo(
                filevers=filevers,
                prodvers=filevers,
                mask=0x3F,
                flags=0x0,
                OS=0x40004,
                fileType=0x1,
                subtype=0x0,
                date=(0, 0),
            ),
            kids=[
                StringFileInfo([
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("CompanyName", "Soko James"),
                            StringStruct("FileDescription", "Know The Lyrics - Desktop Lyrics Player"),
                            StringStruct("FileVersion", version_str),
                            StringStruct("InternalName", "nyimbo"),
                            StringStruct("OriginalFilename", "nyimbo.exe"),
                            StringStruct("ProductName", "Nyimbo"),
                            StringStruct("ProductVersion", version_str),
                        ],
                    )
                ]),
                VarFileInfo([VarStruct("Translation", [1033, 1200])]),
            ],
        )
    except Exception:
        return None


_APP_VERSION = _read_app_version()
_WIN_VERSION_INFO = _build_windows_version_info(_APP_VERSION)

datas = [('assets', 'assets'), ('version.txt', '.'), ('LICENSE', '.')]
oauth_client_path = os.path.join("config", "youtube_oauth_client.json")
if os.path.isfile(oauth_client_path):
    datas.append((oauth_client_path, "config"))
binaries = []
hiddenimports = ['PyQt6', 'PyQt6.QtCore', 'PyQt6.QtGui', 'PyQt6.QtWidgets', 'mutagen', 'mutagen.mp3', 'mutagen.id3', 'mutagen.flac', 'mutagen.mp4', 'miniaudio', 'sounddevice', 'scipy.signal', 'cv2', 'numpy', 'moviepy', 'PIL', 'imageio_ffmpeg']
hiddenimports += [
    'PyQt6.QtMultimedia',
    'PyQt6.QtMultimediaWidgets',
    'PyQt6.QtNetwork',
    'mutagen.oggvorbis',
    'mutagen.wave',
    'googleapiclient.discovery',
    'googleapiclient.http',
    'google_auth_oauthlib.flow',
    'google.oauth2.credentials',
    'google.auth.transport.requests',
]
tmp_ret = collect_all('vosk')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('PyQt6')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('moviepy')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('sounddevice')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('imageio_ffmpeg')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('googleapiclient')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='nyimbo',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    version=_WIN_VERSION_INFO,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/icons/logo.ico'],
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='nyimbo',
)

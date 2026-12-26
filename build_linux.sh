#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [[ ! -s version.txt ]]; then
    echo "Error: version.txt is missing or empty." >&2
    exit 1
fi

APP_NAME="nyimbo"
DISPLAY_NAME="Nyimbo"
VERSION="$(tr -d '[:space:]' < version.txt)"
VERSION="${VERSION#[vV]}"
if [[ -z "$VERSION" ]]; then
    echo "Error: version.txt is missing or empty." >&2
    exit 1
fi
DEB_ARCH="$(dpkg --print-architecture)"
BUILD_ARCH="$DEB_ARCH"
case "$DEB_ARCH" in
    amd64) BUILD_ARCH="x64" ;;
    i386) BUILD_ARCH="x86" ;;
    arm64) BUILD_ARCH="arm64" ;;
    armhf) BUILD_ARCH="armv7" ;;
esac

OS_ID="linux"
OS_VERSION_ID="unknown"
if [[ -r /etc/os-release ]]; then
    OS_ID="$(. /etc/os-release && printf '%s' "${ID:-linux}")"
    OS_VERSION_ID="$(. /etc/os-release && printf '%s' "${VERSION_ID:-unknown}")"
fi
OS_ID="$(printf '%s' "$OS_ID" | tr '[:upper:]' '[:lower:]' | tr -cs '[:alnum:].-' '-')"
OS_VERSION_ID="$(printf '%s' "$OS_VERSION_ID" | tr -cs '[:alnum:].-' '-')"
BUILD_DATE="$(date +%Y.%m.%d)"
BUILD_TIME="$(date +%H%M%S)"
BUILD_STEM="${DISPLAY_NAME}-v${VERSION}-${BUILD_DATE}-Linux-${OS_ID}-${OS_VERSION_ID}-${BUILD_ARCH}"
BUILD_ROOT="build/linux-${BUILD_DATE}-${BUILD_TIME}-${DEB_ARCH}"
PYI_DIST="${BUILD_ROOT}/pyinstaller-dist"
PYI_WORK="${BUILD_ROOT}/pyinstaller-work"
APP_DIR="/usr/share/${APP_NAME}"
PACKAGE_ROOT="${BUILD_ROOT}/package/${APP_NAME}_${VERSION}_${DEB_ARCH}"
DEB_PATH="dist/${BUILD_STEM}.deb"

mkdir -p "$PYI_DIST" "$PYI_WORK" "$PACKAGE_ROOT/DEBIAN" \
    "$PACKAGE_ROOT${APP_DIR}" "$PACKAGE_ROOT/usr/local/bin" \
    "$PACKAGE_ROOT/usr/share/icons/hicolor/256x256/apps" \
    "$PACKAGE_ROOT/usr/share/applications" dist

echo "Building ${BUILD_STEM}"

python3 -m venv "${BUILD_ROOT}/venv"
BUILD_PYTHON="${BUILD_ROOT}/venv/bin/python"
"$BUILD_PYTHON" -m pip install -r requirements.txt pyinstaller moviepy

set --
if [[ -f "config/youtube_oauth_client.json" ]]; then
    set -- --add-data "config/youtube_oauth_client.json:config"
fi

"$BUILD_PYTHON" -m PyInstaller --clean --noconfirm --onedir \
    --name "$APP_NAME" \
    --distpath "$PYI_DIST" \
    --workpath "$PYI_WORK" \
    --add-data "assets:assets" \
    --add-data "version.txt:." \
    --add-data "LICENSE:." \
    "$@" \
    --hidden-import PyQt6.QtCore \
    --hidden-import PyQt6.QtGui \
    --hidden-import PyQt6.QtWidgets \
    --hidden-import PyQt6.QtMultimedia \
    --hidden-import PyQt6.QtMultimediaWidgets \
    --hidden-import mutagen \
    --hidden-import mutagen.mp3 \
    --hidden-import mutagen.id3 \
    --hidden-import mutagen.flac \
    --hidden-import mutagen.mp4 \
    --hidden-import miniaudio \
    --hidden-import sounddevice \
    --hidden-import scipy.signal \
    --hidden-import vosk \
    --hidden-import imageio_ffmpeg \
    --hidden-import cv2 \
    --collect-all sounddevice \
    --collect-all PyQt6 \
    --collect-all vosk \
    --collect-all imageio_ffmpeg \
    --icon assets/icons/logo.png \
    --noconsole \
    main.py

if [[ ! -x "${PYI_DIST}/${APP_NAME}/${APP_NAME}" ]]; then
    echo "Error: PyInstaller did not produce the Linux executable." >&2
    exit 1
fi

cat > "${PACKAGE_ROOT}/DEBIAN/control" <<CONTROL
Package: ${APP_NAME}
Version: ${VERSION}
Architecture: ${DEB_ARCH}
Maintainer: Soko James <s0k0j4m3s@gmail.com>
Depends: libxcb-cursor0, libgl1, libegl1, libportaudio2
Description: Know The Lyrics - Desktop lyrics player
 Nyimbo is a desktop lyrics player featuring synced lyrics, playlist
 management, metadata editing, embedded lyrics, and floating lyrics.
Section: sound
Priority: optional
Homepage: https://github.com/sokojames/nyimbo
CONTROL

cat > "${PACKAGE_ROOT}/DEBIAN/postinst" <<POSTINST
#!/bin/bash
set -e

VERSION=\$(tr -d '[:space:]' < "${APP_DIR}/version.txt" 2>/dev/null | sed 's/^[vV]//' || true)
if [ -z "\${VERSION}" ]; then
    VERSION="unknown"
fi

ln -sf "${APP_DIR}/${APP_NAME}" /usr/local/bin/${APP_NAME}
chmod 755 "${APP_DIR}/${APP_NAME}" /usr/local/bin/${APP_NAME}
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications
fi
echo "${DISPLAY_NAME} v\${VERSION} installed successfully."
POSTINST
chmod 755 "${PACKAGE_ROOT}/DEBIAN/postinst"

cp -a "${PYI_DIST}/${APP_NAME}/." "${PACKAGE_ROOT}${APP_DIR}/"
cp -a assets "${PACKAGE_ROOT}${APP_DIR}/"
cp version.txt LICENSE "${PACKAGE_ROOT}${APP_DIR}/"
cp assets/icons/logo.png \
    "${PACKAGE_ROOT}/usr/share/icons/hicolor/256x256/apps/${APP_NAME}.png"

cat > "${PACKAGE_ROOT}/usr/share/applications/${APP_NAME}.desktop" <<DESKTOP
[Desktop Entry]
Name=${DISPLAY_NAME}
Comment=Know The Lyrics
Exec=/usr/local/bin/${APP_NAME}
Icon=${APP_NAME}
Terminal=false
Type=Application
Categories=Audio;Music;Player;
Keywords=lyrics;music;player;karaoke;sync;
DESKTOP

cat > "${PACKAGE_ROOT}/usr/local/bin/${APP_NAME}" <<LAUNCHER
#!/bin/bash
export QT_QPA_PLATFORM=xcb
exec ${APP_DIR}/${APP_NAME} "\$@"
LAUNCHER
chmod 755 "${PACKAGE_ROOT}/usr/local/bin/${APP_NAME}"

dpkg-deb --build --root-owner-group "$PACKAGE_ROOT" "$DEB_PATH"
echo "Created ${DEB_PATH}"

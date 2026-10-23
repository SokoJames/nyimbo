#!/bin/bash
set -e

# Read version
if [ ! -f "version.txt" ]; then
echo "Error: version.txt not found!"
exit 1
fi
VERSION=$(cat version.txt | tr -d '[:space:]')
APP_NAME="nyimbo"
PACKAGE="${APP_NAME}_${VERSION}_amd64"
APP_DIR="/usr/share/${APP_NAME}"

echo "======================================"
echo " Building ${APP_NAME} v${VERSION}"
echo "======================================"

# Clean previous builds
rm -rf build dist *.spec

echo ""
echo "[1/3] Installing build dependencies..."
pip install --upgrade pip
pip install pyinstaller PyQt6 mutagen miniaudio sounddevice numpy scipy

echo ""
echo "[2/3] Building executable with PyInstaller..."
pyinstaller --clean --onedir \
--name ${APP_NAME} \
--add-data "assets:assets" \
--add-data "version.txt:." \
--add-data "LICENSE:." \
--hidden-import PyQt6.QtCore \
--hidden-import PyQt6.QtGui \
--hidden-import PyQt6.QtWidgets \
--hidden-import mutagen \
--hidden-import mutagen.mp3 \
--hidden-import mutagen.id3 \
--hidden-import mutagen.flac \
--hidden-import mutagen.mp4 \
--hidden-import miniaudio \
--hidden-import sounddevice \
--hidden-import scipy.signal \
--collect-all sounddevice \
--collect-all PyQt6 \
--icon assets/icons/logo.png \
--noconsole \
main.py

echo ""
echo "[3/3] Creating .deb package..."

rm -rf "${PACKAGE}" "${PACKAGE}.deb"

mkdir -p "${PACKAGE}/DEBIAN"
mkdir -p "${PACKAGE}${APP_DIR}"
mkdir -p "${PACKAGE}/usr/local/bin"
mkdir -p "${PACKAGE}/usr/share/icons/hicolor/256x256/apps"
mkdir -p "${PACKAGE}/usr/share/applications"

# Create control file
cat > "${PACKAGE}/DEBIAN/control" << CONTROL
Package: ${APP_NAME}
Version: ${VERSION}
Architecture: amd64
Maintainer: Soko James <s0k0j4m3s@gmail.com>
Depends: libxcb-cursor0, libgl1, libegl1, libportaudio2
Description: Know The Lyrics - Desktop lyrics player
 Nyimbo is a professional desktop lyrics display application
 featuring synced lyrics (LRC format), auto-download from LRCLIB,
 playlist management, metadata editor, and floating lyrics widget.
 .
 Built with PyInstaller - no Python installation required.
Section: sound
Priority: optional
Homepage: https://github.com/SokoJames/nyimbo
CONTROL

# Create postinst script
cat > "${PACKAGE}/DEBIAN/postinst" << 'POSTINST'
#!/bin/bash
set -e

VERSION=$(cat /usr/share/nyimbo/version.txt 2>/dev/null | tr -d '[:space:]')
if [ -z "$VERSION" ]; then
    VERSION="unknown"
fi

ln -sf /usr/share/nyimbo/nyimbo /usr/local/bin/nyimbo 2>/dev/null || true
chmod 755 /usr/share/nyimbo/nyimbo
chmod 755 /usr/local/bin/nyimbo

if command -v update-desktop-database &> /dev/null; then
    update-desktop-database /usr/share/applications 2>/dev/null || true
fi

echo ""
echo "Nyimbo v${VERSION} installed successfully!"
echo "  Run: nyimbo"
echo ""

exit 0
POSTINST
chmod 755 "${PACKAGE}/DEBIAN/postinst"

# Copy executable
cp -r dist/${APP_NAME}/. "${PACKAGE}${APP_DIR}/"

# Copy assets and files
cp -r assets "${PACKAGE}${APP_DIR}/"
cp version.txt "${PACKAGE}${APP_DIR}/"
cp LICENSE "${PACKAGE}${APP_DIR}/" 2>/dev/null || true

# Copy icons
cp assets/icons/logo.png "${PACKAGE}/usr/share/icons/hicolor/256x256/apps/${APP_NAME}.png"

# Create desktop file
cat > "${PACKAGE}/usr/share/applications/${APP_NAME}.desktop" << DESKTOP
[Desktop Entry]
Name=Nyimbo
Comment=Know The Lyrics
Exec=/usr/local/bin/nyimbo
Icon=${APP_NAME}
Terminal=false
Type=Application
Categories=Audio;Music;Player;
Keywords=lyrics;music;player;karaoke;sync;
DESKTOP

# Create launcher script
# QT_QPA_PLATFORM=xcb is required: the floating lyrics widget relies on
# WindowStaysOnTopHint and QScreen.grabWindow() (for its live background
# sampling / adaptive text color). Neither is supported by native Wayland
# compositors (e.g. GNOME on Ubuntu) - always-on-top hints are ignored
# and grabWindow() silently returns a null pixmap. Forcing xcb routes the
# app through XWayland, where both features work normally.
cat > "${PACKAGE}/usr/local/bin/${APP_NAME}" << LAUNCHER
#!/bin/bash
export QT_QPA_PLATFORM=xcb
exec ${APP_DIR}/${APP_NAME} "\$@"
LAUNCHER
chmod 755 "${PACKAGE}/usr/local/bin/${APP_NAME}"

# Build the .deb
dpkg-deb --build "${PACKAGE}"

# Cleanup
rm -rf "${PACKAGE}"
rm -rf build dist *.spec

echo ""
echo "======================================"
echo " Done: ${PACKAGE}.deb"
echo "======================================"
echo ""
echo "To install:"
echo "  sudo dpkg -i ${PACKAGE}.deb"
echo ""
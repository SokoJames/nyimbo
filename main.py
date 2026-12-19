import json
import sys
import os

# --- CRITICAL: guard against --noconsole builds ---
# PyInstaller --noconsole sets sys.stdout/sys.stderr to None on Windows
# and on some Linux setups. Any library that writes to them (Qt, PIL,
# mutagen, warnings, tracebacks) will crash with AttributeError, and
# Qt swallows those crashes inside slots/timers silently - which makes
# the floating widget's timer-driven background sampling just stop.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from core.utils import app_logo_relative_path, build_app_icon, get_app_version
from core.windows_integration import (
    refresh_window_taskbar_icon,
    register_windows_file_associations,
    set_windows_app_id,
)
from ui.main_window import MainWindow

SINGLE_INSTANCE_SERVER_NAME = "NyimboSingleInstance"


def resource_path(relative_path: str) -> str:
    """Resolve a path to a bundled resource, working both from source
    and from a PyInstaller --onedir / --onefile build."""
    if getattr(sys, "frozen", False):
        # PyInstaller sets sys._MEIPASS to the bundle root.
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, relative_path)


def _forward_paths_to_running_instance(paths: list[str]) -> bool:
    if not paths:
        return False
    socket = QLocalSocket()
    socket.connectToServer(SINGLE_INSTANCE_SERVER_NAME)
    if not socket.waitForConnected(250):
        return False
    payload = json.dumps(paths).encode("utf-8")
    socket.write(payload)
    socket.flush()
    socket.waitForBytesWritten(500)
    socket.disconnectFromServer()
    return True


def main():
    set_windows_app_id()

    app = QApplication(sys.argv)
    app.setApplicationName("Nyimbo")
    app.setOrganizationName("Nyimbo")
    app.setApplicationVersion(get_app_version())

    external_paths = [
        arg for arg in sys.argv[1:] if arg and not arg.startswith("-") and os.path.exists(arg)
    ]
    if _forward_paths_to_running_instance(external_paths):
        sys.exit(0)

    icon_path = resource_path(app_logo_relative_path())
    if not os.path.exists(icon_path):
        icon_path = resource_path("assets/icons/logo.png")
    app_icon = build_app_icon(icon_path)
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    window = MainWindow()
    if not app_icon.isNull():
        window.setWindowIcon(app_icon)

    if getattr(sys, "frozen", False) and sys.platform == "win32":
        def _sync_windows_shell():
            register_windows_file_associations(sys.executable)
            if QGuiApplication.platformName() == "windows":
                refresh_window_taskbar_icon(int(window.winId()))

        QTimer.singleShot(250, _sync_windows_shell)

    server = QLocalServer(window)
    if not server.listen(SINGLE_INSTANCE_SERVER_NAME):
        QLocalServer.removeServer(SINGLE_INSTANCE_SERVER_NAME)
        server.listen(SINGLE_INSTANCE_SERVER_NAME)

    def _on_new_instance_connection():
        while server.hasPendingConnections():
            client = server.nextPendingConnection()
            if client is None:
                continue
            if client.waitForReadyRead(500):
                raw = bytes(client.readAll()).decode("utf-8", errors="ignore")
                try:
                    incoming_paths = json.loads(raw)
                except ValueError:
                    incoming_paths = []
                if isinstance(incoming_paths, list) and incoming_paths:
                    window.open_external_paths(incoming_paths)
            client.disconnectFromServer()
            client.deleteLater()

    server.newConnection.connect(_on_new_instance_connection)

    window.show()
    if external_paths:
        window.open_external_paths(external_paths)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
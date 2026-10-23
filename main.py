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

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QIcon
from ui.main_window import MainWindow


def resource_path(relative_path: str) -> str:
    """Resolve a path to a bundled resource, working both from source
    and from a PyInstaller --onedir / --onefile build."""
    if getattr(sys, "frozen", False):
        # PyInstaller sets sys._MEIPASS to the bundle root.
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, relative_path)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Nyimbo")
    app.setOrganizationName("Nyimbo")

    icon_path = resource_path("assets/icons/logo.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
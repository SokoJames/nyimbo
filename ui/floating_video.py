from PyQt6.QtWidgets import QDialog, QVBoxLayout, QApplication
from PyQt6.QtCore import Qt, QPoint, QSize, pyqtSignal
from PyQt6.QtGui import QColor, QPalette


class FloatingVideoWindow(QDialog):
    closed = pyqtSignal()
    return_requested = pyqtSignal()
    fullscreen_changed = pyqtSignal(bool)

    def __init__(self, video_widget, owner, fullscreen=False):
        super().__init__(
            owner,
            Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.video_widget = video_widget
        self.setWindowTitle("Nyimbo")
        self.setMinimumSize(120, 68)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QDialog { background-color: #000000; border: none; }")
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        self.setPalette(palette)
        self.setAutoFillBackground(True)
        self.return_to_main_after_fullscreen = False
        self._normal_position = None
        self._video_size = QSize(video_widget.video_size)
        video_widget.video_size_changed.connect(self._fit_to_video_size)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(video_widget)
        if not fullscreen:
            self.resize(400, 225)
            if self._video_size.width() > 0 and self._video_size.height() > 0:
                self._fit_to_video_size(self._video_size)
            else:
                self._fit_to_video_size(QSize(16, 9))

    def showEvent(self, event):
        super().showEvent(event)
        if self.isMinimized():
            self._force_show_unminimized()

    def moveEvent(self, event):
        super().moveEvent(event)
        if not self.isFullScreen():
            self._normal_position = QPoint(self.pos())
        self.video_widget._schedule_overlay_sync()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.video_widget._schedule_overlay_sync()

    def _force_show_unminimized(self):
        if not self.isVisible():
            self.show()
        state = self.windowState()
        if state & Qt.WindowState.WindowMinimized or not (
            state & Qt.WindowState.WindowActive
        ):
            self.setWindowState(
                (state & ~Qt.WindowState.WindowMinimized)
                | Qt.WindowState.WindowActive
            )
        self.raise_()

    def _fit_to_video_size(self, video_size):
        self._video_size = QSize(video_size)
        if (
            self.isFullScreen()
            or self._video_size.width() <= 0
            or self._video_size.height() <= 0
        ):
            return

        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        max_width = max(1, int(available.width() * 0.4))
        max_height = max(1, int(available.height() * 0.4))
        scale = min(
            400 / self._video_size.width(),
            225 / self._video_size.height(),
            max_width / self._video_size.width(),
            max_height / self._video_size.height(),
        )
        size = QSize(
            round(self._video_size.width() * scale),
            round(self._video_size.height() * scale),
        )
        self.resize(size)
        if self._normal_position is not None:
            self.move(self._normal_position)
        else:
            frame = self.frameGeometry()
            frame.moveBottomRight(available.bottomRight() - QPoint(24, 24))
            self.move(frame.topLeft())

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self._fit_to_video_size(self._video_size)
            self.fullscreen_changed.emit(False)
        else:
            self.showFullScreen()
            self.fullscreen_changed.emit(True)
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            if self.isFullScreen():
                self.toggle_fullscreen()
            else:
                self.return_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        self.closed.emit()
        super().closeEvent(event)

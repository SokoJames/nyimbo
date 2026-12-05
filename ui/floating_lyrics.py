from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QApplication
from PyQt6.QtCore import Qt, QRect
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
)


class OutlinedLabel(QLabel):
    def paintEvent(self, event):
        text = self.text()
        if not text:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        rect = self.contentsRect()
        metrics = QFontMetrics(self.font())
        lines = []
        for paragraph in text.splitlines() or [""]:
            words = paragraph.split()
            if not words:
                lines.append("")
                continue
            line = words[0]
            for word in words[1:]:
                candidate = f"{line} {word}"
                if metrics.horizontalAdvance(candidate) <= rect.width():
                    line = candidate
                else:
                    lines.append(line)
                    line = word
            lines.append(line)

        line_height = metrics.lineSpacing()
        baseline = rect.top() + (rect.height() - len(lines) * line_height) / 2 + metrics.ascent()
        outline = QPen(
            QColor(0, 0, 0),
            1.5,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        for line in lines:
            path = QPainterPath()
            x = rect.left() + (rect.width() - metrics.horizontalAdvance(line)) / 2
            path.addText(x, baseline, self.font(), line)
            painter.strokePath(path, outline)
            painter.fillPath(path, QColor(255, 255, 255))
            baseline += line_height


class FloatingLyrics(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.drag_pos = None
        self._locked_center = None  # anchor point that stays fixed across resizes
        self.setup_ui()
        self.hide()

    def setup_ui(self):
        self.setWindowTitle("Nyimbo")
        self.setMinimumSize(300, 60)
        self.resize(600, 100)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 5, 20, 5)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lyrics_label = OutlinedLabel("")
        self.lyrics_label.setFont(QFont("Segoe UI", 24, QFont.Weight.Bold))
        self.lyrics_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lyrics_label.setWordWrap(True)
        self.lyrics_label.setMinimumHeight(50)
        self.lyrics_label.setStyleSheet("background: transparent;")

        layout.addWidget(self.lyrics_label)

    # ---------- lifecycle ----------

    def showEvent(self, event):
        """Some WMs re-minimize Tool-style top-level windows whenever the
        parent window is minimized, even after .show() is called. Force
        the window out of the minimized state every time it becomes
        visible so it actually renders in the packaged build."""
        super().showEvent(event)
        self.setWindowState(
            (self.windowState() & ~Qt.WindowState.WindowMinimized)
            | Qt.WindowState.WindowActive
        )
        self.raise_()

    def _force_show_unminimized(self):
        """Public helper - call this after MainWindow.showMinimized() from
        a QTimer.singleShot(0, ...) so the WM has processed the parent's
        minimize before we try to re-show the widget."""
        self.show()
        self.setWindowState(
            (self.windowState() & ~Qt.WindowState.WindowMinimized)
            | Qt.WindowState.WindowActive
        )
        self.raise_()

    # ---------- lyrics updates ----------

    def update_lyrics(self, current_text, previous_text="", next_text=""):
        if current_text:
            self.lyrics_label.setText(current_text)
            self._resize_within_bounds()

    def clear_lyrics(self):
        self.lyrics_label.clear()
        self._resize_within_bounds()

    def update_progress(self, progress):
        pass

    # ---------- keep the widget inside the screen border ----------

    def _resize_within_bounds(self):
        """Resize to fit the text, but never exceed the current screen's
        available geometry. Crucially, the widget's CENTER point is kept
        fixed across resizes, so when lyric text changes length the box
        grows/shrinks in place instead of visibly drifting left/right or
        up/down. The only time the position itself changes is if the
        resize would otherwise push an edge off-screen."""
        screen = QGuiApplication.screenAt(self.geometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        available: QRect = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

        # Anchor: wherever the user last dragged it to (or its current
        # position, the first time this runs).
        anchor_center = self._locked_center if self._locked_center is not None else self.geometry().center()

        # Cap the label's width so wordWrap actually wraps instead of the
        # window growing past the screen edge.
        max_width = min(1000, available.width() - 40)
        self.lyrics_label.setMaximumWidth(max_width)

        self.adjustSize()

        # Clamp size itself to the available screen area.
        new_width = min(self.width(), available.width())
        new_height = min(self.height(), available.height())
        if (new_width, new_height) != (self.width(), self.height()):
            self.resize(new_width, new_height)

        # Re-center on the anchor point instead of leaving the old
        # top-left corner in place (that's what caused the drift).
        new_rect = self.geometry()
        new_rect.moveCenter(anchor_center)
        self.setGeometry(new_rect)

        self._clamp_position_to_screen(available)

        # Lock in the (possibly clamped) center as the new anchor so the
        # next resize keeps this exact spot.
        self._locked_center = self.geometry().center()

    def _clamp_position_to_screen(self, available: QRect = None):
        if available is None:
            screen = QGuiApplication.screenAt(self.geometry().center())
            if screen is None:
                screen = QApplication.primaryScreen()
            available = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

        geo = self.geometry()
        x = geo.x()
        y = geo.y()

        if x < available.left():
            x = available.left()
        if y < available.top():
            y = available.top()
        if x + geo.width() > available.right():
            x = available.right() - geo.width()
        if y + geo.height() > available.bottom():
            y = available.bottom() - geo.height()

        self.move(x, y)

    # ---------- dragging ----------

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            new_pos = event.globalPosition().toPoint() - self.drag_pos
            self.move(new_pos)
            self._clamp_position_to_screen()
            # Keep the anchor in sync live, so if a lyric update lands
            # mid-drag it doesn't snap back to the old spot.
            self._locked_center = self.geometry().center()
            event.accept()

    def mouseReleaseEvent(self, event):
        if self.drag_pos is not None:
            self.drag_pos = None
            # Lock this as the fixed position: future resizes (new lyric
            # lines, longer/shorter text, etc.) will anchor to this exact
            # center instead of drifting.
            self._locked_center = self.geometry().center()

    def mouseDoubleClickEvent(self, event):
        self.hide()
        if self.parent:
            self.parent.showNormal()
            self.parent.activateWindow()
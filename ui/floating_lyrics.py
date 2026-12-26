from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QApplication
from PyQt6.QtCore import Qt, QRect
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
)


class OutlinedLabel(QLabel):
    @staticmethod
    def wrapped_lines(text, metrics, max_width):
        max_width = max(1, max_width)
        lines = []
        for paragraph in text.splitlines() or [""]:
            line = ""
            for word in paragraph.split():
                parts = []
                part = ""
                for char in word:
                    candidate = part + char
                    if part and metrics.horizontalAdvance(candidate) > max_width:
                        parts.append(part)
                        part = char
                    else:
                        part = candidate
                if part:
                    parts.append(part)

                for index, chunk in enumerate(parts):
                    separator = " " if line and index == 0 else ""
                    candidate = line + separator + chunk
                    if line and metrics.horizontalAdvance(candidate) > max_width:
                        lines.append(line)
                        line = chunk
                    else:
                        line = candidate
            lines.append(line)
        return lines or [""]

    def paintEvent(self, event):
        text = self.text()
        if not text:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        rect = self.contentsRect()
        metrics = QFontMetrics(self.font())
        lines = self.wrapped_lines(text, metrics, rect.width())

        line_height = metrics.lineSpacing()
        baseline = (
            rect.top()
            + (rect.height() - len(lines) * line_height) / 2
            + metrics.ascent()
        )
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
        self._last_text = None
        self.setup_ui()
        self.hide()

    def setup_ui(self):
        self.setWindowTitle("Nyimbo")
        self.setMinimumSize(100, 40)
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
        self.lyrics_label.setFont(QFont("Segoe UI", 20, QFont.Weight.Bold))
        self.lyrics_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lyrics_label.setWordWrap(True)
        self.lyrics_label.setMinimumHeight(0)
        self.lyrics_label.setStyleSheet("background: transparent;")

        layout.addWidget(self.lyrics_label)

    # ---------- lifecycle ----------

    def showEvent(self, event):
        """Ensure Tool-style floating overlay is not left minimized without
        stealing focus or toggling WindowActive against other apps."""
        super().showEvent(event)
        state = self.windowState()
        if state & Qt.WindowState.WindowMinimized:
            self.setWindowState(state & ~Qt.WindowState.WindowMinimized)

    def _force_show_unminimized(self):
        """Public helper - call this after MainWindow.showMinimized() from
        a QTimer.singleShot(0, ...) so the WM has processed the parent's
        minimize before we try to re-show the widget."""
        if not self.isVisible():
            self.show()
        state = self.windowState()
        if state & Qt.WindowState.WindowMinimized:
            self.setWindowState(state & ~Qt.WindowState.WindowMinimized)
        self.raise_()

    # ---------- lyrics updates ----------

    def update_lyrics(self, current_text, previous_text="", next_text=""):
        if not current_text or current_text == self._last_text:
            return
        self._last_text = current_text
        self.lyrics_label.setText(current_text)
        self._resize_within_bounds()

    def clear_lyrics(self):
        if self._last_text == "" and not self.lyrics_label.text():
            return
        self._last_text = ""
        self.lyrics_label.clear()
        self._resize_within_bounds()

    def update_progress(self, progress):
        pass

    # ---------- keep the widget inside the screen border ----------

    def _resize_within_bounds(self):
        screen = QGuiApplication.screenAt(self.geometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        available: QRect = (
            screen.availableGeometry()
            if screen
            else QRect(0, 0, 1920, 1080)
        )
        anchor_center = (
            self._locked_center
            if self._locked_center is not None
            else self.geometry().center()
        )

        max_window_width = max(1, min(640, available.width()))
        max_window_height = max(1, available.height())
        max_label_width = max(1, max_window_width - 40)
        max_label_height = max(1, max_window_height - 10)
        text = self.lyrics_label.text()

        for point_size in range(20, 0, -1):
            font = QFont("Segoe UI", point_size, QFont.Weight.Bold)
            metrics = QFontMetrics(font)
            lines = OutlinedLabel.wrapped_lines(text, metrics, max_label_width)
            text_height = max(1, len(lines) * metrics.lineSpacing())
            if text_height <= max_label_height:
                break

        text_width = max(
            (metrics.horizontalAdvance(line) for line in lines),
            default=1,
        )
        window_width = max(
            min(300, max_window_width),
            min(max_window_width, text_width + 40),
        )
        label_width = max(1, window_width - 40)
        self.lyrics_label.setFont(font)
        self.lyrics_label.setMaximumWidth(max_label_width)
        self.lyrics_label.setFixedSize(label_width, text_height)
        self.resize(window_width, text_height + 10)

        new_rect = self.geometry()
        new_rect.moveCenter(anchor_center)
        self.setGeometry(new_rect)
        self._clamp_position_to_screen(available)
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
        if x + geo.width() - 1 > available.right():
            x = available.right() - geo.width() + 1
        if y + geo.height() - 1 > available.bottom():
            y = available.bottom() - geo.height() + 1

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
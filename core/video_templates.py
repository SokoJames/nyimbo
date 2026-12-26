from PyQt6.QtCore import Qt, QRectF, QTimer
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QAbstractButton, QButtonGroup, QGridLayout, QSizePolicy,
    QVBoxLayout, QWidget,
)

from config.themes import get_theme
from ui.video_templates import (
    DEFAULT_TEMPLATE_ID, VIDEO_TEMPLATES, render_frame,
)


class TemplateCard(QAbstractButton):
    def __init__(self, template):
        super().__init__()
        self.template_id = template["id"]
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(200, 120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.theme = get_theme("Dark")
        self.image = QImage()

    def paintEvent(self, event):
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = min(self.width() - 8, (self.height() - 8) * 16 / 9)
        height = width * 9 / 16
        rect = QRectF((self.width() - width) / 2,
                      (self.height() - height) / 2, width, height)
        if not self.image.isNull():
            # Scale to the exact device pixels so thumbnails stay sharp.
            dpr = self.devicePixelRatioF()
            scaled = self.image.scaled(
                round(width * dpr), round(height * dpr),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            clip = QPainterPath()
            clip.addRoundedRect(rect, 8, 8)
            p.setClipPath(clip)
            p.drawImage(rect, scaled)
            p.setClipping(False)
        if self.isChecked():
            pen = QPen(QColor(t["accent"]), 3)
        elif self.underMouse() or self.hasFocus():
            pen = QPen(QColor(t["text_secondary"]), 2)
        else:
            pen = QPen(QColor(t["border"]), 1)
        p.setPen(pen)
        p.drawRoundedRect(rect, 8, 8)


class VideoTemplatesPage(QWidget):
    def __init__(self, parent_window):
        super().__init__()
        self.parent_window = parent_window
        self.mode = "record"
        self.selected_template_id = DEFAULT_TEMPLATE_ID
        self._group = QButtonGroup(self)
        self._cards = []

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        grid = QGridLayout()
        grid.setSpacing(12)
        for index, template in enumerate(VIDEO_TEMPLATES):
            card = TemplateCard(template)
            card.clicked.connect(
                lambda _=False, key=template["id"]: self._start_recording(key))
            self._group.addButton(card)
            self._cards.append(card)
            grid.addWidget(card, index // 3, index % 3)
        root.addLayout(grid, 1)
        # Follows the song while the picker is open.
        self._shown = None
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._update_thumbnails)
        self.select_template(self.selected_template_id)
        self.apply_theme(get_theme("Dark" if parent_window.dark_mode else "Light"))

    def apply_theme(self, t):
        for card in self._cards:
            card.theme = t
            card.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def refresh(self):
        self._shown = None
        self._update_thumbnails()

    def set_mode(self, mode):
        if mode not in {"record", "dashboard"}:
            raise ValueError(f"Unsupported video template mode: {mode}")
        self.mode = mode

    def _lyric_lines(self):
        """Previous, current and next line at the playback position."""
        window = self.parent_window
        engine = window.lyrics_engine
        if not engine.has_lyrics():
            return "", "", ""
        position_ms = window._get_lyrics_sync_position() * 1000
        current, index = engine.get_current_lyric(position_ms)
        if index < 0:
            return "", "", engine.lyrics[0][1]
        return (engine.get_previous(index) or "", current or "",
                engine.get_next(index) or "")

    def _update_thumbnails(self):
        window = self.parent_window
        dashboard = window.dashboard
        previous, current, following = self._lyric_lines()
        title = dashboard.title_label.text()
        artist = dashboard.artist_label.text()
        card = self._cards[0]
        fitted = min(card.width() - 8, (card.height() - 8) * 16 / 9)
        width = max(320, round(fitted * self.devicePixelRatioF()))
        height = round(width * 9 / 16)

        shown = (title, artist, previous, current, following,
                 window.current_cover_data, width)
        if shown == self._shown:
            return  # Redraw only when something visible has changed.
        self._shown = shown

        for card in self._cards:
            frame = render_frame(
                card.template_id, title=title, artist=artist,
                current=current, previous=previous, following=following,
                cover_data=window.current_cover_data,
                width=width, height=height,
            )
            card.image = QImage(frame.data, width, height, width * 3,
                                QImage.Format.Format_BGR888).copy()
            card.update()

    def select_template(self, template_id):
        self.selected_template_id = template_id
        for card in self._cards:
            card.setChecked(card.template_id == template_id)

    def _start_recording(self, template_id):
        self.select_template(template_id)
        window = self.parent_window
        if self.mode == "dashboard":
            window.set_dashboard_template(template_id)
            return
        recorder = getattr(window, "video_recorder", None)
        if window.audio.file_path and not getattr(recorder, "is_recording", False):
            window.start_video_recording(template_id)


class TemplateStage(QWidget):
    """Live template preview embedded in the dashboard."""

    def __init__(self, parent_window):
        super().__init__()
        self.parent_window = parent_window
        self.template_id = ""
        self._edit_button = None
        self._image = QImage()
        self._shown = None
        self.setMinimumSize(320, 180)
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._refresh)

    def attach_edit_button(self, button):
        self._edit_button = button
        button.setParent(self)
        button.setStyleSheet(
            "QToolButton { background: transparent; border: none; padding: 0px; } "
            "QToolButton:hover { background: rgba(20, 20, 24, 90); }"
        )
        button.show()
        self._position_edit_button()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_edit_button()

    def _position_edit_button(self):
        if self._edit_button is not None:
            self._edit_button.move(self.width() - 44, 10)
            self._edit_button.raise_()

    def set_template(self, template_id):
        self.template_id = template_id or ""
        self._shown = None
        if self.template_id:
            self._timer.start()
            self._refresh()
        else:
            self._timer.stop()
            self._image = QImage()
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self.template_id:
            self._timer.start()
            self._refresh()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def _refresh(self):
        if not self.template_id or not self.isVisible():
            return
        window = self.parent_window
        if window.isMinimized():
            return
        from PyQt6.QtWidgets import QApplication
        qapp = QApplication.instance()
        if qapp is not None and qapp.applicationState() != Qt.ApplicationState.ApplicationActive:
            return
        dashboard = window.dashboard
        previous, current, following = dashboard.video_templates_page._lyric_lines()
        title = dashboard.title_label.text()
        artist = dashboard.artist_label.text()
        dpr = self.devicePixelRatioF()
        # Size preview to actual on-screen pixels (capped at 1280px wide) so
        # background multitasking stays smooth; exports still use full 1080p.
        width = min(1280, max(640, round(self.width() * dpr)))
        height = round(width * 9 / 16)
        pos_bucket = int(window._get_lyrics_sync_position() * 2) if self.template_id else 0
        shown = (
            self.template_id, title, artist, previous, current, following,
            window.current_cover_data, width, height, pos_bucket,
        )
        if shown == self._shown:
            return
        self._shown = shown
        frame = render_frame(
            self.template_id,
            title=title,
            artist=artist,
            current=current,
            previous=previous,
            following=following,
            cover_data=window.current_cover_data,
            width=width,
            height=height,
            position_seconds=window._get_lyrics_sync_position(),
            show_logo=False,
        )
        self._image = QImage(frame.data, width, height, width * 3,
                             QImage.Format.Format_BGR888).copy()
        self.update()

    def paintEvent(self, event):
        if self._image.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(QRectF(self.rect()), self._image)
        self._position_edit_button()

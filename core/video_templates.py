from PyQt6.QtCore import Qt, QRectF, QTimer
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QAbstractButton, QButtonGroup, QGridLayout, QSizePolicy,
    QVBoxLayout, QWidget,
)

from config.themes import get_theme
from ui.video_templates import (
    DEFAULT_TEMPLATE_ID, VIDEO_TEMPLATES, W, H, draw_reactive_overlay, render_frame,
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
        self._spectrum = [0.0] * 48
        self._beat_level = 0.0
        self.setMinimumSize(320, 180)
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._refresh)
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(16)
        self._resize_timer.timeout.connect(self._refresh)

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
        if self.template_id and self.isVisible():
            self._resize_timer.start()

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

    def set_audio_levels(self, levels, beat_level=0.0):
        """Feed live FFT spectrum and beat energy for beat-reactive templates."""
        values = [
            max(0.0, min(1.0, float(level)))
            for level in (() if levels is None else levels)
        ]
        if not values:
            values = [0.0] * len(self._spectrum)
        if len(values) != len(self._spectrum):
            self._spectrum = [0.0] * len(values)
        new_spectrum = []
        changed = False
        for current, target in zip(self._spectrum, values):
            updated = current + (target - current) * (0.72 if target > current else 0.26)
            if abs(updated - current) >= 0.004:
                changed = True
            new_spectrum.append(updated)
        self._spectrum = new_spectrum

        target_beat = max(0.0, min(1.0, float(beat_level)))
        updated_beat = self._beat_level + (target_beat - self._beat_level) * (
            0.75 if target_beat > self._beat_level else 0.24
        )
        if abs(updated_beat - self._beat_level) >= 0.01:
            changed = True
        self._beat_level = updated_beat

        if changed and self.isVisible() and self.template_id in ("bars", "pulse"):
            self.update()

    def clear_audio_levels(self):
        """Reset reactive bars/pulse to calm resting state when paused or stopped."""
        had_energy = any(v > 0.001 for v in self._spectrum) or self._beat_level > 0.001
        self._spectrum = [0.0] * len(self._spectrum)
        self._beat_level = 0.0
        if had_energy and self.isVisible() and self.template_id in ("bars", "pulse"):
            self.update()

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
        # Render at the stage's actual aspect ratio (capped at 1280px on the
        # longest side) so collapsing or widening the sidebar never stretches
        # the artwork or lyrics.
        widget_w = max(1, self.width())
        widget_h = max(1, self.height())
        raw_w = round(widget_w * dpr)
        raw_h = round(widget_h * dpr)
        scale_down = min(1.0, 1280.0 / max(1, raw_w, raw_h))
        width = max(320, round(raw_w * scale_down))
        height = max(180, round(raw_h * scale_down))
        pos_bucket = int(window._get_lyrics_sync_position() * 2) if self.template_id else 0
        shown = (
            self.template_id, title, artist, previous, current, following,
            window.current_cover_data, width, height, pos_bucket,
        )
        if shown == self._shown:
            return
        self._shown = shown
        live_overlay = self.template_id in ("bars", "pulse")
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
            include_reactive=not live_overlay,
        )
        self._image = QImage(frame.data, width, height, width * 3,
                             QImage.Format.Format_BGR888).copy()
        self.update()

    def paintEvent(self, event):
        if self._image.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        img_w = self._image.width()
        img_h = self._image.height()
        if img_w > 0 and img_h > 0 and rect.width() > 0 and rect.height() > 0:
            scale = max(rect.width() / img_w, rect.height() / img_h)
            draw_w = img_w * scale
            draw_h = img_h * scale
            target = QRectF(
                rect.x() + (rect.width() - draw_w) / 2,
                rect.y() + (rect.height() - draw_h) / 2,
                draw_w,
                draw_h,
            )
            painter.drawImage(target, self._image)
            if self.template_id in ("bars", "pulse"):
                logical_scale = min(target.width() / W, target.height() / H)
                ox = target.x() + (target.width() - W * logical_scale) / 2
                oy = target.y() + (target.height() - H * logical_scale) / 2
                painter.save()
                painter.translate(ox, oy)
                painter.scale(logical_scale, logical_scale)
                pos = self.parent_window._get_lyrics_sync_position()
                draw_reactive_overlay(
                    painter,
                    self.template_id,
                    spectrum=self._spectrum,
                    beat_level=self._beat_level,
                    position_seconds=pos,
                )
                painter.restore()
        self._position_edit_button()

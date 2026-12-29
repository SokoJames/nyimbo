import re
from functools import lru_cache

from PyQt6.QtWidgets import (
    QApplication, QFrame, QWidget, QVBoxLayout, QHBoxLayout, QToolButton,
)
from PyQt6.QtCore import Qt, QTimer, QEvent, QPoint, QRect, QSize, pyqtSignal
from PyQt6.QtGui import (
    QColor, QCursor, QFont, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap,
)
from PyQt6.QtMultimediaWidgets import QVideoWidget


@lru_cache(maxsize=24)
def outlined_icon(kind, foreground="#ffffff", outline="#000000"):
    paths = {
        "popout": [
            [(3, 8), (16, 8), (16, 21), (3, 21), (3, 8)],
            [(10, 15), (21, 4), (14, 4)],
            [(21, 4), (21, 11)],
        ],
        "return": [
            [(3, 8), (16, 8), (16, 21), (3, 21), (3, 8)],
            [(20, 13), (13, 13), (13, 6)],
            [(13, 6), (10, 9)],
            [(13, 6), (16, 9)],
        ],
        "fullscreen": [
            [(8, 4), (4, 4), (4, 8)],
            [(16, 4), (20, 4), (20, 8)],
            [(4, 16), (4, 20), (8, 20)],
            [(20, 16), (20, 20), (16, 20)],
        ],
        "exit_fullscreen": [
            [(4, 8), (8, 8), (8, 4)],
            [(16, 4), (16, 8), (20, 8)],
            [(8, 16), (8, 20), (4, 20)],
            [(20, 16), (16, 16), (16, 20)],
        ],
        "edit": [
            [(5, 18), (16, 7), (21, 12), (10, 23), (5, 23), (5, 18)],
            [(14, 9), (19, 14)],
        ],
        "captions_on": [
            [(3, 5), (21, 5), (21, 17), (3, 17), (3, 5)],
            [(10.5, 8.5), (7.5, 8.5), (6.5, 9.5), (6.5, 12.5), (7.5, 13.5), (10.5, 13.5)],
            [(17.5, 8.5), (14.5, 8.5), (13.5, 9.5), (13.5, 12.5), (14.5, 13.5), (17.5, 13.5)],
            [(6, 20), (18, 20)],
        ],
        "captions_off": [
            [(3, 5), (21, 5), (21, 17), (3, 17), (3, 5)],
            [(10.5, 8.5), (7.5, 8.5), (6.5, 9.5), (6.5, 12.5), (7.5, 13.5), (10.5, 13.5)],
            [(17.5, 8.5), (14.5, 8.5), (13.5, 9.5), (13.5, 12.5), (14.5, 13.5), (17.5, 13.5)],
            [(4, 19), (20, 3)],
        ],
    }[kind]

    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(2, 2)

    for points in paths:
        path = QPainterPath()
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        painter.setPen(
            QPen(
                QColor(outline),
                3.2,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.drawPath(path)
        painter.setPen(
            QPen(
                QColor(foreground),
                1.6,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.drawPath(path)

    painter.end()
    return QIcon(pixmap)


class VideoCaptionOverlay(QWidget):
    """Responsive subtitle overlay, sized to the visible video frame."""

    WORD_PATTERN = re.compile(r"\w+(?:['’]\w+)*", re.UNICODE)

    def __init__(self, parent=None):
        super().__init__(
            parent,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.current_text = ""
        self.active_word_index = -1
        self._opacity = 0.0
        self._fade_timer = QTimer()
        self._fade_timer.timeout.connect(self._update_fade)
        self._fade_timer.setInterval(16)  # ~60fps

    def set_caption(self, text, active_word_index=-1):
        """Update the caption text, with a quick fade-in on change."""
        text = text or ""
        text_changed = text != self.current_text
        word_changed = active_word_index != self.active_word_index
        if text_changed:
            self.current_text = text
            self._opacity = 0.0 if text else 1.0
            if text:
                self._fade_timer.start()
        self.active_word_index = active_word_index
        if text and (text_changed or not self.isVisible()):
            if self.parentWidget():
                self.parentWidget()._sync_caption_overlay()
            else:
                self.show()
        if text_changed or word_changed:
            self.update()
        if not text:
            self.hide()

    def _update_fade(self):
        if self._opacity < 1.0:
            self._opacity = min(1.0, self._opacity + 0.15)
            self.update()
        else:
            self._fade_timer.stop()

    def paintEvent(self, event):
        """Draw wrapped, outlined subtitles without clipping small pop-outs."""
        if not self.current_text:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        max_text_width = max(40, self.width() - 32)
        max_lines = max(1, min(3, self.height() // 20))
        font_size = max(
            10,
            min(16, round(min(self.width() / 45, self.height() / 20))),
        )
        lines = []
        active_position = None
        font = None
        fm = None

        for size in range(font_size, 9, -1):
            font = QFont("Segoe UI", size, QFont.Weight.Bold)
            painter.setFont(font)
            fm = painter.fontMetrics()
            lines, active_position = self._wrap_caption(
                self.current_text,
                fm,
                max_text_width,
                self.active_word_index,
            )
            if len(lines) <= max_lines:
                break

        if len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = fm.elidedText(
                lines[-1], Qt.TextElideMode.ElideRight, max_text_width
            )
            if active_position is not None:
                active_line, active_start, active_word = active_position
                if (
                    active_line >= max_lines
                    or active_start + len(active_word) > len(lines[-1])
                ):
                    active_position = None

        fill_alpha = int(255 * self._opacity)
        line_spacing = fm.height() + 2
        last_baseline = self.height() - 18 - fm.descent()
        first_baseline = last_baseline - (len(lines) - 1) * line_spacing
        for line_index, text in enumerate(lines):
            text_width = fm.horizontalAdvance(text)
            x = (self.width() - text_width) / 2
            baseline = first_baseline + line_index * line_spacing
            path = QPainterPath()
            path.addText(x, baseline, font, text)
            painter.setPen(
                QPen(
                    QColor(0, 0, 0, fill_alpha),
                    3.5,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.drawPath(path)
            painter.fillPath(path, QColor(255, 255, 255, fill_alpha))
            if active_position and active_position[0] == line_index:
                active_path = QPainterPath()
                active_path.addText(
                    x + fm.horizontalAdvance(text[:active_position[1]]),
                    baseline,
                    font,
                    active_position[2],
                )
                highlight = self.palette().highlight().color()
                highlight.setAlpha(fill_alpha)
                painter.fillPath(active_path, highlight)

    def _wrap_caption(self, text, font_metrics, max_width, active_word_index):
        lines = []
        line = ""
        word_index = 0
        active_position = None
        for chunk_match in re.finditer(r"\S+", text):
            chunk = chunk_match.group()
            candidate = f"{line} {chunk}".strip()
            if line and font_metrics.horizontalAdvance(candidate) > max_width:
                lines.append(line)
                line = chunk
            else:
                line = candidate

            chunk_start = len(line) - len(chunk)
            for word_match in self.WORD_PATTERN.finditer(chunk):
                if word_index == active_word_index:
                    active_position = (
                        len(lines),
                        chunk_start + word_match.start(),
                        word_match.group(),
                    )
                word_index += 1
        if line:
            lines.append(line)
        return lines or [""], active_position


class VideoControlOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(
            parent,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Sleek dark frosted pill with solid translucent alpha so the entire
        # hitbox is clickable on Windows layered windows (note: never use
        # rgba(..., 1) in QSS because Qt parses 1 as 1.0 opaque!).
        self.setStyleSheet(
            "QFrame#videoControlPill {"
            " background-color: rgba(15, 15, 18, 175);"
            " border: 1px solid rgba(255, 255, 255, 28);"
            " border-radius: 10px;"
            "}"
            "QToolButton {"
            " background-color: transparent;"
            " border: none;"
            " border-radius: 7px;"
            " padding: 4px;"
            " outline: none;"
            "}"
            "QToolButton:hover {"
            " background-color: rgba(255, 255, 255, 36);"
            "}"
            "QToolButton:pressed {"
            " background-color: rgba(255, 255, 255, 58);"
            "}"
            "QToolButton:checked {"
            " background-color: rgba(255, 255, 255, 26);"
            "}"
            "QToolButton:checked:hover {"
            " background-color: rgba(255, 255, 255, 48);"
            "}"
        )
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._pill = QFrame(self)
        self._pill.setObjectName("videoControlPill")
        outer.addWidget(self._pill)

        layout = QHBoxLayout(self._pill)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(4)

        self.popout_button = QToolButton(self._pill)
        self.popout_button.setFixedSize(34, 34)
        self.popout_button.setIconSize(QSize(20, 20))
        self.popout_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.popout_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.popout_button.setToolTip("Pop video out")
        self.popout_button.setAccessibleName("Pop video out")
        layout.addWidget(self.popout_button)

        self.captions_button = QToolButton(self._pill)
        self.captions_button.setFixedSize(34, 34)
        self.captions_button.setIconSize(QSize(20, 20))
        self.captions_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.captions_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.captions_button.setCheckable(True)
        layout.addWidget(self.captions_button)

        self.edit_lyrics_button = QToolButton(self._pill)
        self.edit_lyrics_button.setFixedSize(34, 34)
        self.edit_lyrics_button.setIconSize(QSize(20, 20))
        self.edit_lyrics_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.edit_lyrics_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_lyrics_button.setIcon(
            outlined_icon("edit", "#f5f5f5", "#101014")
        )
        self.edit_lyrics_button.setToolTip("Edit video lyrics")
        self.edit_lyrics_button.setAccessibleName("Edit video lyrics")
        layout.addWidget(self.edit_lyrics_button)

        self.fullscreen_button = QToolButton(self._pill)
        self.fullscreen_button.setFixedSize(34, 34)
        self.fullscreen_button.setIconSize(QSize(20, 20))
        self.fullscreen_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.fullscreen_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fullscreen_button.setToolTip("Full screen")
        self.fullscreen_button.setAccessibleName("Full screen")
        layout.addWidget(self.fullscreen_button)
        self.adjustSize()

        self.popout_button.clicked.connect(self._trigger_popout)
        self.captions_button.clicked.connect(self._trigger_captions)
        self.edit_lyrics_button.clicked.connect(self._trigger_edit_lyrics)
        self.fullscreen_button.clicked.connect(self._trigger_fullscreen)
        self.set_detached(False)
        self.set_captions_enabled(True)
        self.set_fullscreen(False)

    def _trigger_popout(self):
        self.hide()
        self.parentWidget().popout_requested.emit()

    def _trigger_captions(self):
        self.parentWidget().set_captions_enabled(
            self.captions_button.isChecked(), emit_signal=True
        )

    def _trigger_edit_lyrics(self):
        self.hide()
        self.parentWidget().edit_lyrics_requested.emit()

    def _trigger_fullscreen(self):
        self.hide()
        self.parentWidget().fullscreen_requested.emit()

    def set_captions_enabled(self, enabled):
        enabled = bool(enabled)
        self.captions_button.setChecked(enabled)
        self.captions_button.setIcon(
            outlined_icon("captions_on" if enabled else "captions_off", "#f5f5f5", "#101014")
        )
        label = (
            "Disable video lyrics (captions)"
            if enabled
            else "Enable video lyrics (captions)"
        )
        self.captions_button.setToolTip(label)
        self.captions_button.setAccessibleName(label)

    def set_detached(self, detached):
        self.popout_button.setIcon(
            outlined_icon("return" if detached else "popout", "#f5f5f5", "#101014")
        )
        self.popout_button.setToolTip(
            "Return to Nyimbo" if detached else "Pop video out"
        )
        self.popout_button.setAccessibleName(
            "Return to Nyimbo" if detached else "Pop video out"
        )

    def set_fullscreen(self, fullscreen):
        self.fullscreen_button.setVisible(not fullscreen)
        self.fullscreen_button.setIcon(
            outlined_icon("exit_fullscreen" if fullscreen else "fullscreen", "#f5f5f5", "#101014")
        )
        self.fullscreen_button.setToolTip(
            "Exit full screen" if fullscreen else "Full screen"
        )
        self.fullscreen_button.setAccessibleName(
            "Exit full screen" if fullscreen else "Full screen"
        )
        self.adjustSize()


class VideoWidget(QWidget):
    """Widget for displaying video with lyrics overlay."""

    popout_requested = pyqtSignal()
    fullscreen_requested = pyqtSignal()
    edit_lyrics_requested = pyqtSignal()
    captions_toggled = pyqtSignal(bool)
    video_size_changed = pyqtSignal(QSize)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("videoWidget")
        self.setMinimumSize(320, 180)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#videoWidget { background-color: #000000; border: none; }")
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        self.setPalette(palette)
        self.setAutoFillBackground(True)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        self.video_surface = QVideoWidget()
        self.video_surface.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video_surface.setStyleSheet(
            "QVideoWidget { background-color: #000000; border: none; padding: 0px; }"
        )
        surface_palette = self.video_surface.palette()
        surface_palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        self.video_surface.setPalette(surface_palette)
        self.video_surface.setAutoFillBackground(True)
        self.video_surface.setMinimumSize(320, 180)
        self.video_surface.setMouseTracking(True)
        layout.addWidget(self.video_surface)
        # Some media backends leave a one-pixel bright seam at the video
        # surface's right edge when scaling to the widget bounds; ensure the
        # mask itself paints pure black via WA_StyledBackground + palette.
        self._video_edge_mask = QWidget(self.video_surface)
        self._video_edge_mask.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        self._video_edge_mask.setAttribute(
            Qt.WidgetAttribute.WA_StyledBackground, True
        )
        self._video_edge_mask.setStyleSheet("background-color: #000000; border: none;")
        mask_palette = self._video_edge_mask.palette()
        mask_palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        self._video_edge_mask.setPalette(mask_palette)
        self._video_edge_mask.setAutoFillBackground(True)
        self._video_edge_mask.raise_()
        self.video_surface.installEventFilter(self)
        self.video_size = QSize()
        self.video_surface.videoSink().videoSizeChanged.connect(
            self._on_video_size_changed
        )
        
        self.lyrics_overlay = VideoCaptionOverlay(self)
        self.controls_overlay = VideoControlOverlay(self)
        self.controls_overlay.setMouseTracking(True)
        self.controls_overlay.installEventFilter(self)
        self.controls_overlay._pill.setMouseTracking(True)
        self.controls_overlay._pill.installEventFilter(self)
        for button in (
            self.controls_overlay.popout_button,
            self.controls_overlay.captions_button,
            self.controls_overlay.edit_lyrics_button,
            self.controls_overlay.fullscreen_button,
        ):
            button.setMouseTracking(True)
            button.installEventFilter(self)
        self._captions_enabled = True
        self._overlay_sync_timer = QTimer(self)
        self._overlay_sync_timer.setSingleShot(True)
        self._overlay_sync_timer.setInterval(16)
        self._overlay_sync_timer.timeout.connect(self._sync_video_overlays)
        self._controls_hide_timer = QTimer(self)
        self._controls_hide_timer.setSingleShot(True)
        self._controls_hide_timer.setInterval(2200)
        self._controls_hide_timer.timeout.connect(
            self._hide_controls_if_pointer_outside
        )
        self._is_fullscreen = False
        self._is_detached = False
        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(
                self._on_application_state_changed
            )
        
    def resizeEvent(self, event):
        """Keep captions aligned with the native video surface."""
        super().resizeEvent(event)
        self._position_video_edge_mask()
        self._schedule_overlay_sync()

    def _position_video_edge_mask(self):
        if not hasattr(self, "_video_edge_mask"):
            return
        surface = self.video_surface
        self._video_edge_mask.setGeometry(
            max(0, surface.width() - 3), 0, min(3, surface.width()), surface.height()
        )
        self._video_edge_mask.raise_()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._schedule_overlay_sync()

    def eventFilter(self, watched, event):
        if watched is self.video_surface:
            if event.type() in (
                QEvent.Type.Move,
                QEvent.Type.Resize,
                QEvent.Type.Show,
            ):
                self._position_video_edge_mask()
                self._schedule_overlay_sync()
            elif event.type() == QEvent.Type.Enter:
                if not self._is_fullscreen:
                    self._controls_hide_timer.stop()
                self._sync_controls_overlay()
            elif event.type() == QEvent.Type.MouseMove:
                if self._is_fullscreen:
                    self._reveal_fullscreen_controls()
                elif not self.controls_overlay.isVisible():
                    self._sync_controls_overlay()
            elif event.type() == QEvent.Type.Leave:
                self._controls_hide_timer.start()
            elif event.type() == QEvent.Type.Hide:
                if hasattr(self, "lyrics_overlay"):
                    self.lyrics_overlay.hide()
                    self.controls_overlay.hide()
        elif (
            watched is self.controls_overlay
            or watched is self.controls_overlay._pill
            or watched.parent() is self.controls_overlay
            or watched.parent() is self.controls_overlay._pill
        ):
            if event.type() == QEvent.Type.Enter:
                if not self._is_fullscreen:
                    self._controls_hide_timer.stop()
                if not self.controls_overlay.isVisible():
                    self._sync_controls_overlay()
            elif event.type() == QEvent.Type.MouseMove:
                if self._is_fullscreen:
                    self._reveal_fullscreen_controls()
                elif not self.controls_overlay.isVisible():
                    self._sync_controls_overlay()
            elif event.type() == QEvent.Type.Leave:
                self._controls_hide_timer.start()
        return super().eventFilter(watched, event)

    def set_detached(self, detached):
        self._is_detached = bool(detached)
        self.controls_overlay.set_detached(self._is_detached)
        self._update_aspect_ratio_mode()
        self._schedule_overlay_sync()

    def _update_aspect_ratio_mode(self):
        # Always preserve native aspect ratio (like YouTube) so videos of any
        # resolution (4:3, 16:9, 21:9, 9:16) fit cleanly inside the pure-black
        # theater stage without cropping or stretching.
        if self.video_surface.aspectRatioMode() != Qt.AspectRatioMode.KeepAspectRatio:
            self.video_surface.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)

    def _on_application_state_changed(self, _state):
        self._sync_video_overlays()

    def _application_can_show_overlays(self):
        app = QApplication.instance()
        if app is not None:
            if app.activeModalWidget() is not None:
                return False
            if not self._is_detached:
                if app.applicationState() != Qt.ApplicationState.ApplicationActive:
                    return False
                active_win = app.activeWindow()
                host_win = self.window()
                if (
                    active_win is not None
                    and host_win is not None
                    and active_win is not host_win
                    and active_win is not self.controls_overlay
                    and active_win is not self.lyrics_overlay
                ):
                    return False
        return True

    def set_fullscreen(self, fullscreen):
        self._is_fullscreen = bool(fullscreen)
        self.controls_overlay.set_fullscreen(self._is_fullscreen)
        self._controls_hide_timer.stop()
        self.controls_overlay.hide()

    def _reveal_fullscreen_controls(self):
        self._controls_hide_timer.start()
        self._sync_controls_overlay()

    def _on_video_size_changed(self):
        size = self.video_surface.videoSink().videoSize()
        if size == self.video_size:
            return
        self.video_size = QSize(size)
        self._update_aspect_ratio_mode()
        self.video_size_changed.emit(QSize(size))
        self._schedule_overlay_sync()

    def _schedule_overlay_sync(self):
        if not self._overlay_sync_timer.isActive():
            self._overlay_sync_timer.start()

    def _sync_video_overlays(self):
        self._sync_caption_overlay()
        self._sync_controls_overlay()

    def is_captions_enabled(self):
        return self._captions_enabled

    def set_captions_enabled(self, enabled, emit_signal=False):
        enabled = bool(enabled)
        changed = enabled != self._captions_enabled
        self._captions_enabled = enabled
        self.controls_overlay.set_captions_enabled(enabled)
        self._sync_caption_overlay()
        if emit_signal and changed:
            self.captions_toggled.emit(enabled)

    def _sync_caption_overlay(self):
        if not hasattr(self, "lyrics_overlay"):
            return
        if (
            not self._captions_enabled
            or not self.lyrics_overlay.current_text
            or not self.video_surface.isVisible()
            or not self._application_can_show_overlays()
        ):
            self.lyrics_overlay.hide()
            return
        content_rect = self._caption_content_rect()
        origin = self.video_surface.mapToGlobal(content_rect.topLeft())
        geometry = QRect(origin, content_rect.size())
        changed = self.lyrics_overlay.geometry() != geometry
        if changed:
            self.lyrics_overlay.setGeometry(geometry)
        if not self.lyrics_overlay.isVisible():
            self.lyrics_overlay.show()
            self.lyrics_overlay.raise_()
        elif changed:
            self.lyrics_overlay.raise_()

    def _sync_controls_overlay(self):
        if not hasattr(self, "controls_overlay"):
            return
        if (
            not self.video_surface.isVisible()
            or not self._application_can_show_overlays()
        ):
            self.controls_overlay.hide()
            return
        surface_rect = self.video_surface.rect()
        origin = self.video_surface.mapToGlobal(surface_rect.topLeft())
        x = origin.x() + surface_rect.width() - self.controls_overlay.width() - 14
        y = origin.y() + 14
        geometry = QRect(QPoint(x, y), self.controls_overlay.size())
        changed = self.controls_overlay.geometry() != geometry
        if changed:
            self.controls_overlay.setGeometry(geometry)
        if self._is_fullscreen and not self._controls_hide_timer.isActive():
            self.controls_overlay.hide()
        elif not self._cursor_over_video_surface():
            self.controls_overlay.hide()
        elif not self.controls_overlay.isVisible():
            self.controls_overlay.show()
            self.controls_overlay.raise_()
        elif changed:
            self.controls_overlay.raise_()

    def _video_content_rect(self):
        surface_rect = self.video_surface.rect()
        if self.video_size.width() <= 0 or self.video_size.height() <= 0:
            return surface_rect
        if (
            self.video_surface.aspectRatioMode()
            == Qt.AspectRatioMode.KeepAspectRatioByExpanding
        ):
            return surface_rect
        scale = min(
            surface_rect.width() / self.video_size.width(),
            surface_rect.height() / self.video_size.height(),
        )
        width = round(self.video_size.width() * scale)
        height = round(self.video_size.height() * scale)
        return QRect(
            (surface_rect.width() - width) // 2,
            (surface_rect.height() - height) // 2,
            width,
            height,
        )

    def _caption_content_rect(self):
        content_rect = self._video_content_rect()
        band_height = min(
            150,
            max(60, content_rect.height() // 3),
        )
        return QRect(
            content_rect.x(),
            content_rect.y() + content_rect.height() - band_height - 8,
            content_rect.width(),
            band_height,
        )

    def _cursor_over_video_surface(self):
        origin = self.video_surface.mapToGlobal(QPoint(0, 0))
        surface_geometry = QRect(origin, self.video_surface.size())
        return surface_geometry.contains(QCursor.pos())

    def _hide_controls_if_pointer_outside(self):
        if self._is_fullscreen or not self._cursor_over_video_surface():
            self.controls_overlay.hide()
    
    def update_lyrics(self, current_text, next_text="", active_word_index=-1):
        """Update the on-video caption (single current line - next_text is
        accepted for backward compatibility but no longer displayed, to
        match standard video subtitle/caption behavior rather than the
        previous/current/next lyric stack used elsewhere in the app)."""
        self.lyrics_overlay.set_caption(current_text, active_word_index)
    
    def clear(self):
        """Clear video display."""
        self.lyrics_overlay.set_caption("")

import html
import math
import re
import time

from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QStackedWidget,
    QScrollArea, QWidget, QSlider, QPushButton, QFileDialog,
    QLineEdit, QTextEdit, QGridLayout, QMessageBox, QStyle, QStyleOptionSlider,
    QToolButton, QComboBox, QDateEdit, QCheckBox, QSizePolicy
)
from PyQt6.QtCore import Qt, QSize, QPoint, QPointF, QRect, QRectF, QDate, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen, QPixmap,
    QMouseEvent, QRadialGradient,
)
from mutagen.id3 import TCON
from core.utils import app_logo_path, high_quality_cover_pixmap, resource_path
from ui.lyric_animator import LyricAnimator
from ui.video_widget import outlined_icon
from core.video_templates import VideoTemplatesPage, TemplateStage


class ElidedLabel(QLabel):
    """QLabel that elides long text visually while keeping text() intact."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setSizePolicy(
            self.sizePolicy().horizontalPolicy(),
            self.sizePolicy().verticalPolicy(),
        )

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())

    def _update_tooltip(self):
        text = self.text()
        if text and self.fontMetrics().horizontalAdvance(text) > self.width():
            self.setToolTip(text)
        else:
            self.setToolTip("")

    def setText(self, text):
        super().setText(text)
        self._update_tooltip()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_tooltip()

    def paintEvent(self, event):
        text = self.text()
        if not text:
            return
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        elided = painter.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, self.width()
        )
        painter.drawText(
            self.contentsRect(),
            int(self.alignment() | Qt.AlignmentFlag.AlignVCenter),
            elided,
        )


class ResponsiveLyricsPage(QWidget):
    def __init__(self, resize_callback):
        super().__init__()
        self._resize_callback = resize_callback

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._resize_callback()


class ClickableSlider(QSlider):
    """Slider that jumps to clicked position and supports dragging."""
    
    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            opt = QStyleOptionSlider()
            self.initStyleOption(opt)
            
            handle_rect = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider, opt,
                QStyle.SubControl.SC_SliderHandle, self
            )
            
            # If click is on the handle, let normal drag behavior work
            if handle_rect.contains(event.position().toPoint()):
                super().mousePressEvent(event)
                return
            
            # Click is on the groove - jump to that position
            groove_rect = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider, opt,
                QStyle.SubControl.SC_SliderGroove, self
            )
            
            if self.orientation() == Qt.Orientation.Horizontal:
                pos = event.position().toPoint().x()
                slider_length = groove_rect.width()
                slider_min = groove_rect.x()
                
                if slider_length > 0:
                    value = self.minimum() + ((pos - slider_min) / slider_length) * (self.maximum() - self.minimum())
                    self.setValue(int(value))
                    self.sliderMoved.emit(int(value))
                    self.sliderReleased.emit()
            
            event.accept()
            return
        
        super().mousePressEvent(event)


class WheelSafeComboBox(QComboBox):
    def wheelEvent(self, event):
        if not self.view().isVisible():
            event.ignore()
            return
        super().wheelEvent(event)


METADATA_GENRES = list(dict.fromkeys([
    *TCON.GENRES,
    "Afrobeat", "Afrobeats", "Afro-pop", "Amapiano", "Alternative",
    "Alternative Rock", "Ambient", "Bongo Flava", "Classical",
    "Dancehall", "Drum & Bass", "EDM", "Electronic", "Folk", "Gospel",
    "Grime", "Hip-Hop/Rap", "House", "Indie", "Kalindula", "K-pop",
    "Latin", "Lo-fi", "Punk", "R&B/Soul", "Soul", "Soundtrack",
    "Traditional", "Zamrock", "Zambian Afrobeat", "Zambian Dancehall",
    "Zambian Gospel", "Zambian Hip-Hop", "Zambian Pop", "Zambian R&B",
    "Zambian Traditional", "Zed Beats",
]))


class ClickableCoverLabel(QLabel):
    """Album art cover that opens Metadata Editor when clicked, with a subtle hover cue."""

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hovered = False
        self._pressed = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Edit Metadata")

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = False
            if self.rect().contains(event.position().toPoint()):
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._hovered:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 125))
        painter.drawRoundedRect(QRectF(self.rect()), 6.0, 6.0)
        icon = outlined_icon("edit", "#ffffff", "#000000")
        x = (self.width() - 18) // 2
        y = (self.height() - 18) // 2
        icon.paint(painter, QRect(x, y, 18, 18))


class _FloatingTimestampLabel(QWidget):
    """Borderless, flicker-free floating timestamp painted directly inside the window."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._fg = QColor("#f0f0f0")
        self._shadow = QColor(0, 0, 0, 190)
        self._font = QFont("Consolas", 10, QFont.Weight.DemiBold)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.hide()

    def set_colors(self, accent: QColor):
        self._fg = QColor(accent)
        if self._fg.lightness() > 140:
            self._shadow = QColor(0, 0, 0, 210)
        else:
            self._shadow = QColor(255, 255, 255, 220)
        if self.isVisible():
            self.update()

    def show_at(self, text: str, center_x: int, bottom_y: int, min_x: int, max_x: int):
        if text != self._text:
            self._text = text
            fm = QFontMetrics(self._font)
            w = fm.horizontalAdvance(text) + 8
            h = fm.height() + 4
            self.setFixedSize(w, h)
        x = max(min_x, min(max_x - self.width(), center_x - self.width() // 2))
        y = max(2, bottom_y - self.height())
        self.move(x, y)
        if not self.isVisible():
            self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event):
        if not self._text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setFont(self._font)
        rect = self.rect()
        painter.setPen(self._shadow)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (0, 2)):
            painter.drawText(rect.translated(dx, dy), Qt.AlignmentFlag.AlignCenter, self._text)
        painter.setPen(self._fg)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._text)


class SpectrumProgressSlider(ClickableSlider):
    """Seek bar with live frequency bars, beat-reactive playhead, and draggable A-B loop handles."""

    loopRangeChanged = pyqtSignal(float, float, float)
    loopRangeFinished = pyqtSignal(float, float, str)
    loopToggleRequested = pyqtSignal(float)

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self._spectrum = [0.0] * 48
        self._waveform = None
        self._beat_level = 0.0
        self._accent = QColor("#404040")
        self._muted = QColor("#555555")
        self._duration = 0.0
        self._loop_start_ratio = None
        self._loop_end_ratio = None
        self._hovered_handle = None
        self._dragging_handle = None
        self._dragging_seek = False
        self._hover_ratio = None
        self._swipe_anchor_ratio = None
        self._floating_time = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(32)

    def _ensure_floating_time(self):
        host = self.window()
        if host is None or host is self:
            return None
        if self._floating_time is None or self._floating_time.parent() is not host:
            if self._floating_time is not None:
                self._floating_time.deleteLater()
            self._floating_time = _FloatingTimestampLabel(host)
            self._floating_time.set_colors(self._accent)
        return self._floating_time

    def _show_floating_text(self, local_x: float, text: str):
        label = self._ensure_floating_time()
        if label is None:
            return
        host = label.parent()
        top_left = self.mapTo(host, QPoint(0, 0))
        rect = self._track_rect()
        center_x = top_left.x() + int(round(local_x))
        bottom_y = top_left.y() - 2
        min_x = top_left.x() + rect.left()
        max_x = top_left.x() + rect.right()
        label.show_at(text, center_x, bottom_y, min_x, max_x)

    def _hide_floating_text(self):
        if self._floating_time is not None and self._floating_time.isVisible():
            self._floating_time.hide()

    def set_duration(self, duration: float):
        self._duration = max(0.0, float(duration or 0.0))

    def _track_rect(self):
        return self.contentsRect().adjusted(8, 2, -8, -2)

    def ratio_at_x(self, x: float) -> float:
        rect = self._track_rect()
        if rect.width() <= 0:
            return 0.0
        return max(0.0, min(1.0, (float(x) - rect.left()) / rect.width()))

    def _ratio_to_x(self, ratio: float) -> float:
        rect = self._track_rect()
        return rect.left() + rect.width() * max(0.0, min(1.0, float(ratio)))

    def _min_loop_ratio(self) -> float:
        if self._duration > 2.0:
            return min(0.05, 1.0 / self._duration)
        return 0.015

    @staticmethod
    def _format_secs(seconds: float) -> str:
        total = max(0, int(round(float(seconds))))
        hours, rem = divmod(total, 3600)
        minutes, secs = divmod(rem, 60)
        if hours > 0:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}"

    def _hit_test_handle(self, x: float):
        if self._loop_start_ratio is None:
            return None
        hit_radius = 10.0
        start_x = self._ratio_to_x(self._loop_start_ratio)
        dist_start = abs(x - start_x)
        dist_end = (
            abs(x - self._ratio_to_x(self._loop_end_ratio))
            if self._loop_end_ratio is not None
            else float("inf")
        )
        if min(dist_start, dist_end) > hit_radius:
            return None
        if dist_start < dist_end:
            return "start"
        if dist_end < dist_start:
            return "end"
        return "start" if x <= start_x else "end"

    def _show_loop_tooltip(self, local_x: float, active_handle: str | None = None):
        if self._duration <= 0 or self._loop_start_ratio is None:
            return
        start_s = self._loop_start_ratio * self._duration
        if self._loop_end_ratio is not None and self._loop_end_ratio > self._loop_start_ratio:
            end_s = self._loop_end_ratio * self._duration
            text = f"{self._format_secs(start_s)} – {self._format_secs(end_s)}"
            anchor_x = (
                self._ratio_to_x(self._loop_start_ratio)
                + self._ratio_to_x(self._loop_end_ratio)
            ) * 0.5
        else:
            text = self._format_secs(start_s)
            anchor_x = local_x
        self._show_floating_text(anchor_x, text)

    def _update_dragged_handle(self, x: float):
        ratio = self.ratio_at_x(x)
        min_gap = self._min_loop_ratio()
        if self._dragging_handle == "start":
            if self._loop_end_ratio is not None:
                ratio = min(ratio, max(0.0, self._loop_end_ratio - min_gap))
            self._loop_start_ratio = ratio
        elif self._dragging_handle == "end":
            base = self._loop_start_ratio if self._loop_start_ratio is not None else 0.0
            ratio = max(ratio, min(1.0, base + min_gap))
            self._loop_end_ratio = ratio
        self.update()
        self._show_loop_tooltip(x, active_handle=self._dragging_handle)
        if (
            self._loop_start_ratio is not None
            and self._loop_end_ratio is not None
            and self._loop_end_ratio > self._loop_start_ratio
        ):
            preview_ratio = (
                float(self._loop_start_ratio)
                if self._dragging_handle == "start"
                else float(self._loop_end_ratio)
            )
            self.loopRangeChanged.emit(
                float(self._loop_start_ratio),
                float(self._loop_end_ratio),
                preview_ratio,
            )

    def _set_value_from_x(self, x: float):
        ratio = self.ratio_at_x(x)
        value = int(round(self.minimum() + ratio * (self.maximum() - self.minimum())))
        self.setValue(value)
        return value

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            x = event.position().x()
            handle = self._hit_test_handle(x)
            if handle is not None:
                self._dragging_handle = handle
                self._hovered_handle = handle
                self.setCursor(Qt.CursorShape.SizeHorCursor)
                self._update_dragged_handle(x)
                event.accept()
                return
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                anchor = self.ratio_at_x(x)
                self._swipe_anchor_ratio = anchor
                self._dragging_handle = "swipe"
                self._loop_start_ratio = anchor
                self._loop_end_ratio = None
                self.setCursor(Qt.CursorShape.SizeHorCursor)
                self.update()
                self._show_loop_tooltip(x, active_handle="start")
                event.accept()
                return
            self._dragging_seek = True
            self._hover_ratio = self.ratio_at_x(x)
            value = self._set_value_from_x(x)
            if self._duration > 0:
                self._show_floating_text(x, self._format_secs(self._hover_ratio * self._duration))
            self.sliderPressed.emit()
            self.sliderMoved.emit(value)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        x = event.position().x()
        if self._dragging_handle in ("start", "end"):
            self._update_dragged_handle(x)
            event.accept()
            return
        if self._dragging_handle == "swipe" and self._swipe_anchor_ratio is not None:
            cur = self.ratio_at_x(x)
            a, b = (
                (self._swipe_anchor_ratio, cur)
                if cur >= self._swipe_anchor_ratio
                else (cur, self._swipe_anchor_ratio)
            )
            self._loop_start_ratio = a
            if b - a >= self._min_loop_ratio():
                self._loop_end_ratio = b
                self.loopRangeChanged.emit(float(a), float(b), float(cur))
            else:
                self._loop_end_ratio = None
            self.update()
            self._show_loop_tooltip(x)
            event.accept()
            return
        if self._dragging_seek:
            self._hover_ratio = self.ratio_at_x(x)
            value = self._set_value_from_x(x)
            self.sliderMoved.emit(value)
            if self._duration > 0:
                self._show_floating_text(x, self._format_secs(self._hover_ratio * self._duration))
            self.update()
            event.accept()
            return

        hovered = self._hit_test_handle(x)
        new_hover_ratio = self.ratio_at_x(x) if hovered is None else None
        needs_update = False
        if hovered != self._hovered_handle:
            self._hovered_handle = hovered
            self.setCursor(
                Qt.CursorShape.SizeHorCursor
                if hovered is not None
                else Qt.CursorShape.PointingHandCursor
            )
            needs_update = True
        if new_hover_ratio != self._hover_ratio:
            self._hover_ratio = new_hover_ratio
            needs_update = True
        if needs_update:
            self.update()

        if hovered is not None:
            self._show_loop_tooltip(x, active_handle=hovered)
        elif new_hover_ratio is not None and self._duration > 0:
            self._show_floating_text(x, self._format_secs(new_hover_ratio * self._duration))
        else:
            self._hide_floating_text()
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging_handle is not None:
            mode = self._dragging_handle
            self._dragging_handle = None
            self._swipe_anchor_ratio = None
            self._hide_floating_text()
            if (
                self._loop_start_ratio is not None
                and self._loop_end_ratio is not None
                and self._loop_end_ratio > self._loop_start_ratio
            ):
                self.loopRangeFinished.emit(
                    float(self._loop_start_ratio),
                    float(self._loop_end_ratio),
                    mode,
                )
            hovered = self._hit_test_handle(event.position().x())
            self._hovered_handle = hovered
            self.setCursor(
                Qt.CursorShape.SizeHorCursor
                if hovered is not None
                else Qt.CursorShape.PointingHandCursor
            )
            self.update()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._dragging_seek:
            self._dragging_seek = False
            self._hide_floating_text()
            self.sliderReleased.emit()
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            x = event.position().x()
            if self._hit_test_handle(x) is None:
                self._dragging_seek = False
                self._hide_floating_text()
                self.loopToggleRequested.emit(self.ratio_at_x(x))
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def leaveEvent(self, event):
        changed = False
        if self._dragging_handle is None and self._hovered_handle is not None:
            self._hovered_handle = None
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            changed = True
        if self._hover_ratio is not None and not self._dragging_seek:
            self._hover_ratio = None
            changed = True
        if not self._dragging_seek and self._dragging_handle is None:
            self._hide_floating_text()
        if changed:
            self.update()
        super().leaveEvent(event)

    def set_spectrum(self, levels):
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
            updated = current + (target - current) * (0.7 if target > current else 0.24)
            if abs(updated - current) >= 0.004:
                changed = True
            new_spectrum.append(updated)
        self._spectrum = new_spectrum
        if changed:
            self.update()

    def set_beat_level(self, level):
        level = max(0.0, min(1.0, float(level)))
        if abs(level - self._beat_level) < 0.025:
            return
        self._beat_level = level
        self.update()

    def set_colors(self, accent, muted):
        self._accent = QColor(accent)
        self._muted = QColor(muted)
        if self._floating_time is not None:
            self._floating_time.set_colors(self._accent)
        self.update()

    def clear_spectrum(self):
        self._spectrum = [0.0] * len(self._spectrum)
        self._beat_level = 0.0
        self.update()

    def set_waveform(self, envelope):
        if not envelope:
            if self._waveform is not None:
                self._waveform = None
                self.update()
            return
        cleaned = [max(0.0, min(1.0, float(v))) for v in envelope]
        if cleaned == self._waveform:
            return
        self._waveform = cleaned
        self.update()

    def clear_waveform(self):
        if self._waveform is not None:
            self._waveform = None
            self.update()

    def set_loop_range(self, start_ratio, end_ratio=None):
        start_val = (
            max(0.0, min(1.0, float(start_ratio)))
            if start_ratio is not None
            else None
        )
        end_val = (
            max(0.0, min(1.0, float(end_ratio)))
            if end_ratio is not None
            else None
        )
        if (
            start_val is not None
            and end_val is not None
            and end_val <= start_val
        ):
            end_val = None
        if (
            start_val == self._loop_start_ratio
            and end_val == self._loop_end_ratio
        ):
            return
        self._loop_start_ratio = start_val
        self._loop_end_ratio = end_val
        self.update()

    def clear_loop_range(self):
        if self._loop_start_ratio is None and self._loop_end_ratio is None:
            return
        self._loop_start_ratio = None
        self._loop_end_ratio = None
        self.update()

    def _sample_static_waveform(self, count: int) -> list[float] | None:
        src = self._waveform
        if not src or count <= 0:
            return None
        n = len(src)
        if n == 1:
            return [src[0]] * count
        out = []
        scale = (n - 1) / max(1, count - 1)
        for i in range(count):
            pos = i * scale
            lo = int(pos)
            hi = min(n - 1, lo + 1)
            frac = pos - lo
            out.append(src[lo] * (1.0 - frac) + src[hi] * frac)
        return out

    def _sample_live_bars(self, count: int) -> list[float]:
        """Map live FFT spectrum onto bold, beat-reactive pill bars matching the Bars template."""
        src = self._spectrum
        n = len(src)
        if n == 0 or count <= 0:
            return [0.0] * max(0, count)
        half = count // 2
        max_band = max(1, int(n * 0.85) - 1)
        beat = max(0.0, min(1.0, float(self._beat_level)))
        bars = [0.0] * count
        for step in range(half):
            frac = step / max(1, half - 1)
            band_pos = (frac ** 1.15) * max_band
            lo = int(band_pos)
            hi = min(n - 1, lo + 1)
            blend = band_pos - lo
            val = float(src[lo]) * (1.0 - blend) + float(src[hi]) * blend
            if val > 0.01:
                bass_weight = max(0.0, 1.0 - frac * 1.15)
                val = min(1.0, (val ** 0.85) * (1.0 + beat * 0.48 * bass_weight))
            val = max(0.0, min(1.0, val))
            bars[half - 1 - step] = val
            bars[half + step] = val
        if count % 2 == 1:
            bars[count - 1] = bars[count - 2] if count > 1 else 0.0
        smoothed = [0.0] * count
        for i in range(count):
            left = bars[i - 1] if i > 0 else bars[i]
            right = bars[i + 1] if i + 1 < count else bars[i]
            smoothed[i] = 0.16 * left + 0.68 * bars[i] + 0.16 * right
        return smoothed

    def _sample_waveform(self, count: int) -> list[float]:
        """Combine real track waveform silhouette with live beat-reactive energy."""
        live = self._sample_live_bars(count)
        static = self._sample_static_waveform(count)
        has_live = any(v > 0.015 for v in live) or self._beat_level > 0.02
        if static is None:
            return live
        if not has_live:
            return static
        beat = max(0.0, min(1.0, float(self._beat_level)))
        out = []
        for s_val, l_val in zip(static, live):
            # Keep the track's authentic shape while punching smoothly to the live beat
            blended = s_val * (0.42 + 0.25 * beat) + l_val * 0.68
            out.append(max(0.0, min(1.0, blended)))
        return out

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self._track_rect()
        if rect.width() <= 4 or rect.height() <= 4:
            return
        bottom_y = float(rect.bottom() - 1.5)
        top_y = float(rect.top() + 1.5)
        avail_h = max(6.0, bottom_y - top_y)
        progress = (
            (self.value() - self.minimum())
            / max(1, self.maximum() - self.minimum())
        )
        elapsed_x = rect.left() + rect.width() * progress

        has_loop_start = self._loop_start_ratio is not None
        has_loop_range = (
            has_loop_start
            and self._loop_end_ratio is not None
            and self._loop_end_ratio > self._loop_start_ratio
        )
        loop_start_x = (
            rect.left() + rect.width() * self._loop_start_ratio
            if has_loop_start
            else None
        )
        loop_end_x = (
            rect.left() + rect.width() * self._loop_end_ratio
            if has_loop_range
            else None
        )
        hover_x = (
            rect.left() + rect.width() * self._hover_ratio
            if self._hover_ratio is not None and self._dragging_handle is None
            else None
        )

        # 1. Bold rounded capsule pills — density scales smoothly even when sidebar is hidden
        bar_count = max(48, min(160, int(rect.width() // 10.0)))
        if bar_count % 2 == 1:
            bar_count += 1
        samples = self._sample_waveform(bar_count)
        slot_width = rect.width() / max(1, bar_count)
        bar_w = max(3.2, min(6.0, slot_width * 0.56))
        bar_radius = bar_w * 0.45
        min_h = max(3.4, bar_w * 0.78)
        max_h = max(min_h + 2.0, avail_h - 1.0)

        painter.setPen(Qt.PenStyle.NoPen)
        for index, level in enumerate(samples):
            cx = rect.left() + (index + 0.5) * slot_width
            bar_h = min_h + (max_h - min_h) * level
            bar_left = cx - bar_w * 0.5
            bar_right = cx + bar_w * 0.5
            bar_rect = QRectF(bar_left, bottom_y - bar_h, bar_w, bar_h)

            outside_loop = has_loop_range and (cx < loop_start_x or cx > loop_end_x)
            if outside_loop:
                c = QColor(self._muted)
                c.setAlpha(int(34 + 30 * level))
                painter.setBrush(c)
                painter.drawRoundedRect(bar_rect, bar_radius, bar_radius)
                continue

            bold_c = QColor(self._accent)
            bold_c.setAlpha(int(210 + 45 * level))

            if hover_x is not None and cx > elapsed_x and cx <= hover_x:
                rest_c = QColor(self._accent)
                rest_c.setAlpha(int(105 + 65 * level))
            else:
                rest_c = QColor(self._muted)
                rest_c.setAlpha(int(52 + 52 * level))

            if bar_right <= elapsed_x:
                painter.setBrush(bold_c)
                painter.drawRoundedRect(bar_rect, bar_radius, bar_radius)
            elif bar_left >= elapsed_x:
                painter.setBrush(rest_c)
                painter.drawRoundedRect(bar_rect, bar_radius, bar_radius)
            else:
                # Sub-bar smooth transition right across the active pill
                painter.setBrush(rest_c)
                painter.drawRoundedRect(bar_rect, bar_radius, bar_radius)
                painter.save()
                painter.setClipRect(QRectF(bar_left, top_y, max(0.0, elapsed_x - bar_left), avail_h + 2.0))
                painter.setBrush(bold_c)
                painter.drawRoundedRect(bar_rect, bar_radius, bar_radius)
                painter.restore()

        # 3. Crafted slim trimmer handles for A and B
        if has_loop_start:
            is_light_accent = self._accent.lightness() > 140
            grip_color = QColor("#181818") if is_light_accent else QColor("#ffffff")
            outline_color = QColor(0, 0, 0, 120) if is_light_accent else QColor(255, 255, 255, 140)
            handle_h = max(14.0, avail_h)
            handle_y = top_y

            def _draw_handle(hx: float, active: bool):
                w = 8.0 if active else 6.0
                painter.setPen(QPen(outline_color, 1.0))
                painter.setBrush(self._accent)
                painter.drawRoundedRect(
                    QRectF(hx - w * 0.5, handle_y, w, handle_h),
                    3.0,
                    3.0,
                )
                painter.setPen(
                    QPen(
                        grip_color,
                        1.2,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                    )
                )
                grip_pad = max(4.5, handle_h * 0.30)
                painter.drawLine(
                    QPointF(hx, handle_y + grip_pad),
                    QPointF(hx, handle_y + handle_h - grip_pad),
                )

            _draw_handle(
                loop_start_x,
                self._hovered_handle == "start" or self._dragging_handle == "start",
            )
            if has_loop_range:
                _draw_handle(
                    loop_end_x,
                    self._hovered_handle == "end" or self._dragging_handle == "end",
                )


class _RecordingEditButton(QToolButton):
    """Top-right edit icon that transforms into a live red heartbeat pulse while recording."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._recording = False
        self._pulse_t0 = 0.0
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(33)
        self._pulse_timer.timeout.connect(self.update)

    def set_recording(self, active: bool):
        active = bool(active)
        if active == self._recording:
            return
        self._recording = active
        if active:
            self._pulse_t0 = time.monotonic()
            self._pulse_timer.start()
        else:
            self._pulse_timer.stop()
        self.update()

    def paintEvent(self, event):
        if not self._recording:
            super().paintEvent(event)
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() * 0.5
        cy = self.height() * 0.5
        center = QPointF(cx, cy)

        # Realistic double-beat cardiac pulse ("lub-dub ... rest", 1.25s period)
        phase = ((time.monotonic() - self._pulse_t0) % 1.25) / 1.25
        lub = math.exp(-((phase - 0.12) / 0.065) ** 2)
        dub = 0.72 * math.exp(-((phase - 0.30) / 0.065) ** 2)
        beat = min(1.0, lub + dub)

        # Expanding subtle crimson pulse ring
        if phase < 0.72:
            ring_p = phase / 0.72
            ring_r = 7.5 + ring_p * 8.5
            ring_alpha = int(155 * (1.0 - ring_p) * (1.0 - ring_p))
            if ring_alpha > 4:
                painter.setPen(QPen(QColor(240, 56, 56, ring_alpha), 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(center, ring_r, ring_r)

        # Warm breathing crimson halo behind the dot
        glow_r = 10.0 + beat * 5.5
        glow = QRadialGradient(center, glow_r)
        glow.setColorAt(0.0, QColor(245, 50, 50, int(110 + beat * 95)))
        glow.setColorAt(0.6, QColor(230, 38, 38, int(35 + beat * 55)))
        glow.setColorAt(1.0, QColor(230, 38, 38, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(center, glow_r, glow_r)

        # Core pulsing red recording dot with crisp rim contrast
        dot_r = 6.6 + beat * 2.0
        painter.setPen(QPen(QColor(0, 0, 0, 130), 1.2))
        dot_grad = QRadialGradient(QPointF(cx - dot_r * 0.28, cy - dot_r * 0.28), dot_r * 1.4)
        dot_grad.setColorAt(0.0, QColor("#ff6b6b"))
        dot_grad.setColorAt(0.55, QColor("#e53935"))
        dot_grad.setColorAt(1.0, QColor("#b71c1c"))
        painter.setBrush(QBrush(dot_grad))
        painter.drawEllipse(center, dot_r, dot_r)


class _ContentStack(QStackedWidget):
    """Stacked content area with a persistent top-right View Lyrics button on secondary pages."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlay_button = None

    def set_overlay_button(self, button):
        self._overlay_button = button
        button.setParent(self)
        self._position_overlay_button()

    def _position_overlay_button(self):
        if self._overlay_button is not None:
            self._overlay_button.move(
                max(8, self.width() - self._overlay_button.width() - 14),
                12,
            )
            self._overlay_button.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_overlay_button()


class DashboardPanel:
    def __init__(self, parent):
        self.parent = parent
        self.frame = QFrame()
        self.frame.setObjectName("rightPanel")
        self.frame.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._manual_lyric_font_size = False
        self._last_word_display = None
        self.status_text = ""
        self._template_active = False
        self._detached_to_player_bar = False
        self._recording_active = False
        
        self._setup()
        self.video_templates_page = VideoTemplatesPage(parent)

    def _sync_edit_button_icons(self):
        if self._recording_active:
            for btn in (self.timing_edit_button, self.stage_edit_button):
                btn.set_recording(True)
                btn.setToolTip("Stop recording")
                btn.setAccessibleName("Stop recording")
        else:
            icon = outlined_icon("edit", "#ffffff", "#000000")
            for btn in (self.timing_edit_button, self.stage_edit_button):
                btn.set_recording(False)
                btn.setIcon(icon)
                btn.setIconSize(QSize(26, 26))
                btn.setToolTip("Lyrics & template options")
                btn.setAccessibleName("Lyrics and template options")

    def set_recording_state(self, active: bool):
        self._recording_active = bool(active)
        self._sync_edit_button_icons()
        if self._recording_active:
            self.timing_edit_button.setVisible(True)

    def apply_theme(self, theme):
        self._sync_edit_button_icons()
        self.progress_slider.set_colors(
            theme["accent"],
            theme["text_secondary"],
        )

    def _setup(self):
        layout = QVBoxLayout(self.frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # Song info bar
        self.song_info = QFrame()
        self.song_info.setObjectName("songInfo")
        self.song_info.setMaximumHeight(80)
        self.song_info.setMinimumHeight(80)
        si_layout = QHBoxLayout(self.song_info)
        si_layout.setContentsMargins(20, 10, 20, 10)
        si_layout.setSpacing(15)
        
        self.cover_label = ClickableCoverLabel()
        self.cover_label.setFixedSize(56, 56)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if hasattr(self.parent, "toggle_metadata_panel"):
            self.cover_label.clicked.connect(self.parent.toggle_metadata_panel)
        elif hasattr(self.parent, "show_metadata_panel"):
            self.cover_label.clicked.connect(self.parent.show_metadata_panel)
        self.cover_label.setPixmap(
            high_quality_cover_pixmap(
                resource_path("assets/icons/song.png"),
                56,
                56,
                dpr=self.cover_label.devicePixelRatioF(),
            )
        )
        
        song_details = QVBoxLayout()
        song_details.setSpacing(2)
        
        self.title_label = ElidedLabel("No track selected")
        self.title_label.setObjectName("playerTitleLabel")
        self.title_label.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        
        self.artist_label = ElidedLabel("")
        self.artist_label.setObjectName("playerArtistLabel")
        self.artist_label.setFont(QFont("Segoe UI", 10))
        
        song_details.addWidget(self.title_label)
        song_details.addWidget(self.artist_label)
        
        si_layout.addWidget(self.cover_label)
        si_layout.addLayout(song_details)
        si_layout.addStretch()
        
        layout.addWidget(self.song_info)
        
        # Stacked content (Lyrics / Video / Metadata / About / Equalizer / Templates)
        self.stack = _ContentStack()
        
        # Page 0: Lyrics
        self.lyrics_page = ResponsiveLyricsPage(self._update_automatic_lyric_font_size)
        self.lyrics_page.setObjectName("lyricsPage")
        self._setup_lyrics_page()
        self.stack.addWidget(self.lyrics_page)
        
        # Page 1: Metadata
        self.metadata_page = QWidget()
        self.metadata_page.setObjectName("metadataPage")
        self._setup_metadata_page()
        self.stack.addWidget(self.metadata_page)

        # Persistent top-right "View Lyrics" button shown on every page replacing Lyrics
        self.view_lyrics_btn = QToolButton(self.stack)
        self.view_lyrics_btn.setObjectName("pageReturnLyricsBtn")
        self.view_lyrics_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.view_lyrics_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.view_lyrics_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.view_lyrics_btn.setFixedSize(34, 34)
        self.view_lyrics_btn.setIconSize(QSize(18, 18))
        self.view_lyrics_btn.setToolTip("View Lyrics")
        if hasattr(self.parent, "header") and hasattr(self.parent.header, "icon"):
            self.view_lyrics_btn.setIcon(self.parent.header.icon("view.png", size=18))
        if hasattr(self.parent, "show_lyrics_view"):
            self.view_lyrics_btn.clicked.connect(self.parent.show_lyrics_view)
        self.view_lyrics_btn.hide()
        self.stack.set_overlay_button(self.view_lyrics_btn)
        self.stack.currentChanged.connect(self._sync_return_lyrics_button)
        
        layout.addWidget(self.stack, 1)
        
        # Progress bar
        self.progress_frame = QFrame()
        self.progress_frame.setObjectName("progressFrame")
        self.progress_frame.setMaximumHeight(50)
        prog_layout = QHBoxLayout(self.progress_frame)
        prog_layout.setContentsMargins(20, 3, 20, 3)
        
        self.current_time = QLabel("00:00")
        self.current_time.setFont(QFont("Segoe UI", 9))
        self.current_time.setFixedWidth(42)
        
        self.progress_slider = SpectrumProgressSlider(
            Qt.Orientation.Horizontal
        )
        self.progress_slider.setObjectName("progressSlider")
        self.progress_slider.setRange(0, 1000)
        self.progress_slider.sliderPressed.connect(self.parent.on_slider_pressed)
        self.progress_slider.sliderMoved.connect(self.parent.on_slider_moved)
        self.progress_slider.sliderReleased.connect(self.parent.on_slider_released)
        if hasattr(self.parent, "on_timeline_loop_changed"):
            self.progress_slider.loopRangeChanged.connect(
                self.parent.on_timeline_loop_changed
            )
        if hasattr(self.parent, "on_timeline_loop_finished"):
            self.progress_slider.loopRangeFinished.connect(
                self.parent.on_timeline_loop_finished
            )
        if hasattr(self.parent, "on_timeline_loop_toggle"):
            self.progress_slider.loopToggleRequested.connect(
                self.parent.on_timeline_loop_toggle
            )
        if hasattr(self.parent, "show_loop_section_context_menu"):
            self.progress_slider.setContextMenuPolicy(
                Qt.ContextMenuPolicy.CustomContextMenu
            )
            self.progress_slider.customContextMenuRequested.connect(
                lambda pos: self.parent.show_loop_section_context_menu(
                    self.progress_slider.mapToGlobal(pos),
                    click_ratio=self.progress_slider.ratio_at_x(pos.x()),
                )
            )
        
        self.total_time = QLabel("00:00")
        self.total_time.setFont(QFont("Segoe UI", 9))
        self.total_time.setFixedWidth(42)
        
        prog_layout.addWidget(self.current_time)
        prog_layout.addWidget(self.progress_slider)
        prog_layout.addWidget(self.total_time)
        
        layout.addWidget(self.progress_frame)
    
    def _sync_return_lyrics_button(self, _index=None):
        current = self.stack.currentWidget()
        video_widget = getattr(self.parent, "video_widget", None)
        is_primary = current is None or current is self.lyrics_page or (
            video_widget is not None and current is video_widget
        )
        self.view_lyrics_btn.setVisible(not is_primary)
        if not is_primary:
            self.stack._position_overlay_button()

    def _setup_lyrics_page(self):
        layout = QVBoxLayout(self.lyrics_page)
        layout.setContentsMargins(0, 0, 0, 0)
        
        scroll = QScrollArea()
        self.lyrics_scroll = scroll
        scroll.setObjectName("lyricsScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        content = QWidget()
        content.setObjectName("lyricsContent")
        content_outer = QHBoxLayout(content)
        content_outer.setContentsMargins(0, 0, 0, 0)
        content_outer.setSpacing(0)

        lyrics_column = QWidget(content)
        lyrics_column.setMaximumWidth(960)
        lyrics_column.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        content_outer.addWidget(lyrics_column)

        lc_layout = QVBoxLayout(lyrics_column)
        lc_layout.setContentsMargins(40, 20, 40, 20)
        lc_layout.setSpacing(10)
        lc_layout.addStretch()

        self.empty_state_widget = QWidget(lyrics_column)
        empty_layout = QVBoxLayout(self.empty_state_widget)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_logo = QLabel()
        self.empty_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo = high_quality_cover_pixmap(
            app_logo_path(),
            180,
            90,
            dpr=self.empty_logo.devicePixelRatioF(),
        )
        if not logo.isNull():
            self.empty_logo.setPixmap(logo)
        self.empty_message = QLabel("Ready to play")
        self.empty_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_logo)
        empty_layout.addWidget(self.empty_message)
        self.empty_state_widget.setVisible(True)
        lc_layout.addWidget(self.empty_state_widget, 1)
        
        self.prev_lyric = QLabel("")
        self.prev_lyric.setFont(QFont("Segoe UI", 11))
        self.prev_lyric.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prev_lyric.setWordWrap(True)
        self.prev_lyric.setMaximumHeight(25)
        lc_layout.addWidget(self.prev_lyric)
        
        self.current_lyric = QLabel("Open an audio file to begin")
        self.current_lyric.setFont(QFont("Segoe UI", 24, QFont.Weight.Bold))
        self.current_lyric.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.current_lyric.setWordWrap(True)
        self.current_lyric.setMinimumHeight(80)
        current_row = QHBoxLayout()
        current_row.setContentsMargins(0, 0, 0, 0)
        current_row.setSpacing(0)
        current_row.addSpacing(34)
        current_row.addWidget(self.current_lyric, 1)

        self.timing_edit_button = _RecordingEditButton()
        self.timing_edit_button.setObjectName("lyricsResyncButton")
        self.timing_edit_button.setIcon(
            outlined_icon("edit", "#ffffff", "#000000")
        )
        self.timing_edit_button.setIconSize(QSize(26, 26))
        self.timing_edit_button.setToolTip("Lyrics & template options")
        self.timing_edit_button.setAccessibleName("Lyrics and template options")
        self.timing_edit_button.setFixedSize(34, 34)
        self.timing_edit_button.clicked.connect(
            lambda: self.parent.on_lyrics_edit_button_clicked(self.timing_edit_button)
        )
        self.timing_edit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.timing_edit_button.setVisible(True)
        self.timing_edit_slot = QWidget()
        self.timing_edit_slot.setFixedSize(34, 34)
        edit_slot_layout = QHBoxLayout(self.timing_edit_slot)
        edit_slot_layout.setContentsMargins(0, 0, 0, 0)
        edit_slot_layout.addWidget(self.timing_edit_button)
        current_row.addWidget(self.timing_edit_slot)
        lc_layout.addLayout(current_row)

        self.upload_sync_button = QPushButton("Upload & Sync Lyrics")
        self.upload_sync_button.setObjectName("uploadSyncLyricsButton")
        self.upload_sync_button.clicked.connect(
            lambda: self.parent.upload_and_sync_lyrics()
        )
        self.upload_sync_button.setVisible(False)
        lc_layout.addWidget(self.upload_sync_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        
        self.next_lyric = QLabel("")
        self.next_lyric.setFont(QFont("Segoe UI", 11))
        self.next_lyric.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.next_lyric.setWordWrap(True)
        self.next_lyric.setMaximumHeight(25)
        lc_layout.addWidget(self.next_lyric)
        self.prev_lyric.hide()
        self.current_lyric.hide()
        self.next_lyric.hide()
        self.timing_edit_slot.hide()
        self.upload_sync_button.hide()
        
        lc_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)

        # The template stage replaces the plain lyrics view once a template
        # is chosen.
        self.template_stage = TemplateStage(self.parent)
        self.stage_edit_button = _RecordingEditButton()
        self.stage_edit_button.setObjectName("lyricsResyncButton")
        self.stage_edit_button.setIcon(
            outlined_icon("edit", "#ffffff", "#000000")
        )
        self.stage_edit_button.setIconSize(QSize(26, 26))
        self.stage_edit_button.setToolTip("Lyrics & template options")
        self.stage_edit_button.setAccessibleName("Lyrics and template options")
        self.stage_edit_button.setFixedSize(34, 34)
        self.stage_edit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stage_edit_button.clicked.connect(
            lambda: self.parent.on_lyrics_edit_button_clicked(self.stage_edit_button)
        )
        self.template_stage.attach_edit_button(self.stage_edit_button)
        self.template_stage.hide()
        layout.addWidget(self.template_stage, 1)

        # Cross-fade the lyric labels on each line change instead of snapping;
        # the current line also gets a small scale-in "pop" for emphasis.
        self._prev_animator = LyricAnimator(self.prev_lyric)
        self._current_animator = LyricAnimator(self.current_lyric, pop=True)
        self._next_animator = LyricAnimator(self.next_lyric)

    def set_template(self, template_id):
        """Make a template the dashboard ('' goes back to plain lyrics)."""
        self._template_active = bool(template_id)
        self.template_stage.set_template(template_id)
        self.lyrics_scroll.setVisible(not self._template_active)
        self.template_stage.setVisible(self._template_active)
        if self._template_active:
            self.song_info.hide()
            self.progress_frame.show()
        else:
            if not self.parent._is_video_mode and not self._detached_to_player_bar:
                self.song_info.show()
            self.progress_frame.show()

    def set_song_info_visible(self, visible):
        # The template already shows cover, title and artist; when docked in the
        # bottom player bar, the dashboard wrapper stays hidden.
        self.song_info.setVisible(
            visible and not self._template_active and not self._detached_to_player_bar
        )

    def mark_player_bar_attached(self):
        self._detached_to_player_bar = True
        self.song_info.hide()

    def attach_player_bar(self, player_bar):
        """Dock the bottom player bar inside the right dashboard panel so it
        never extends under the left playlist sidebar."""
        layout = self.frame.layout()
        if layout is not None:
            layout.addWidget(player_bar)

    def set_current_lyric(self, text: str, animate: bool = False):
        """
        Sets the current lyric on the dashboard immediately, safely bypassing animations.
        """
        self._last_word_display = None
        self.status_text = text or ""
        if hasattr(self, "_current_animator") and self._current_animator is not None:
            try:
                self._current_animator.set_text(text, animate=False)
            except Exception:
                pass

        if text:
            self.empty_state_widget.hide()
            self.prev_lyric.show()
            self.current_lyric.show()
            self.next_lyric.show()
            self.timing_edit_slot.show()
        # Direct label backup update
        if hasattr(self, "lyric_label") and self.lyric_label is not None:
            self.lyric_label.setText(text)
        elif hasattr(self, "lbl_current_lyric") and self.lbl_current_lyric is not None:
            self.lbl_current_lyric.setText(text)
        if hasattr(self, "upload_sync_button"):
            self.upload_sync_button.setVisible(text == "Lyrics Not Found")

    def set_loading_state(self, loading, message="Loading media..."):
        self.empty_state_widget.setVisible(bool(loading))
        self.empty_message.setText(
            message if loading else "Ready to play"
        )
        if loading:
            self.prev_lyric.hide()
            self.current_lyric.hide()
            self.next_lyric.hide()
            self.timing_edit_slot.hide()
            self.upload_sync_button.hide()
        elif not self.parent._current_media_path:
            self.empty_state_widget.show()
        else:
            self.empty_state_widget.hide()
            self.prev_lyric.show()
            self.current_lyric.show()
            self.next_lyric.show()
            self.timing_edit_slot.show()

    def set_current_lyric_word(self, text, word_index):
        display_key = (text, word_index)
        if display_key == self._last_word_display:
            return
        self._last_word_display = display_key

        if word_index < 0:
            self.set_current_lyric(text)
            self._last_word_display = display_key
            return

        words = list(re.finditer(r"\w+(?:['’]\w+)*", text, re.UNICODE))
        if word_index >= len(words):
            self.set_current_lyric(text)
            self._last_word_display = display_key
            return

        word = words[word_index]
        color = self.current_lyric.palette().highlight().color().name()
        markup = (
            html.escape(text[:word.start()])
            + f'<span style="color: {color}; font-weight: bold;">'
            + html.escape(word.group())
            + "</span>"
            + html.escape(text[word.end():])
        )
        self._current_animator.set_text(markup, animate=False)
        if hasattr(self, "upload_sync_button"):
            self.upload_sync_button.setVisible(text == "Lyrics Not Found")

    def set_lyrics_not_found(self):
        self.set_current_lyric("Lyrics Not Found")
        self.set_prev_lyric("")
        self.set_next_lyric("")

    def set_prev_lyric(self, text, animate=False):
        text = text or ""
        if self.prev_lyric.text() == text:
            return
        self._prev_animator.set_text(text, animate=animate)

    def set_next_lyric(self, text, animate=False):
        text = text or ""
        if self.next_lyric.text() == text:
            return
        self._next_animator.set_text(text, animate=animate)

    def animate_lyrics(self, current, prev, next_text, word_index=None):
        """Advance to a new synced lyric line, with the transition animated."""
        if word_index is None:
            self.set_current_lyric(current, animate=True)
        else:
            self.set_current_lyric_word(current, word_index)
        self.set_prev_lyric(prev, animate=True)
        self.set_next_lyric(next_text, animate=True)

    def set_lyric_font_size(self, size):
        self._manual_lyric_font_size = True
        self._apply_lyric_font_size(size)

    def _apply_lyric_font_size(self, size):
        self.current_lyric.setFont(QFont("Segoe UI", size, QFont.Weight.Bold))
        self._current_animator.set_base_font_size(size)

    def set_configured_lyric_font_size(self, size):
        self._manual_lyric_font_size = True
        self._apply_lyric_font_size(size)

    def update_automatic_lyric_font_size(self):
        self._update_automatic_lyric_font_size()

    def _update_automatic_lyric_font_size(self):
        if (
            self._manual_lyric_font_size
            or not hasattr(self, "current_lyric")
            or not hasattr(self, "_current_animator")
        ):
            return
        width = min(self.lyrics_page.width(), 960) - 80
        height = self.lyrics_page.height() - 80
        if width <= 0 or height <= 0:
            return
        size = max(12, min(48, int(min(width / 30, height / 7))))
        if size != self._current_animator._base_size:
            self._apply_lyric_font_size(size)

    def set_timing_edit_available(self, available):
        self.timing_edit_button.setVisible(True)

    def get_lyric_font_size(self):
        return self._current_animator._base_size
    
    def _setup_metadata_page(self):
        layout = QVBoxLayout(self.metadata_page)
        layout.setContentsMargins(0, 0, 0, 0)
        
        scroll = QScrollArea()
        scroll.setObjectName("metaScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        
        content = QWidget()
        content.setObjectName("metaContent")
        content_outer = QHBoxLayout(content)
        content_outer.setContentsMargins(0, 0, 0, 0)
        content_outer.setSpacing(0)

        form_container = QWidget(content)
        form_container.setMaximumWidth(860)
        form_container.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        content_outer.addWidget(form_container)

        form_wrapper = QVBoxLayout(form_container)
        form_wrapper.setContentsMargins(0, 0, 0, 0)
        form_wrapper.setSpacing(0)

        form = QGridLayout()
        form.setSpacing(8)
        form.setContentsMargins(25, 15, 25, 15)
        form.setColumnStretch(1, 1)
        form_wrapper.addLayout(form)
        form_wrapper.addStretch()
        
        r = self._add_metadata_section_header(form, 0, "Track details")
        form.addWidget(QLabel("Title:"), r, 0)
        self.meta_title = QLineEdit()
        self.meta_title.setPlaceholderText("Song title")
        form.addWidget(self.meta_title, r, 1)
        r += 1

        form.addWidget(QLabel("Album:"), r, 0)
        self.meta_album = QLineEdit()
        self.meta_album.setPlaceholderText("Album name")
        form.addWidget(self.meta_album, r, 1)
        r += 1

        form.addWidget(QLabel("Year:"), r, 0)
        year_layout = QHBoxLayout()
        self.meta_year = QDateEdit()
        self.meta_year.setObjectName("metaYearEdit")
        self.meta_year.setCalendarPopup(True)
        self.meta_year.calendarWidget().setObjectName("metaYearCalendar")
        self.meta_year.setDisplayFormat("yyyy")
        self.meta_year.setDateRange(
            QDate(1900, 1, 1),
            QDate.currentDate().addYears(5),
        )
        self.meta_year.setDate(QDate.currentDate())
        self.meta_year.setEnabled(False)
        self.meta_year_unknown = QCheckBox("Unknown")
        self.meta_year_unknown.setObjectName("metaYearUnknown")
        self.meta_year_unknown.setChecked(True)
        self.meta_year_unknown.toggled.connect(
            lambda unknown: self.meta_year.setEnabled(not unknown)
        )
        year_layout.addWidget(self.meta_year)
        year_layout.addWidget(self.meta_year_unknown)
        year_layout.addStretch()
        form.addLayout(year_layout, r, 1)
        r += 1

        form.addWidget(QLabel("Genre:"), r, 0)
        self.meta_genre = WheelSafeComboBox()
        self.meta_genre.setObjectName("metaGenreCombo")
        self.meta_genre.setEditable(True)
        self.meta_genre.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.meta_genre.addItems(METADATA_GENRES)
        form.addWidget(self.meta_genre, r, 1)
        r += 1

        form.addWidget(QLabel("Track #:"), r, 0)
        self.meta_track = QLineEdit()
        self.meta_track.setPlaceholderText("1")
        form.addWidget(self.meta_track, r, 1)
        r += 1

        r = self._add_metadata_section_header(form, r, "Artist credits")
        form.addWidget(QLabel("Primary Artist:"), r, 0)
        self.meta_artist = QLineEdit()
        self.meta_artist.setObjectName("metadataPrimaryArtist")
        self.meta_artist.setPlaceholderText("Primary artist")
        form.addWidget(self.meta_artist, r, 1)
        r += 1

        for credit_type, label in (
            ("secondary", "Secondary Artists:"),
            ("featured", "Featured Artists:"),
            ("producer", "Producers:"),
        ):
            form.addWidget(QLabel(label), r, 0, Qt.AlignmentFlag.AlignTop)
            credit_layout = QVBoxLayout()
            credit_layout.setContentsMargins(0, 0, 0, 0)
            credit_widget = QWidget()
            credit_widget.setLayout(credit_layout)
            setattr(self, f"meta_{credit_type}_artist_layout", credit_layout)
            setattr(self, f"meta_{credit_type}_artist_rows", [])
            form.addWidget(credit_widget, r, 1)

            add_button = QToolButton()
            add_button.setObjectName("metadataAddButton")
            add_button.setText("+")
            add_button.setToolTip({
                "secondary": "Add another secondary artist",
                "featured": "Add another featured artist",
                "producer": "Add another producer",
            }[credit_type])
            add_button.clicked.connect(
                lambda checked=False, current=credit_type:
                    self._add_metadata_credit_row(current)
            )
            form.addWidget(add_button, r, 2, Qt.AlignmentFlag.AlignTop)
            self._add_metadata_credit_row(credit_type)
            r += 1

        r = self._add_metadata_section_header(form, r, "Notes and artwork")
        form.addWidget(QLabel("Comment:"), r, 0)
        self.meta_comment = QTextEdit()
        self.meta_comment.setObjectName("metaComment")
        self.meta_comment.setMaximumHeight(50)
        self.meta_comment.setPlaceholderText("Add comments...")
        form.addWidget(self.meta_comment, r, 1)
        r += 1
        
        form.addWidget(QLabel("Cover Art:"), r, 0, Qt.AlignmentFlag.AlignTop)
        cover_layout = QHBoxLayout()
        
        self.meta_cover = QLabel()
        self.meta_cover.setObjectName("metaCover")
        self.meta_cover.setFixedSize(120, 120)
        self.meta_cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.meta_cover.setPixmap(
            high_quality_cover_pixmap(
                resource_path("assets/icons/song.png"),
                120,
                120,
                dpr=self.meta_cover.devicePixelRatioF(),
            )
        )
        
        cover_btns = QVBoxLayout()
        cover_btns.setSpacing(5)
        
        load_img = QPushButton("Load...")
        load_img.clicked.connect(self.parent.metadata_load_cover)
        cover_btns.addWidget(load_img)
        
        remove_img = QPushButton("Remove")
        remove_img.clicked.connect(self.parent.metadata_remove_cover)
        cover_btns.addWidget(remove_img)
        
        cover_btns.addStretch()
        
        cover_layout.addWidget(self.meta_cover)
        cover_layout.addLayout(cover_btns)
        cover_layout.addStretch()
        form.addLayout(cover_layout, r, 1)
        r += 1
        
        save_btn = QPushButton("Save Metadata")
        save_btn.setObjectName("saveMetaBtn")
        save_btn.clicked.connect(self.parent.save_metadata)
        save_btn.setMinimumHeight(35)
        form.addWidget(save_btn, r, 0, 1, 2)
        
        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _add_metadata_section_header(self, form, row, title):
        heading = QLabel(title)
        heading.setObjectName("metadataSectionTitle")
        form.addWidget(heading, row, 0, 1, 3)
        return row + 1

    def _add_metadata_credit_row(self, artist_type, value=""):
        rows = getattr(self, f"meta_{artist_type}_artist_rows")
        row_layout = getattr(self, f"meta_{artist_type}_artist_layout")
        row_widget = QWidget()
        row_widget.setObjectName("metadataCreditRow")
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        line_edit = QLineEdit()
        line_edit.setObjectName("metadataCreditInput")
        line_edit.setPlaceholderText({
            "secondary": "Secondary artist",
            "featured": "Featured artist",
            "producer": "Producer",
        }[artist_type])
        line_edit.setText(value)
        remove_button = QToolButton()
        remove_button.setObjectName("metadataRemoveButton")
        remove_button.setText("-")
        remove_button.setToolTip(f"Remove {artist_type}")
        remove_button.clicked.connect(
            lambda checked=False, current=line_edit:
                self._remove_metadata_credit_row(artist_type, current)
        )
        row.addWidget(line_edit)
        row.addWidget(remove_button)
        row_layout.addWidget(row_widget)
        rows.append((line_edit, row_widget))

    def _remove_metadata_credit_row(self, artist_type, line_edit):
        rows = getattr(self, f"meta_{artist_type}_artist_rows")
        row_layout = getattr(self, f"meta_{artist_type}_artist_layout")
        for index, (current, row_widget) in enumerate(rows):
            if current is not line_edit:
                continue
            if len(rows) == 1:
                current.clear()
                return
            rows.pop(index)
            row_layout.removeWidget(row_widget)
            row_widget.deleteLater()
            return

    def set_metadata_credits(self, artist_type, values):
        rows = getattr(self, f"meta_{artist_type}_artist_rows")
        row_layout = getattr(self, f"meta_{artist_type}_artist_layout")
        for _, row_widget in rows:
            row_layout.removeWidget(row_widget)
            row_widget.deleteLater()
        rows.clear()
        for value in values or [""]:
            self._add_metadata_credit_row(artist_type, str(value))

    def get_metadata_credits(self, artist_type):
        rows = getattr(self, f"meta_{artist_type}_artist_rows")
        return [
            line_edit.text().strip()
            for line_edit, _ in rows
            if line_edit.text().strip()
        ]

    def set_metadata_artists(self, artist_type, values):
            self.set_metadata_credits(artist_type, values)

    def get_metadata_artists(self, artist_type):
            return self.get_metadata_credits(artist_type)
    
    def get_frame(self):
        return self.frame
    
    def get_stack(self):
        return self.stack

    def get_video_templates_page(self):
        return self.video_templates_page

from __future__ import annotations

import re

from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config.themes import get_theme


_NUMBER_RE = re.compile(r"^\d+(?:\.\d+)?$")


def parse_timestamp(text: str) -> float | None:
    """Parse a timestamp like '1:43', '02:30.5', '1:02:15', or '103' into seconds."""
    raw = (text or "").strip()
    if not raw:
        return None

    parts = raw.split(":")
    if len(parts) > 3:
        return None

    if len(parts) == 1:
        if not _NUMBER_RE.match(parts[0]):
            return None
        value = float(parts[0])
        return value if value >= 0.0 else None

    if len(parts) == 2:
        mins_str, secs_str = parts
        if not mins_str.isdigit() or not _NUMBER_RE.match(secs_str):
            return None
        mins = int(mins_str)
        secs = float(secs_str)
        if secs >= 60.0:
            return None
        return mins * 60.0 + secs

    hours_str, mins_str, secs_str = parts
    if (
        not hours_str.isdigit()
        or not mins_str.isdigit()
        or not _NUMBER_RE.match(secs_str)
    ):
        return None
    hours = int(hours_str)
    mins = int(mins_str)
    secs = float(secs_str)
    if mins >= 60 or secs >= 60.0:
        return None
    return hours * 3600.0 + mins * 60.0 + secs


def format_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS (or H:MM:SS for tracks >= 1 hour)."""
    total = max(0, int(round(float(seconds))))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_segment_length(seconds: float) -> str:
    total = max(0, int(round(float(seconds))))
    if total < 60:
        return f"{total}s"
    minutes, secs = divmod(total, 60)
    if secs == 0:
        return f"{minutes}m"
    return f"{minutes}m {secs:02d}s"


class _RangePreviewBar(QWidget):
    """Minimal proportional timeline preview of the selected A-B loop range."""

    def __init__(self, accent: str, muted: str, track_bg: str, parent=None):
        super().__init__(parent)
        self._accent = QColor(accent)
        self._muted = QColor(muted)
        self._track_bg = QColor(track_bg)
        self._start_ratio: float | None = None
        self._end_ratio: float | None = None
        self.setFixedHeight(20)

    def set_range(self, start_ratio: float | None, end_ratio: float | None):
        self._start_ratio = (
            max(0.0, min(1.0, float(start_ratio)))
            if start_ratio is not None
            else None
        )
        self._end_ratio = (
            max(0.0, min(1.0, float(end_ratio)))
            if end_ratio is not None
            else None
        )
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.contentsRect().adjusted(4, 7, -4, -7)
        if rect.width() <= 2:
            return

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._track_bg)
        painter.drawRoundedRect(QRectF(rect), 3.0, 3.0)

        has_range = (
            self._start_ratio is not None
            and self._end_ratio is not None
            and self._end_ratio > self._start_ratio
        )
        if has_range:
            x1 = rect.left() + rect.width() * self._start_ratio
            x2 = rect.left() + rect.width() * self._end_ratio
            painter.setBrush(self._accent)
            painter.drawRoundedRect(
                QRectF(x1, rect.top(), max(3.0, x2 - x1), rect.height()),
                3.0,
                3.0,
            )

            marker_pen = QPen(self._accent, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(marker_pen)
            painter.drawLine(QPointF(x1, rect.top() - 4), QPointF(x1, rect.bottom() + 4))
            painter.drawLine(QPointF(x2, rect.top() - 4), QPointF(x2, rect.bottom() + 4))
        elif self._start_ratio is not None:
            x1 = rect.left() + rect.width() * self._start_ratio
            painter.setPen(QPen(self._accent, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(x1, rect.top() - 4), QPointF(x1, rect.bottom() + 4))


class LoopSectionDialog(QDialog):
    """Compact dialog for repeating a specific A-B section of the current track."""

    def __init__(
        self,
        parent=None,
        *,
        track_title: str = "",
        duration: float = 0.0,
        get_current_position=None,
        initial_start: float | None = None,
        initial_end: float | None = None,
        dark_mode: bool = True,
    ):
        super().__init__(parent)
        self.setWindowTitle("Loop Section")
        self.setModal(True)
        self.setFixedWidth(392)

        self._duration = max(0.0, float(duration or 0.0))
        self._get_current_position = get_current_position
        self.start_seconds: float | None = None
        self.end_seconds: float | None = None
        self.clear_requested = False

        theme = get_theme("Dark" if dark_mode else "Light")
        bg = theme["bg"]
        surface = theme["surface"]
        surface2 = theme["surface2"]
        text = theme["text"]
        text_secondary = theme["text_secondary"]
        accent = theme["accent"]
        accent_text = "#222222" if dark_mode else "#ffffff"
        border = theme["border"]
        hover = theme["hover"]
        input_bg = theme["input_bg"]
        subtle_border = (
            "rgba(255, 255, 255, 0.08)"
            if dark_mode
            else "rgba(0, 0, 0, 0.10)"
        )
        error_color = "#ff6b6b" if dark_mode else "#c92a2a"
        self._text_secondary = text_secondary
        self._error_color = error_color

        self.setStyleSheet(
            f"""
            QDialog {{
                background-color: {bg};
                color: {text};
            }}
            QLabel#loopTrackTitle {{
                color: {text};
                font-size: 13px;
                font-weight: 600;
            }}
            QLabel#loopTrackDuration {{
                color: {text_secondary};
                font-size: 11px;
            }}
            QLabel#loopFieldLabel {{
                color: {text_secondary};
                font-size: 12px;
                font-weight: 500;
            }}
            QLineEdit#loopTimeInput {{
                background-color: {input_bg};
                color: {text};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 7px 10px;
                font-size: 13px;
                font-family: "Consolas", "Segoe UI", monospace;
            }}
            QLineEdit#loopTimeInput:focus {{
                border: 1px solid {accent};
            }}
            QPushButton#loopNowBtn {{
                background-color: {surface2};
                color: {text};
                border: 1px solid {subtle_border};
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton#loopNowBtn:hover {{
                background-color: {hover};
            }}
            QLabel#loopSummaryLabel {{
                color: {text_secondary};
                font-size: 11px;
            }}
            QFrame#loopDivider {{
                background-color: {subtle_border};
                border: none;
            }}
            QPushButton#loopClearBtn {{
                background-color: transparent;
                color: {text_secondary};
                border: 1px solid {subtle_border};
                border-radius: 6px;
                padding: 7px 14px;
                font-size: 12px;
            }}
            QPushButton#loopClearBtn:hover {{
                background-color: {hover};
                color: {text};
            }}
            QPushButton#loopClearBtn:disabled {{
                color: {border};
            }}
            QPushButton#loopCancelBtn {{
                background-color: {surface};
                color: {text};
                border: 1px solid {subtle_border};
                border-radius: 6px;
                padding: 7px 14px;
                font-size: 12px;
            }}
            QPushButton#loopCancelBtn:hover {{
                background-color: {hover};
            }}
            QPushButton#loopApplyBtn {{
                background-color: {accent};
                color: {accent_text};
                border: none;
                border-radius: 6px;
                padding: 7px 16px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#loopApplyBtn:hover {{
                opacity: 0.9;
            }}
            QPushButton#loopApplyBtn:disabled {{
                background-color: {surface2};
                color: {text_secondary};
            }}
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Header row: track title + duration
        header = QHBoxLayout()
        header.setSpacing(8)
        title_text = (track_title or "Current Track").strip()
        self.track_label = QLabel(title_text)
        self.track_label.setObjectName("loopTrackTitle")
        self.track_label.setWordWrap(False)
        fm = self.track_label.fontMetrics()
        if fm.horizontalAdvance(title_text) > 265:
            self.track_label.setText(
                fm.elidedText(title_text, Qt.TextElideMode.ElideRight, 265)
            )
            self.track_label.setToolTip(title_text)
        self.duration_label = QLabel(
            format_timestamp(self._duration) if self._duration > 0 else "--:--"
        )
        self.duration_label.setObjectName("loopTrackDuration")
        header.addWidget(self.track_label, 1)
        header.addWidget(self.duration_label, 0, Qt.AlignmentFlag.AlignRight)
        root.addLayout(header)

        # Visual proportional range bar
        self.preview_bar = _RangePreviewBar(accent, text_secondary, surface2)
        root.addWidget(self.preview_bar)

        # Start / End inputs
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        start_label = QLabel("Start (A)")
        start_label.setObjectName("loopFieldLabel")
        self.start_input = QLineEdit()
        self.start_input.setObjectName("loopTimeInput")
        self.start_input.setPlaceholderText("0:00")
        self.start_now_btn = QPushButton("Now")
        self.start_now_btn.setObjectName("loopNowBtn")
        self.start_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_now_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.start_now_btn.clicked.connect(self._fill_start_now)

        end_label = QLabel("End (B)")
        end_label.setObjectName("loopFieldLabel")
        self.end_input = QLineEdit()
        self.end_input.setObjectName("loopTimeInput")
        self.end_input.setPlaceholderText(
            format_timestamp(self._duration) if self._duration > 0 else "2:30"
        )
        self.end_now_btn = QPushButton("Now")
        self.end_now_btn.setObjectName("loopNowBtn")
        self.end_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.end_now_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.end_now_btn.clicked.connect(self._fill_end_now)

        grid.addWidget(start_label, 0, 0)
        grid.addWidget(self.start_input, 0, 1)
        grid.addWidget(self.start_now_btn, 0, 2)
        grid.addWidget(end_label, 1, 0)
        grid.addWidget(self.end_input, 1, 1)
        grid.addWidget(self.end_now_btn, 1, 2)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)

        # Live range summary / validation feedback
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("loopSummaryLabel")
        self.summary_label.setFixedHeight(18)
        root.addWidget(self.summary_label)

        divider = QFrame()
        divider.setObjectName("loopDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)

        # Footer buttons
        footer = QHBoxLayout()
        footer.setSpacing(8)

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setObjectName("loopClearBtn")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setEnabled(
            initial_start is not None or initial_end is not None
        )
        self.clear_btn.clicked.connect(self._on_clear)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("loopCancelBtn")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)

        self.apply_btn = QPushButton("Start Loop")
        self.apply_btn.setObjectName("loopApplyBtn")
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.setDefault(True)
        self.apply_btn.clicked.connect(self._on_apply)

        footer.addWidget(self.clear_btn)
        footer.addStretch(1)
        footer.addWidget(self.cancel_btn)
        footer.addWidget(self.apply_btn)
        root.addLayout(footer)

        if initial_start is not None:
            self.start_input.setText(format_timestamp(initial_start))
        if initial_end is not None:
            self.end_input.setText(format_timestamp(initial_end))

        self.start_input.textChanged.connect(self._refresh_preview)
        self.end_input.textChanged.connect(self._refresh_preview)
        self._refresh_preview()

        if initial_start is None:
            self.start_input.setFocus()
        elif initial_end is None:
            self.end_input.setFocus()
        else:
            self.start_input.selectAll()
            self.start_input.setFocus()

    def _current_pos(self) -> float:
        if callable(self._get_current_position):
            try:
                return max(0.0, float(self._get_current_position()))
            except Exception:
                return 0.0
        return 0.0

    def _fill_start_now(self):
        self.start_input.setText(format_timestamp(self._current_pos()))

    def _fill_end_now(self):
        self.end_input.setText(format_timestamp(self._current_pos()))

    def _validate(self) -> tuple[float | None, float | None, str | None]:
        start_text = self.start_input.text().strip()
        end_text = self.end_input.text().strip()

        if not start_text and not end_text:
            return None, None, None

        start = parse_timestamp(start_text) if start_text else None
        end = parse_timestamp(end_text) if end_text else None

        if start_text and start is None:
            return None, end, "Invalid start time (use M:SS)"
        if end_text and end is None:
            return start, None, "Invalid end time (use M:SS)"
        if start is None or end is None:
            return start, end, None
        if self._duration > 0 and start >= self._duration:
            return start, end, f"Start exceeds {format_timestamp(self._duration)}"
        if end <= start:
            return start, end, "End time must be after start time"
        if self._duration > 0 and end > self._duration + 0.5:
            return start, end, f"End exceeds {format_timestamp(self._duration)}"

        clamped_end = min(end, self._duration) if self._duration > 0 else end
        if clamped_end <= start:
            return start, end, "End time must be after start time"
        return start, clamped_end, None

    def _refresh_preview(self):
        start, end, error = self._validate()
        if self._duration > 0:
            s_ratio = (start / self._duration) if start is not None else None
            e_ratio = (end / self._duration) if end is not None else None
            self.preview_bar.set_range(s_ratio, e_ratio)
        else:
            self.preview_bar.set_range(None, None)

        if error:
            self.summary_label.setStyleSheet(f"color: {self._error_color}; font-size: 11px;")
            self.summary_label.setText(error)
            self.apply_btn.setEnabled(False)
        elif start is not None and end is not None:
            self.summary_label.setStyleSheet(f"color: {self._text_secondary}; font-size: 11px;")
            self.summary_label.setText(
                f"{format_timestamp(start)} – {format_timestamp(end)}  ·  "
                f"{format_segment_length(end - start)}"
            )
            self.apply_btn.setEnabled(True)
        else:
            self.summary_label.setStyleSheet(f"color: {self._text_secondary}; font-size: 11px;")
            self.summary_label.setText("")
            self.apply_btn.setEnabled(False)

    def _on_apply(self):
        start, end, error = self._validate()
        if error or start is None or end is None:
            self._refresh_preview()
            return
        self.start_seconds = start
        self.end_seconds = end
        self.clear_requested = False
        self.accept()

    def _on_clear(self):
        self.start_seconds = None
        self.end_seconds = None
        self.clear_requested = True
        self.accept()

import os
import re

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QPlainTextEdit, QFileDialog, QMessageBox, QStackedWidget,
    QToolButton, QStyle, QWidget, QFrame, QSizePolicy,
)
from PyQt6.QtCore import Qt, QTimer, QSize, QRectF, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QImage, QLinearGradient,
    QPainter, QPainterPath, QPen, QPixmap,
)
from core.utils import high_quality_cover_pixmap, high_quality_icon, resource_path
from ui.dashboard_panel import SpectrumProgressSlider
from ui.video_templates import _blurred


def _format_lrc_time(position_cs: int) -> str:
    minutes, remainder = divmod(max(0, int(position_cs)), 6000)
    seconds, centiseconds = divmod(remainder, 100)
    return f"{minutes:02d}:{seconds:02d}.{centiseconds:02d}"


def _format_mmss(seconds: float) -> str:
    total = max(0, int(seconds))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


class MusixmatchSyncCanvas(QWidget):
    """Smoothly scrolling Musixmatch-style live lyric stream for tapping sync."""

    line_clicked = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.setMinimumHeight(260)

        self._lines = []
        self._line_times = []
        self._current_index = 0
        self._scroll_y = 0.0
        self._target_scroll_y = 0.0
        self._pulse = 0.0
        self._line_rects = []
        self._sync_active = False

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_animation)

    def set_data(self, lines, line_times, current_index, animate=True, pulse=False):
        self._lines = list(lines)
        self._line_times = list(line_times)
        if self._lines:
            self._current_index = max(0, min(int(current_index), len(self._lines) - 1))
        else:
            self._current_index = 0
        if pulse:
            self._pulse = 1.0
        self._recompute_target_scroll(snap=not animate)
        if animate or self._pulse > 0.01:
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        self.update()

    def set_sync_active(self, active: bool):
        self._sync_active = bool(active)
        self.update()

    def current_index(self) -> int:
        return self._current_index

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._recompute_target_scroll(snap=True)

    def _measure_layout(self):
        """Return list of (y_center, height, font) in content coordinates."""
        w = max(240, self.width())
        text_width = min(w - 220, 680)
        text_width = max(180, text_width)
        flags = int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap)

        active_font = QFont("Segoe UI", 22, QFont.Weight.Bold)
        near_font = QFont("Segoe UI", 14, QFont.Weight.Medium)
        far_font = QFont("Segoe UI", 12)

        active_fm = QFontMetrics(active_font)
        near_fm = QFontMetrics(near_font)
        far_fm = QFontMetrics(far_font)

        entries = []
        y = 0.0
        for idx, text in enumerate(self._lines):
            dist = abs(idx - self._current_index)
            if dist == 0:
                font, fm, pad = active_font, active_fm, 34
            elif dist == 1:
                font, fm, pad = near_font, near_fm, 24
            else:
                font, fm, pad = far_font, far_fm, 18
            rect = fm.boundingRect(0, 0, int(text_width), 600, flags, text or " ")
            h = max(rect.height() + pad, 44 if dist == 0 else 32)
            entries.append((y + h * 0.5, h, font))
            y += h + 6.0
        return entries, text_width

    def _recompute_target_scroll(self, snap=False):
        entries, _ = self._measure_layout()
        if not entries:
            self._target_scroll_y = 0.0
            self._scroll_y = 0.0
            return
        idx = max(0, min(self._current_index, len(entries) - 1))
        self._target_scroll_y = entries[idx][0]
        if snap:
            self._scroll_y = self._target_scroll_y

    def _tick_animation(self):
        changed = False
        diff = self._target_scroll_y - self._scroll_y
        if abs(diff) > 0.4:
            self._scroll_y += diff * 0.24
            changed = True
        elif diff != 0.0:
            self._scroll_y = self._target_scroll_y
            changed = True

        if self._pulse > 0.01:
            self._pulse = max(0.0, self._pulse - 0.07)
            changed = True
        elif self._pulse != 0.0:
            self._pulse = 0.0
            changed = True

        if changed:
            self.update()
        else:
            self._anim_timer.stop()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            for idx, rect in self._line_rects:
                if rect.contains(pos):
                    self.line_clicked.emit(idx)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
        )
        w = float(self.width())
        h = float(self.height())
        self._line_rects = []

        if not self._lines:
            painter.setFont(QFont("Segoe UI", 14))
            painter.setPen(QColor(255, 255, 255, 130))
            painter.drawText(
                QRectF(24, 0, w - 48, h),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                "Paste or import lyrics to start syncing.",
            )
            return

        entries, text_width = self._measure_layout()
        center_screen_y = h * 0.48
        offset_y = center_screen_y - self._scroll_y
        flags = int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap)
        ts_font = QFont("Consolas", 9)

        for idx, (y_center, row_h, font) in enumerate(entries):
            draw_center_y = y_center + offset_y
            top = draw_center_y - row_h * 0.5
            bottom = draw_center_y + row_h * 0.5
            if bottom < -20 or top > h + 20:
                continue

            # Edge vignette fade so lines dissolve smoothly at top and bottom
            fade_zone = min(84.0, h * 0.24)
            edge_alpha = 1.0
            if draw_center_y < fade_zone:
                edge_alpha = max(0.0, draw_center_y / max(1.0, fade_zone))
            elif draw_center_y > h - fade_zone:
                edge_alpha = max(0.0, (h - draw_center_y) / max(1.0, fade_zone))

            dist = idx - self._current_index
            is_active = dist == 0
            pos_cs = self._line_times[idx] if idx < len(self._line_times) else None

            card_w = min(w - 48.0, text_width + 130.0)
            card_x = (w - card_w) * 0.5
            row_rect = QRectF(card_x, top, card_w, row_h)
            self._line_rects.append((idx, row_rect))

            if is_active:
                fill_alpha = int((22 + 34 * self._pulse) * edge_alpha)
                border_alpha = int((55 + 110 * self._pulse) * edge_alpha)
                painter.setBrush(QColor(255, 255, 255, fill_alpha))
                painter.setPen(QPen(QColor(255, 255, 255, border_alpha), 1.2))
                painter.drawRoundedRect(row_rect, 14, 14)

                # Subtle left accent indicator bar like Musixmatch active cursor
                rail_alpha = int((210 if self._sync_active else 130) * edge_alpha)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, rail_alpha))
                painter.drawRoundedRect(
                    QRectF(card_x + 8, top + 10, 3.5, max(12.0, row_h - 20)),
                    2,
                    2,
                )

            # Text color by state (synced past, active hero, upcoming next)
            if is_active:
                base_alpha = 255
            elif dist < 0:
                base_alpha = 115 if pos_cs is not None else 90
            elif dist == 1:
                base_alpha = 165
            elif dist == 2:
                base_alpha = 115
            else:
                base_alpha = 78

            text_color = QColor(255, 255, 255, int(base_alpha * edge_alpha))
            text_rect = QRectF((w - text_width) * 0.5, top + 4, text_width, row_h - 8)
            painter.setFont(font)
            painter.setPen(text_color)
            painter.drawText(text_rect, flags, self._lines[idx])

            # Timestamp badge on the right side for synced lines
            if pos_cs is not None:
                badge_text = _format_lrc_time(pos_cs)
                badge_rect = QRectF(card_x + card_w - 76, draw_center_y - 10, 64, 20)
                badge_bg = QColor(255, 255, 255, int((30 if is_active else 18) * edge_alpha))
                badge_fg = QColor(255, 255, 255, int((220 if is_active else 145) * edge_alpha))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(badge_bg)
                painter.drawRoundedRect(badge_rect, 6, 6)
                painter.setFont(ts_font)
                painter.setPen(badge_fg)
                painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)


class LyricsSyncDialog(QDialog):
    check_online_requested = pyqtSignal()

    def __init__(
        self,
        parent,
        audio_path,
        get_position,
        initial_content="",
        start_playback=None,
        pause_playback=None,
        is_song_done=None,
        *,
        title="",
        artist="",
        cover_data=None,
        get_duration=None,
        seek_to=None,
        resume_playback=None,
        is_playing=None,
        get_visualizer=None,
    ):
        super().__init__(parent)
        self.audio_path = audio_path
        self.get_position = get_position
        self._start_playback = start_playback or (parent.toggle_playback if parent else lambda: None)
        self._pause_playback = pause_playback or (parent.toggle_playback if parent else lambda: None)
        self._resume_playback = resume_playback or self._start_playback
        self._is_song_done = is_song_done or (lambda: False)
        self._get_duration = get_duration or (lambda: 0.0)
        self._seek_to = seek_to
        self._is_playing_cb = is_playing
        self._get_visualizer = get_visualizer

        self._title = title or os.path.splitext(os.path.basename(audio_path or ""))[0] or "Untitled Track"
        self._artist = artist or ""
        self._cover_data = cover_data
        self._backdrop_image = self._build_backdrop_image(cover_data)

        self.synced_lyrics = ""
        self._line_times = []
        self._sync_history = []
        self._sync_started = False
        self._has_ever_started = False
        self._song_done = False
        self._slider_dragging = False

        self._setup_ui()
        if initial_content:
            self.lyrics_edit.setPlainText(initial_content)
        if self._lines_from_text(self.lyrics_edit.toPlainText()):
            self._set_stage_mode(edit_mode=False)
        else:
            self._set_stage_mode(edit_mode=True)

        self.position_timer = QTimer(self)
        self.position_timer.timeout.connect(self._update_playback_position)
        self.finished.connect(self.position_timer.stop)
        self.position_timer.start(33)

    @staticmethod
    def _build_backdrop_image(cover_data):
        if not cover_data:
            return QImage()
        try:
            return _blurred(bytes(cover_data))
        except Exception:
            return QImage()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        if not self._backdrop_image.isNull():
            bg = self._backdrop_image
            scale = max(rect.width() / max(1, bg.width()), rect.height() / max(1, bg.height()))
            bw = bg.width() * scale
            bh = bg.height() * scale
            painter.drawImage(
                QRectF((rect.width() - bw) * 0.5, (rect.height() - bh) * 0.5, bw, bh),
                bg,
            )
            shade = QLinearGradient(0, 0, 0, rect.height())
            shade.setColorAt(0.0, QColor(12, 12, 15, 195))
            shade.setColorAt(0.5, QColor(12, 12, 15, 165))
            shade.setColorAt(1.0, QColor(10, 10, 13, 225))
            painter.fillRect(rect, shade)
        else:
            grad = QLinearGradient(0, 0, 0, rect.height())
            grad.setColorAt(0.0, QColor("#1f1f24"))
            grad.setColorAt(1.0, QColor("#121215"))
            painter.fillRect(rect, grad)

    def _request_online_lookup(self):
        self.online_status_label.setText("Checking online...")
        self.online_status_label.show()
        self.online_button.setEnabled(False)
        self.check_online_requested.emit()

    def set_online_lookup_result(self, content=None, error=None):
        self.online_button.setEnabled(True)
        if not content:
            self.online_status_label.setText(error or "No online lyrics found.")
            self.online_status_label.show()
            return

        current = self.lyrics_edit.toPlainText().strip()
        if current and current != content.strip():
            answer = QMessageBox.question(
                self,
                "Use online lyrics?",
                "Online lyrics were found. Replace and save the lyrics currently in the editor?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.online_status_label.setText("Current lyrics kept.")
                self.online_status_label.show()
                return

        self.lyrics_edit.setPlainText(content)
        self.synced_lyrics = content
        self.accept()

    def _setup_ui(self):
        self.setWindowTitle(f"Lyrics Sync — {self._title}")
        self.setMinimumSize(780, 580)
        self.resize(940, 660)

        self.setStyleSheet("""
            QDialog { background: #141418; color: #f5f5f5; }
            QLabel { color: #f5f5f5; background: transparent; }
            QLabel#syncSubtitle { color: rgba(255, 255, 255, 165); }
            QLabel#syncBadge {
                color: #ffffff;
                background: rgba(255, 255, 255, 22);
                border: 1px solid rgba(255, 255, 255, 28);
                border-radius: 12px;
                padding: 4px 12px;
                font-size: 11px;
                font-weight: 600;
            }
            QLabel#syncOnlineStatus {
                color: rgba(255, 255, 255, 185);
                font-size: 11px;
            }
            QPlainTextEdit#syncEditor {
                background: rgba(18, 18, 22, 190);
                color: #f5f5f5;
                border: 1px solid rgba(255, 255, 255, 28);
                border-radius: 12px;
                padding: 16px;
                font-family: "Segoe UI";
                font-size: 14px;
                selection-background-color: rgba(255, 255, 255, 55);
            }
            QPlainTextEdit#syncEditor:focus {
                border: 1px solid rgba(255, 255, 255, 75);
            }
            QFrame#syncDock {
                background: rgba(16, 16, 20, 175);
                border-top: 1px solid rgba(255, 255, 255, 20);
            }
            QToolButton#syncIconBtn {
                color: rgba(255, 255, 255, 210);
                background: rgba(255, 255, 255, 16);
                border: 1px solid rgba(255, 255, 255, 22);
                border-radius: 6px;
                padding: 4px;
                outline: none;
            }
            QToolButton#syncIconBtn:hover {
                background: rgba(255, 255, 255, 34);
                color: #ffffff;
            }
            QToolButton#syncIconBtn:disabled {
                opacity: 0.4;
                color: rgba(255, 255, 255, 70);
            }
            QToolButton#syncFlatBtn {
                color: #f5f5f5;
                background: transparent;
                border: none;
                border-radius: 6px;
                padding: 4px;
                outline: none;
            }
            QToolButton#syncFlatBtn:hover {
                background: rgba(255, 255, 255, 26);
            }
            QPushButton#syncGhostBtn {
                color: rgba(255, 255, 255, 220);
                background: rgba(255, 255, 255, 18);
                border: 1px solid rgba(255, 255, 255, 26);
                border-radius: 8px;
                padding: 7px 14px;
                font-size: 12px;
                font-weight: 500;
                outline: none;
            }
            QPushButton#syncGhostBtn:hover {
                background: rgba(255, 255, 255, 34);
                color: #ffffff;
            }
            QPushButton#syncGhostBtn:disabled {
                color: rgba(255, 255, 255, 80);
                background: rgba(255, 255, 255, 8);
                border-color: rgba(255, 255, 255, 12);
            }
            QPushButton#syncHeroBtn {
                color: #121215;
                background: #f5f5f5;
                border: none;
                border-radius: 8px;
                padding: 8px 22px;
                font-size: 13px;
                font-weight: 700;
                outline: none;
            }
            QPushButton#syncHeroBtn:hover {
                background: #ffffff;
            }
            QPushButton#syncHeroBtn:pressed {
                background: #dcdcdc;
            }
            QPushButton#syncHeroBtn:disabled {
                color: rgba(255, 255, 255, 90);
                background: rgba(255, 255, 255, 24);
            }
            QPushButton#syncSaveBtn {
                color: #121215;
                background: #e8e8e8;
                border: none;
                border-radius: 8px;
                padding: 7px 16px;
                font-size: 12px;
                font-weight: 700;
                outline: none;
            }
            QPushButton#syncSaveBtn:hover { background: #ffffff; }
            QPushButton#syncSaveBtn:disabled {
                color: rgba(255, 255, 255, 75);
                background: rgba(255, 255, 255, 16);
            }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- Top Header ---
        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(22, 16, 22, 10)
        header_layout.setSpacing(12)

        if self._cover_data:
            cover_lbl = QLabel()
            cover_lbl.setFixedSize(44, 44)
            cover_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dpr = cover_lbl.devicePixelRatioF()
            pix = high_quality_cover_pixmap(
                self._cover_data, 44, 44, dpr=dpr, crop_square=True
            )
            if not pix.isNull():
                rounded = QPixmap(pix.size())
                rounded.setDevicePixelRatio(pix.devicePixelRatio())
                rounded.fill(Qt.GlobalColor.transparent)
                p = QPainter(rounded)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                clip = QPainterPath()
                clip.addRoundedRect(QRectF(0, 0, 44, 44), 6, 6)
                p.setClipPath(clip)
                p.drawPixmap(0, 0, pix)
                p.end()
                cover_lbl.setPixmap(rounded)
                header_layout.addWidget(cover_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title_lbl = QLabel(self._title)
        title_lbl.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        artist_lbl = QLabel(self._artist or "Lyrics Sync Studio")
        artist_lbl.setObjectName("syncSubtitle")
        artist_lbl.setFont(QFont("Segoe UI", 9))
        title_col.addWidget(title_lbl)
        title_col.addWidget(artist_lbl)
        header_layout.addLayout(title_col, 1)

        self.progress_label = QLabel("0 / 0 synced")
        self.progress_label.setObjectName("syncBadge")
        self.progress_label.setFixedHeight(32)
        self.progress_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_layout.addWidget(self.progress_label, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.mode_toggle_btn = QPushButton("Edit Lyrics")
        self.mode_toggle_btn.setObjectName("syncGhostBtn")
        self.mode_toggle_btn.setFixedHeight(32)
        self.mode_toggle_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mode_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode_toggle_btn.clicked.connect(self._toggle_stage_mode)
        header_layout.addWidget(self.mode_toggle_btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.import_button = QToolButton()
        self.import_button.setObjectName("syncIconBtn")
        self.import_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.import_button.setFixedSize(32, 32)
        self.import_button.setIcon(high_quality_icon(resource_path("assets/icons/lyrics.png"), 18, 18))
        self.import_button.setIconSize(QSize(18, 18))
        self.import_button.setToolTip("Upload lyrics file (.txt / .lrc)")
        self.import_button.setAccessibleName("Upload lyrics file")
        self.import_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_button.clicked.connect(self._upload_lyrics)
        header_layout.addWidget(self.import_button)

        self.online_button = QToolButton()
        self.online_button.setObjectName("syncIconBtn")
        self.online_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.online_button.setFixedSize(32, 32)
        self.online_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        self.online_button.setIconSize(QSize(16, 16))
        self.online_button.setToolTip("Check online lyrics again")
        self.online_button.setAccessibleName("Check online lyrics again")
        self.online_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.online_button.clicked.connect(self._request_online_lookup)
        header_layout.addWidget(self.online_button)

        root.addWidget(header)

        # Online lookup status banner (hidden unless active)
        self.online_status_label = QLabel("")
        self.online_status_label.setObjectName("syncOnlineStatus")
        self.online_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.online_status_label.hide()
        root.addWidget(self.online_status_label)

        # --- Center Stack (Page 0: Live Musixmatch Sync Canvas, Page 1: Lyrics Editor) ---
        self.stage_stack = QStackedWidget()

        self.sync_canvas = MusixmatchSyncCanvas(self)
        self.sync_canvas.line_clicked.connect(self._on_canvas_line_clicked)
        self.stage_stack.addWidget(self.sync_canvas)

        editor_page = QWidget()
        editor_layout = QVBoxLayout(editor_page)
        editor_layout.setContentsMargins(36, 12, 36, 16)
        editor_layout.setSpacing(10)
        editor_tip = QLabel("Paste or edit the song lyrics below (one line per lyric), then switch to Sync View.")
        editor_tip.setObjectName("syncSubtitle")
        editor_tip.setFont(QFont("Segoe UI", 10))
        editor_layout.addWidget(editor_tip)

        self.lyrics_edit = QPlainTextEdit()
        self.lyrics_edit.setObjectName("syncEditor")
        self.lyrics_edit.setPlaceholderText("Paste lyrics here, one line at a time...")
        self.lyrics_edit.textChanged.connect(self._lyrics_changed)
        editor_layout.addWidget(self.lyrics_edit, 1)

        self.stage_stack.addWidget(editor_page)
        root.addWidget(self.stage_stack, 1)

        # --- Bottom Dock (Live Spectrum Progress Bar + Musixmatch Controls) ---
        dock = QFrame()
        dock.setObjectName("syncDock")
        dock_layout = QVBoxLayout(dock)
        dock_layout.setContentsMargins(20, 10, 20, 14)
        dock_layout.setSpacing(10)

        # Row 1: Live Spectrum Progress & Scrub Bar
        prog_row = QHBoxLayout()
        prog_row.setContentsMargins(0, 0, 0, 0)
        prog_row.setSpacing(10)

        self.playback_label = QLabel("00:00.00")
        self.playback_label.setFont(QFont("Consolas", 9))
        self.playback_label.setFixedWidth(72)
        self.playback_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.progress_slider = SpectrumProgressSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setRange(0, 1000)
        self.progress_slider.setFixedHeight(24)
        self.progress_slider.set_colors("#f0f0f0", "#8a8a92")
        self.progress_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.progress_slider.sliderPressed.connect(self._on_slider_pressed)
        self.progress_slider.sliderMoved.connect(self._on_slider_moved)
        self.progress_slider.sliderReleased.connect(self._on_slider_released)

        self.total_time_label = QLabel(_format_mmss(self._get_duration()))
        self.total_time_label.setFont(QFont("Consolas", 9))
        self.total_time_label.setFixedWidth(48)
        self.total_time_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        prog_row.addWidget(self.playback_label)
        prog_row.addWidget(self.progress_slider, 1)
        prog_row.addWidget(self.total_time_label)
        dock_layout.addLayout(prog_row)

        # Row 2: Transport & Tap-to-Sync Controls
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 2, 0, 0)
        controls.setSpacing(8)

        self.rewind_button = QPushButton("↺ -3s")
        self.rewind_button.setObjectName("syncGhostBtn")
        self.rewind_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.rewind_button.setToolTip("Rewind 3 seconds (Left Arrow)")
        self.rewind_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rewind_button.clicked.connect(lambda: self._seek_relative(-3.0))
        self.rewind_button.setEnabled(self._seek_to is not None)
        controls.addWidget(self.rewind_button)

        self.undo_button = QPushButton("↶ Undo")
        self.undo_button.setObjectName("syncGhostBtn")
        self.undo_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.undo_button.setToolTip("Undo last synced line (Up Arrow / Backspace)")
        self.undo_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_button.clicked.connect(self._undo_last_line)
        self.undo_button.setEnabled(False)
        controls.addWidget(self.undo_button)

        controls.addStretch(1)

        self.play_pause_button = QToolButton()
        self.play_pause_button.setObjectName("syncFlatBtn")
        self.play_pause_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_pause_button.setFixedSize(36, 36)
        self.play_pause_button.setIcon(high_quality_icon(resource_path("assets/icons/play.png"), 20, 20))
        self.play_pause_button.setIconSize(QSize(20, 20))
        self.play_pause_button.setToolTip("Play / Pause (Space)")
        self.play_pause_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_pause_button.clicked.connect(self._toggle_play_pause)
        controls.addWidget(self.play_pause_button)

        self.start_button = QPushButton("Start Sync")
        self.start_button.setObjectName("syncHeroBtn")
        self.start_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_button.clicked.connect(self._on_hero_button_clicked)
        controls.addWidget(self.start_button)

        controls.addStretch(1)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("syncGhostBtn")
        self.cancel_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self.reject)
        controls.addWidget(self.cancel_button)

        self.end_button = QPushButton("Save Sync")
        self.end_button.setObjectName("syncSaveBtn")
        self.end_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.end_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.end_button.clicked.connect(self._end_sync)
        self.end_button.setEnabled(False)
        controls.addWidget(self.end_button)

        dock_layout.addLayout(controls)

        root.addWidget(dock)

    def _set_stage_mode(self, edit_mode: bool):
        self.stage_stack.setCurrentIndex(1 if edit_mode else 0)
        self.mode_toggle_btn.setText("Sync View" if edit_mode else "Edit Lyrics")
        if edit_mode:
            self.lyrics_edit.setFocus()
        else:
            self.sync_canvas.setFocus()
        self._update_progress()

    def _toggle_stage_mode(self):
        in_edit = self.stage_stack.currentIndex() == 1
        self._set_stage_mode(edit_mode=not in_edit)

    def _is_in_edit_mode(self) -> bool:
        return self.stage_stack.currentIndex() == 1

    def keyPressEvent(self, event):
        if self._is_in_edit_mode():
            if event.key() == Qt.Key.Key_Escape:
                self.reject()
                return
            super().keyPressEvent(event)
            return

        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Down):
            self._on_hero_button_clicked()
            event.accept()
            return
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Backspace):
            self._undo_last_line()
            event.accept()
            return
        if key == Qt.Key.Key_Space:
            self._toggle_play_pause()
            event.accept()
            return
        if key == Qt.Key.Key_Left:
            self._seek_relative(-3.0)
            event.accept()
            return
        if key == Qt.Key.Key_Right:
            self._seek_relative(3.0)
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_hero_button_clicked(self):
        if self._is_in_edit_mode():
            self._set_stage_mode(edit_mode=False)
        if not self._sync_started:
            self._start_sync()
        else:
            self._sync_line()

    def _toggle_play_pause(self):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        if not lines or self._song_done:
            return
        playing = bool(self._is_playing_cb()) if self._is_playing_cb else self._sync_started
        if playing:
            self._pause_playback()
            self._sync_started = False
        else:
            if not self._has_ever_started:
                self._start_sync()
                return
            self._sync_started = True
            self._resume_playback()
        self._update_progress()

    def _seek_relative(self, delta_seconds: float):
        if self._seek_to is None:
            return
        duration = max(0.0, float(self._get_duration() or 0.0))
        target = max(0.0, float(self.get_position()) + delta_seconds)
        if duration > 0:
            target = min(duration, target)
        self._song_done = False
        self._seek_to(target)

    def _on_slider_pressed(self):
        self._slider_dragging = True

    def _on_slider_moved(self, value):
        duration = max(0.0, float(self._get_duration() or 0.0))
        if duration > 0:
            pos_cs = round(((value / 1000.0) * duration) * 100)
            self.playback_label.setText(_format_lrc_time(pos_cs))

    def _on_slider_released(self):
        self._slider_dragging = False
        if self._seek_to is None:
            return
        duration = max(0.0, float(self._get_duration() or 0.0))
        if duration > 0:
            target = (self.progress_slider.value() / 1000.0) * duration
            self._song_done = False
            self._seek_to(target)

    def _on_canvas_line_clicked(self, index: int):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        if index < 0 or index >= len(lines):
            return
        self.sync_canvas.set_data(lines, self._line_times, index, animate=True)
        self.sync_canvas.setFocus()
        self._update_progress()

    def _update_playback_position(self):
        pos = max(0.0, float(self.get_position()))
        position_cs = round(pos * 100)
        if not self._slider_dragging:
            self.playback_label.setText(_format_lrc_time(position_cs))

        duration = max(0.0, float(self._get_duration() or 0.0))
        if duration > 0:
            self.total_time_label.setText(_format_mmss(duration))
            if not self._slider_dragging:
                val = int(min(1000, max(0, (pos / duration) * 1000)))
                self.progress_slider.blockSignals(True)
                self.progress_slider.setValue(val)
                self.progress_slider.blockSignals(False)

        playing = bool(self._is_playing_cb()) if self._is_playing_cb else self._sync_started
        icon_name = "pause.png" if playing else "play.png"
        self.play_pause_button.setIcon(
            high_quality_icon(resource_path(f"assets/icons/{icon_name}"), 20, 20)
        )

        if self._get_visualizer is not None:
            if playing:
                levels, beat = self._get_visualizer()
                self.progress_slider.set_spectrum(levels)
                self.progress_slider.set_beat_level(beat)
            else:
                self.progress_slider.clear_spectrum()

        if not self._song_done and self._is_song_done():
            self._song_done = True
            self._sync_started = False
            self._update_progress()

    def _start_sync(self):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        if not lines or self._song_done:
            return
        next_line = next(
            (i for i, time in enumerate(self._line_times) if time is None),
            None,
        )
        if next_line is None:
            return
        if self._is_in_edit_mode():
            self._set_stage_mode(edit_mode=False)
        self._sync_started = True
        if not self._has_ever_started:
            self._has_ever_started = True
            self._start_playback()
        else:
            self._resume_playback()
        self.sync_canvas.set_data(lines, self._line_times, next_line, animate=True)
        self.sync_canvas.setFocus()
        self._update_progress()

    def _undo_last_line(self):
        if not self._sync_history:
            return
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        line_index, previous_time = self._sync_history.pop()
        if 0 <= line_index < len(self._line_times):
            self._line_times[line_index] = previous_time
            self.sync_canvas.set_data(lines, self._line_times, line_index, animate=True)
        # Rewind slightly so the user can re-tap immediately like Musixmatch
        if self._seek_to is not None and self._sync_started:
            self._seek_relative(-2.0)
        self._update_progress()

    @staticmethod
    def _lines_from_text(text):
        lines = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            while True:
                stripped = re.sub(
                    r'^\[(?:\d+:\d{2}(?:[.,]\d{1,3})?|[a-z]+:[^\]]*)\]\s*',
                    '',
                    line,
                    count=1,
                    flags=re.IGNORECASE,
                )
                if stripped == line:
                    break
                line = stripped
            line = re.sub(r'<\d+:\d{2}(?:[.,]\d{1,3})?>', '', line)
            if line:
                lines.append(line)
        return lines

    def _upload_lyrics(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Upload Lyrics",
            os.path.dirname(self.audio_path),
            "Lyrics Files (*.txt *.lrc);;All Files (*)",
        )
        if not file_path:
            return
        try:
            with open(file_path, "r", encoding="utf-8-sig") as lyrics_file:
                self.lyrics_edit.setPlainText(lyrics_file.read())
            if self._lines_from_text(self.lyrics_edit.toPlainText()):
                self._set_stage_mode(edit_mode=False)
        except (OSError, UnicodeError) as exc:
            QMessageBox.warning(self, "Could not read lyrics", str(exc))

    def _lyrics_changed(self):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        if not self._sync_history:
            self._line_times = [None] * len(lines)
            self.sync_canvas.set_data(lines, self._line_times, 0, animate=False)
        self._update_progress()

    def _update_progress(self, _row=None):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        total = len(lines)
        synced = sum(position is not None for position in self._line_times)
        completed = synced == total and total > 0

        can_edit = not self._sync_started and not self._sync_history
        self.lyrics_edit.setEnabled(can_edit)
        self.import_button.setEnabled(can_edit)
        self.online_button.setEnabled(can_edit)
        self.mode_toggle_btn.setEnabled(can_edit or self._is_in_edit_mode())
        self.undo_button.setEnabled(bool(self._sync_history))
        self.sync_canvas.set_sync_active(self._sync_started)

        if self._sync_started and not completed:
            self.start_button.setText("Tap to Sync  ↓")
            self.start_button.setEnabled(not self._song_done and total > 0)
        elif completed:
            self.start_button.setText("All Lines Synced")
            self.start_button.setEnabled(False)
        else:
            self.start_button.setText("Resume Sync" if self._has_ever_started else "Start Sync")
            self.start_button.setEnabled(not self._song_done and total > 0)

        self.end_button.setEnabled(self._sync_started or synced > 0)
        self.end_button.setText(f"Save ({synced}/{total})" if synced > 0 else "Save Sync")

        if self._song_done:
            self.progress_label.setText(f"Song ended · {synced}/{total}")
        elif completed:
            self.progress_label.setText(f"All {total} lines synced")
        elif total == 0:
            self.progress_label.setText("No lyrics")
        else:
            self.progress_label.setText(f"{synced} / {total} synced")

    def _sync_line(self):
        if not self._sync_started or self._song_done:
            return
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        line_index = self.sync_canvas.current_index()
        if line_index < 0 or line_index >= len(lines):
            return

        position_cs = max(0, round(self.get_position() * 100))
        previous_time = self._line_times[line_index]
        earlier_times = [t for t in self._line_times[:line_index] if t is not None]
        later_times = [t for t in self._line_times[line_index + 1:] if t is not None]
        if earlier_times and position_cs < max(earlier_times):
            QMessageBox.warning(
                self,
                "Sync position moved backwards",
                "Sync this line after the previous lyric line, or undo that timing first.",
            )
            return
        if later_times and position_cs > min(later_times):
            QMessageBox.warning(
                self,
                "Sync position is too late",
                "Sync this line before the next lyric line, or undo that timing first.",
            )
            return
        self._sync_history.append((line_index, previous_time))
        self._line_times[line_index] = position_cs
        all_synced = all(time is not None for time in self._line_times)
        if all_synced:
            self._sync_started = False
            self._pause_playback()
        next_index = next(
            (i for i, time in enumerate(self._line_times) if time is None),
            line_index,
        )
        self.sync_canvas.set_data(
            lines, self._line_times, next_index, animate=True, pulse=True
        )
        self._update_progress()

    def _end_sync(self):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        synced_count = sum(position is not None for position in self._line_times)
        if self._sync_started:
            self._pause_playback()
        self._sync_started = False
        self._update_progress()
        if not lines or synced_count == 0:
            QMessageBox.information(
                self, "No synced lines", "Timestamp at least one lyric line before saving sync."
            )
            return
        answer = QMessageBox.question(
            self,
            "Save synced lyrics?",
            f"Save {synced_count} of {len(lines)} synced lines to this song?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.reject()
            return
        self.synced_lyrics = self._build_lrc(lines)
        self.accept()

    def _build_lrc(self, lines):
        lrc_lines = []
        for position_cs, text in zip(self._line_times, lines):
            if position_cs is None:
                continue
            lrc_lines.append(f"[{_format_lrc_time(position_cs)}]{text}")
        return "\n".join(lrc_lines)


class LyricsTimingDialog(QDialog):
    def __init__(self, parent, timing_offset, on_change):
        super().__init__(parent)
        if parent:
            self.setStyleSheet(parent.styleSheet())
        self.timing_offset = float(timing_offset)
        self._initial_offset = float(timing_offset)
        self._on_change = on_change
        self.resync_requested = False
        self.setWindowTitle("Adjust Lyrics Timing")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        heading = QLabel("Adjust lyric timing")
        heading.setFont(QFont("Segoe UI", 15, QFont.Weight.Bold))
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(heading)

        instructions = QLabel(
            "Use the timing buttons while the song plays. Changes preview immediately."
        )
        instructions.setWordWrap(True)
        instructions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(instructions)

        self.offset_label = QLabel()
        self.offset_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.offset_label.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        layout.addWidget(self.offset_label)

        fine_buttons = QHBoxLayout()
        earlier_fine = QPushButton("Earlier 0.1 s")
        earlier_fine.clicked.connect(lambda: self._adjust(100))
        fine_buttons.addWidget(earlier_fine)
        later_fine = QPushButton("Later 0.1 s")
        later_fine.clicked.connect(lambda: self._adjust(-100))
        fine_buttons.addWidget(later_fine)
        layout.addLayout(fine_buttons)

        coarse_buttons = QHBoxLayout()
        earlier_coarse = QPushButton("Earlier 0.5 s")
        earlier_coarse.clicked.connect(lambda: self._adjust(500))
        coarse_buttons.addWidget(earlier_coarse)
        later_coarse = QPushButton("Later 0.5 s")
        later_coarse.clicked.connect(lambda: self._adjust(-500))
        coarse_buttons.addWidget(later_coarse)
        layout.addLayout(coarse_buttons)

        actions = QHBoxLayout()
        resync_button = QPushButton("Re-sync lines...")
        resync_button.clicked.connect(self._request_resync)
        actions.addWidget(resync_button)
        reset_button = QPushButton("Reset")
        reset_button.clicked.connect(self._reset)
        actions.addWidget(reset_button)
        actions.addStretch()
        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        actions.addWidget(cancel_button)
        done_button = QPushButton("Done")
        done_button.clicked.connect(self.accept)
        actions.addWidget(done_button)
        layout.addLayout(actions)
        self._update_label()

    def _adjust(self, amount_ms):
        self.timing_offset += amount_ms
        self._on_change(self.timing_offset)
        self._update_label()

    def _reset(self):
        self.timing_offset = 0.0
        self._on_change(self.timing_offset)
        self._update_label()

    def _request_resync(self):
        self.resync_requested = True
        self.accept()

    def _update_label(self):
        lyric_shift_ms = -self.timing_offset
        direction = "later" if lyric_shift_ms > 0 else "earlier"
        self.offset_label.setText(
            f"Lyrics: {abs(int(lyric_shift_ms))} ms {direction}"
            if lyric_shift_ms
            else "Lyrics timing: aligned"
        )

    def reject(self):
        self._on_change(self._initial_offset)
        super().reject()

import html
import re

from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QStackedWidget,
    QScrollArea, QWidget, QSlider, QPushButton, QFileDialog,
    QLineEdit, QTextEdit, QGridLayout, QMessageBox, QStyle, QStyleOptionSlider,
    QToolButton, QComboBox, QDateEdit, QCheckBox, QSizePolicy
)
from PyQt6.QtCore import Qt, QSize, QPointF, QDate
from PyQt6.QtGui import (
    QColor, QFont, QPainter, QPen, QPixmap, QMouseEvent,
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


class SpectrumProgressSlider(ClickableSlider):
    """Seek bar with live frequency bars and a beat-reactive playhead."""

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self._spectrum = [0.0] * 48
        self._beat_level = 0.0
        self._accent = QColor("#404040")
        self._muted = QColor("#555555")
        self.setFixedHeight(32)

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
        self.update()

    def clear_spectrum(self):
        self._spectrum = [0.0] * len(self._spectrum)
        self._beat_level = 0.0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.contentsRect().adjusted(6, 2, -6, -2)
        center_y = rect.center().y()
        progress = (
            (self.value() - self.minimum())
            / max(1, self.maximum() - self.minimum())
        )
        elapsed_x = rect.left() + round(rect.width() * progress)

        track = QColor(self._muted)
        track.setAlpha(45)
        painter.setPen(
            QPen(
                track,
                3,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        painter.drawLine(rect.left(), center_y, rect.right(), center_y)

        slot_width = rect.width() / max(1, len(self._spectrum))
        pen_width = max(1.0, slot_width * 0.52)
        elapsed_color = QColor(self._accent)
        elapsed_color.setAlpha(245)
        elapsed_pen = QPen(
            elapsed_color,
            pen_width,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.SquareCap,
        )
        remaining_color = QColor(self._muted)
        remaining_color.setAlpha(155)
        remaining_pen = QPen(
            remaining_color,
            pen_width,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.SquareCap,
        )
        half_bar_scale = (rect.height() - 4) * 0.5
        for index, level in enumerate(self._spectrum):
            x = rect.left() + (index + 0.5) * slot_width
            half_height = 1.0 + level * half_bar_scale
            painter.setPen(elapsed_pen if x <= elapsed_x else remaining_pen)
            painter.drawLine(
                QPointF(x, center_y - half_height),
                QPointF(x, center_y + half_height),
            )

        painter.setPen(QPen(self._accent, 1.5))
        painter.drawLine(
            QPointF(elapsed_x, rect.top() + 2),
            QPointF(elapsed_x, rect.bottom() - 2),
        )

        pulse_radius = 3 + self._beat_level * 7
        pulse = QColor(self._accent)
        pulse.setAlpha(round(25 + self._beat_level * 85))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pulse)
        painter.drawEllipse(QPointF(elapsed_x, center_y), pulse_radius, pulse_radius)
        painter.setBrush(self._accent)
        painter.drawEllipse(QPointF(elapsed_x, center_y), 2.5, 2.5)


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
        
        self._setup()
        self.video_templates_page = VideoTemplatesPage(parent)

    def apply_theme(self, theme):
        icon = outlined_icon("edit", "#ffffff", "#000000")
        self.timing_edit_button.setIcon(icon)
        self.stage_edit_button.setIcon(icon)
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
        
        self.cover_label = QLabel()
        self.cover_label.setFixedSize(56, 56)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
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
        
        # Stacked content (Lyrics / Metadata)
        self.stack = QStackedWidget()
        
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
        
        self.total_time = QLabel("00:00")
        self.total_time.setFont(QFont("Segoe UI", 9))
        self.total_time.setFixedWidth(42)
        
        prog_layout.addWidget(self.current_time)
        prog_layout.addWidget(self.progress_slider)
        prog_layout.addWidget(self.total_time)
        
        layout.addWidget(self.progress_frame)
    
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

        self.timing_edit_button = QToolButton()
        self.timing_edit_button.setObjectName("lyricsResyncButton")
        self.timing_edit_button.setIcon(
            outlined_icon("edit", "#ffffff", "#000000")
        )
        self.timing_edit_button.setIconSize(QSize(26, 26))
        self.timing_edit_button.setToolTip("Lyrics & template options")
        self.timing_edit_button.setAccessibleName("Lyrics and template options")
        self.timing_edit_button.setFixedSize(34, 34)
        self.timing_edit_button.clicked.connect(
            lambda: self.parent.show_lyrics_options_menu(self.timing_edit_button)
        )
        self.timing_edit_button.setVisible(False)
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
        self.stage_edit_button = QToolButton()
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
            lambda: self.parent.show_lyrics_options_menu(self.stage_edit_button)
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
        self.timing_edit_button.setVisible(bool(available))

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

import html
import re

from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QStackedWidget,
    QScrollArea, QWidget, QSlider, QPushButton, QFileDialog,
    QLineEdit, QTextEdit, QGridLayout, QMessageBox, QStyle, QStyleOptionSlider,
    QToolButton
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QFont, QPixmap, QMouseEvent
from core.utils import resource_path
from ui.lyric_animator import LyricAnimator
from ui.video_widget import outlined_icon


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


class DashboardPanel:
    def __init__(self, parent):
        self.parent = parent
        self.frame = QFrame()
        self.frame.setObjectName("rightPanel")
        self._manual_lyric_font_size = False
        self._last_word_display = None
        
        self._setup()

    def apply_theme(self, theme):
        self.timing_edit_button.setIcon(
            outlined_icon("edit", "#ffffff", "#000000")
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
        self.cover_label.setPixmap(QPixmap(resource_path("assets/icons/song.png")).scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        
        song_details = QVBoxLayout()
        song_details.setSpacing(2)
        
        self.title_label = QLabel("No track selected")
        self.title_label.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        
        self.artist_label = QLabel("")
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
        
        layout.addWidget(self.stack)
        
        # Progress bar
        self.progress_frame = QFrame()
        self.progress_frame.setObjectName("progressFrame")
        self.progress_frame.setMaximumHeight(50)
        prog_layout = QHBoxLayout(self.progress_frame)
        prog_layout.setContentsMargins(20, 5, 20, 5)
        
        self.current_time = QLabel("00:00")
        self.current_time.setFont(QFont("Segoe UI", 9))
        self.current_time.setFixedWidth(42)
        
        self.progress_slider = ClickableSlider(Qt.Orientation.Horizontal)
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
        scroll.setObjectName("lyricsScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        content = QWidget()
        content.setObjectName("lyricsContent")
        lc_layout = QVBoxLayout(content)
        lc_layout.setContentsMargins(40, 20, 40, 20)
        lc_layout.setSpacing(10)
        lc_layout.addStretch()

        self.empty_state_widget = QWidget(content)
        empty_layout = QVBoxLayout(self.empty_state_widget)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_logo = QLabel()
        self.empty_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo = QPixmap(resource_path("assets/icons/logo.png"))
        if not logo.isNull():
            self.empty_logo.setPixmap(
                logo.scaled(
                    180,
                    90,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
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
        self.timing_edit_button.setToolTip("Re-sync lyrics")
        self.timing_edit_button.setAccessibleName("Re-sync lyrics")
        self.timing_edit_button.setFixedSize(34, 34)
        self.timing_edit_button.clicked.connect(
            lambda: self.parent.upload_and_sync_lyrics()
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

        # Cross-fade the lyric labels on each line change instead of snapping;
        # the current line also gets a small scale-in "pop" for emphasis.
        self._prev_animator = LyricAnimator(self.prev_lyric)
        self._current_animator = LyricAnimator(self.current_lyric, pop=True)
        self._next_animator = LyricAnimator(self.next_lyric)

    def set_current_lyric(self, text: str, animate: bool = False):
        """
        Sets the current lyric on the dashboard immediately, safely bypassing animations.
        """
        self._last_word_display = None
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
        self._prev_animator.set_text(text, animate=animate)

    def set_next_lyric(self, text, animate=False):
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
        width = self.lyrics_page.width() - 80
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
        form = QGridLayout(content)
        form.setSpacing(8)
        form.setContentsMargins(25, 15, 25, 15)
        
        r = 0
        
        form.addWidget(QLabel("Title:"), r, 0)
        self.meta_title = QLineEdit()
        self.meta_title.setPlaceholderText("Song title")
        form.addWidget(self.meta_title, r, 1)
        r += 1
        
        form.addWidget(QLabel("Primary Artists:"), r, 0)
        self.meta_artist = QLineEdit()
        self.meta_artist.setPlaceholderText("Artist A & Artist B")
        form.addWidget(self.meta_artist, r, 1)
        r += 1
        
        form.addWidget(QLabel("Featured:"), r, 0)
        self.meta_featured = QLineEdit()
        self.meta_featured.setPlaceholderText("Artist C, Artist D")
        form.addWidget(self.meta_featured, r, 1)
        r += 1
        
        form.addWidget(QLabel("Producers:"), r, 0)
        self.meta_producer = QLineEdit()
        self.meta_producer.setPlaceholderText("Producer 1, Producer 2")
        form.addWidget(self.meta_producer, r, 1)
        r += 1
        
        form.addWidget(QLabel("Album:"), r, 0)
        self.meta_album = QLineEdit()
        self.meta_album.setPlaceholderText("Album name")
        form.addWidget(self.meta_album, r, 1)
        r += 1
        
        form.addWidget(QLabel("Year:"), r, 0)
        self.meta_year = QLineEdit()
        self.meta_year.setPlaceholderText("2024")
        form.addWidget(self.meta_year, r, 1)
        r += 1
        
        form.addWidget(QLabel("Genre:"), r, 0)
        self.meta_genre = QLineEdit()
        self.meta_genre.setPlaceholderText("Genre")
        form.addWidget(self.meta_genre, r, 1)
        r += 1
        
        form.addWidget(QLabel("Track #:"), r, 0)
        self.meta_track = QLineEdit()
        self.meta_track.setPlaceholderText("1")
        form.addWidget(self.meta_track, r, 1)
        r += 1
        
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
        self.meta_cover.setPixmap(QPixmap(resource_path("assets/icons/song.png")).scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        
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
    
    def get_frame(self):
        return self.frame
    
    def get_stack(self):
        return self.stack
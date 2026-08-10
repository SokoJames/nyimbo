from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QStackedWidget,
    QScrollArea, QWidget, QSlider, QPushButton, QFileDialog,
    QLineEdit, QTextEdit, QGridLayout, QMessageBox, QStyle, QStyleOptionSlider
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QPixmap, QMouseEvent
from core.utils import resource_path
from ui.lyric_animator import LyricAnimator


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
        
        self._setup()
    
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
        self.lyrics_page = QWidget()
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
        lc_layout.addWidget(self.current_lyric)
        
        self.next_lyric = QLabel("")
        self.next_lyric.setFont(QFont("Segoe UI", 11))
        self.next_lyric.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.next_lyric.setWordWrap(True)
        self.next_lyric.setMaximumHeight(25)
        lc_layout.addWidget(self.next_lyric)
        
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
        if hasattr(self, "_current_animator") and self._current_animator is not None:
            try:
                self._current_animator.set_text(text, animate=False)
            except Exception:
                pass

        # Direct label backup update
        if hasattr(self, "lyric_label") and self.lyric_label is not None:
            self.lyric_label.setText(text)
        elif hasattr(self, "lbl_current_lyric") and self.lbl_current_lyric is not None:
            self.lbl_current_lyric.setText(text)

    def set_prev_lyric(self, text, animate=False):
        self._prev_animator.set_text(text, animate=animate)

    def set_next_lyric(self, text, animate=False):
        self._next_animator.set_text(text, animate=animate)

    def animate_lyrics(self, current, prev, next_text):
        """Advance to a new synced lyric line, with the transition animated."""
        self.set_current_lyric(current, animate=True)
        self.set_prev_lyric(prev, animate=True)
        self.set_next_lyric(next_text, animate=True)

    def set_lyric_font_size(self, size):
        self.current_lyric.setFont(QFont("Segoe UI", size, QFont.Weight.Bold))
        self._current_animator.set_base_font_size(size)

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
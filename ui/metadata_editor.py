import os
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QSlider, QFileDialog,
    QMenuBar, QMenu, QStatusBar, QFrame, QToolBar,
    QMessageBox, QStyle, QToolButton, QSizePolicy,
    QSplitter, QScrollArea, QListWidget, QListWidgetItem,
    QStackedWidget, QLineEdit, QTextEdit, QGridLayout
)
from PyQt6.QtCore import Qt, QTimer, QSize
from PyQt6.QtGui import QAction, QFont, QIcon, QDragEnterEvent, QDropEvent, QPixmap

from mutagen.mp3 import MP3
from mutagen.id3 import ID3
from mutagen.flac import FLAC
from mutagen.mp4 import MP4

from core.audio_engine import AudioEngine
from core.lyrics_engine import LyricsEngine
from core.utils import high_quality_icon, resource_path

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        
        self.audio = AudioEngine()
        self.lyrics_engine = LyricsEngine()
        self.dark_mode = True
        self.playlist = []
        self.current_track_index = -1
        self.original_cover = None
        self.new_cover_data = None
        self.repeat_mode = 0  # 0=off, 1=one, 2=all
        self.shuffle_mode = False
        
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_playback)
        self.timer.setInterval(50)
        
        self.setup_ui()
        self.setup_menubar()
        self.setup_statusbar()
        
        self.setAcceptDrops(True)
        self.apply_theme()
        
    def setup_ui(self):
        self.setWindowTitle("Lyrics Player")
        self.setMinimumSize(1000, 600)
        self.resize(1100, 650)
        
        central = QWidget()
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # ---- HEADER TOOLBAR ----
        self.header = QToolBar()
        self.header.setObjectName("headerToolbar")
        self.header.setMovable(False)
        self.header.setIconSize(QSize(20, 20))
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(self.header)
        
        logo_label = QLabel("LYRICS")
        logo_label.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        self.header.addWidget(logo_label)
        
        self.header.addSeparator()
        
        self.header_play_btn = QToolButton()
        self.header_play_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        self.header_play_btn.setText("Play")
        self.header_play_btn.clicked.connect(self.toggle_playback)
        self.header.addWidget(self.header_play_btn)
        
        self.header_stop_btn = QToolButton()
        self.header_stop_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaStop))
        self.header_stop_btn.setText("Stop")
        self.header_stop_btn.clicked.connect(self.stop_playback)
        self.header.addWidget(self.header_stop_btn)
        
        self.header_prev_btn = QToolButton()
        self.header_prev_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaSkipBackward))
        self.header_prev_btn.setText("Prev")
        self.header_prev_btn.clicked.connect(lambda: self.skip_time(-10))
        self.header.addWidget(self.header_prev_btn)
        
        self.header_next_btn = QToolButton()
        self.header_next_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaSkipForward))
        self.header_next_btn.setText("Next")
        self.header_next_btn.clicked.connect(lambda: self.skip_time(10))
        self.header.addWidget(self.header_next_btn)
        
        self.header.addSeparator()
        
        # Repeat button
        self.repeat_btn = QToolButton()
        self.repeat_btn.setText("R")
        self.repeat_btn.setToolTip("Repeat: Off")
        self.repeat_btn.clicked.connect(self.toggle_repeat)
        self.header.addWidget(self.repeat_btn)
        
        # Shuffle button
        self.shuffle_btn = QToolButton()
        self.shuffle_btn.setText("S")
        self.shuffle_btn.setToolTip("Shuffle: Off")
        self.shuffle_btn.clicked.connect(self.toggle_shuffle)
        self.header.addWidget(self.shuffle_btn)
        
        self.header.addSeparator()
        
        self.header_volume_btn = QToolButton()
        self.header_volume_btn.setIcon(
            high_quality_icon(
                resource_path("assets/icons/audio-volume-high.png"), 20, 20
            )
        )
        self.header_volume_btn.setText("Vol")
        self.header.addWidget(self.header_volume_btn)
        
        self.header_volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.header_volume_slider.setRange(0, 100)
        self.header_volume_slider.setValue(80)
        self.header_volume_slider.valueChanged.connect(self.change_volume)
        self.header_volume_slider.setFixedWidth(80)
        self.header.addWidget(self.header_volume_slider)
        
        self.header.addSeparator()
        
        self.view_lyrics_btn = QToolButton()
        self.view_lyrics_btn.setText("Lyrics")
        self.view_lyrics_btn.setIcon(
            high_quality_icon(resource_path("assets/icons/view.png"), 20, 20)
        )
        self.view_lyrics_btn.clicked.connect(lambda: self.content_stack.setCurrentIndex(0))
        self.header.addWidget(self.view_lyrics_btn)
        
        self.view_info_btn = QToolButton()
        self.view_info_btn.setText("Info")
        self.view_info_btn.setIcon(
            high_quality_icon(
                resource_path("assets/icons/configurations.png"), 20, 20
            )
        )
        self.view_info_btn.clicked.connect(lambda: self.show_metadata_panel())
        self.header.addWidget(self.view_info_btn)
        
        self.header.addSeparator()
        
        self.header_track_info = QLabel("No track loaded")
        self.header_track_info.setFont(QFont("Segoe UI", 10))
        self.header_track_info.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.header.addWidget(self.header_track_info)
        
        self.header_time_label = QLabel("--:-- / --:--")
        self.header_time_label.setFont(QFont("Segoe UI", 10))
        self.header.addWidget(self.header_time_label)
        
        # ---- MAIN CONTENT ----
        content_splitter = QSplitter(Qt.Orientation.Horizontal)
        content_splitter.setHandleWidth(1)
        
        # LEFT PANEL - Playlist
        left_panel = QFrame()
        left_panel.setObjectName("leftPanel")
        left_panel.setMinimumWidth(200)
        left_panel.setMaximumWidth(350)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)
        
        playlist_header = QFrame()
        playlist_header.setObjectName("playlistHeader")
        playlist_header.setMaximumHeight(40)
        ph_layout = QHBoxLayout(playlist_header)
        ph_layout.setContentsMargins(12, 8, 12, 8)
        
        pl_title = QLabel("Playlist")
        pl_title.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        ph_layout.addWidget(pl_title)
        ph_layout.addStretch()
        
        add_btn = QPushButton()
        add_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        add_btn.setIconSize(QSize(16, 16))
        add_btn.setFixedSize(28, 28)
        add_btn.clicked.connect(self.open_file)
        ph_layout.addWidget(add_btn)
        
        left_layout.addWidget(playlist_header)
        
        self.playlist_widget = QListWidget()
        self.playlist_widget.setObjectName("playlistWidget")
        self.playlist_widget.itemDoubleClicked.connect(self.playlist_item_clicked)
        left_layout.addWidget(self.playlist_widget)
        
        content_splitter.addWidget(left_panel)
        
        # RIGHT PANEL - Stacked (Lyrics / Metadata)
        right_panel = QFrame()
        right_panel.setObjectName("rightPanel")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        
        # Song info bar
        song_info = QFrame()
        song_info.setObjectName("songInfo")
        song_info.setMaximumHeight(80)
        song_info.setMinimumHeight(80)
        si_layout = QHBoxLayout(song_info)
        si_layout.setContentsMargins(20, 10, 20, 10)
        si_layout.setSpacing(15)
        
        self.cover_label = QLabel()
        self.cover_label.setFixedSize(56, 56)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        song_details = QVBoxLayout()
        song_details.setSpacing(2)
        
        self.song_title_label = QLabel("No track selected")
        self.song_title_label.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        
        self.song_artist_label = QLabel("")
        self.song_artist_label.setFont(QFont("Segoe UI", 10))
        
        song_details.addWidget(self.song_title_label)
        song_details.addWidget(self.song_artist_label)
        
        si_layout.addWidget(self.cover_label)
        si_layout.addLayout(song_details)
        si_layout.addStretch()
        
        right_layout.addWidget(song_info)
        
        # Stacked content
        self.content_stack = QStackedWidget()
        
        # Page 0: Lyrics
        lyrics_page = QWidget()
        lyrics_page.setObjectName("lyricsPage")
        lyrics_page_layout = QVBoxLayout(lyrics_page)
        lyrics_page_layout.setContentsMargins(0, 0, 0, 0)
        
        lyrics_scroll = QScrollArea()
        lyrics_scroll.setObjectName("lyricsScroll")
        lyrics_scroll.setWidgetResizable(True)
        lyrics_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        lyrics_content = QWidget()
        lyrics_content.setObjectName("lyricsContent")
        lc_layout = QVBoxLayout(lyrics_content)
        lc_layout.setContentsMargins(40, 20, 40, 20)
        lc_layout.setSpacing(10)
        lc_layout.addStretch()
        
        self.prev_lyric_label = QLabel("")
        self.prev_lyric_label.setFont(QFont("Segoe UI", 11))
        self.prev_lyric_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prev_lyric_label.setWordWrap(True)
        self.prev_lyric_label.setMaximumHeight(25)
        lc_layout.addWidget(self.prev_lyric_label)
        
        self.current_lyric_label = QLabel("Open an audio file to begin")
        self.current_lyric_label.setFont(QFont("Segoe UI", 24, QFont.Weight.Bold))
        self.current_lyric_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.current_lyric_label.setWordWrap(True)
        self.current_lyric_label.setMinimumHeight(80)
        lc_layout.addWidget(self.current_lyric_label)
        
        self.next_lyric_label = QLabel("")
        self.next_lyric_label.setFont(QFont("Segoe UI", 11))
        self.next_lyric_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.next_lyric_label.setWordWrap(True)
        self.next_lyric_label.setMaximumHeight(25)
        lc_layout.addWidget(self.next_lyric_label)
        
        lc_layout.addStretch()
        lyrics_scroll.setWidget(lyrics_content)
        lyrics_page_layout.addWidget(lyrics_scroll)
        
        self.content_stack.addWidget(lyrics_page)
        
        # Page 1: Metadata
        self.metadata_page = QWidget()
        self.metadata_page.setObjectName("metadataPage")
        self.setup_metadata_page()
        self.content_stack.addWidget(self.metadata_page)
        
        right_layout.addWidget(self.content_stack)
        
        # Progress bar
        progress_frame = QFrame()
        progress_frame.setObjectName("progressFrame")
        progress_frame.setMaximumHeight(50)
        prog_layout = QHBoxLayout(progress_frame)
        prog_layout.setContentsMargins(20, 5, 20, 5)
        
        self.current_time_label = QLabel("00:00")
        self.current_time_label.setFont(QFont("Segoe UI", 9))
        self.current_time_label.setFixedWidth(42)
        
        self.progress_slider = QSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setRange(0, 1000)
        self.progress_slider.sliderMoved.connect(self.seek_position)
        
        self.total_time_label = QLabel("00:00")
        self.total_time_label.setFont(QFont("Segoe UI", 9))
        self.total_time_label.setFixedWidth(42)
        
        prog_layout.addWidget(self.current_time_label)
        prog_layout.addWidget(self.progress_slider)
        prog_layout.addWidget(self.total_time_label)
        
        right_layout.addWidget(progress_frame)
        
        content_splitter.addWidget(right_panel)
        content_splitter.setSizes([250, 750])
        
        main_layout.addWidget(content_splitter)
    
    def setup_metadata_page(self):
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
        
        self.meta_cover_preview = QLabel()
        self.meta_cover_preview.setObjectName("metaCover")
        self.meta_cover_preview.setFixedSize(120, 120)
        self.meta_cover_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.meta_cover_preview.setText("No Cover")
        
        cover_btns = QVBoxLayout()
        cover_btns.setSpacing(5)
        
        load_img_btn = QPushButton("Load...")
        load_img_btn.clicked.connect(self.metadata_load_cover)
        cover_btns.addWidget(load_img_btn)
        
        remove_img_btn = QPushButton("Remove")
        remove_img_btn.clicked.connect(self.metadata_remove_cover)
        cover_btns.addWidget(remove_img_btn)
        
        cover_btns.addStretch()
        
        cover_layout.addWidget(self.meta_cover_preview)
        cover_layout.addLayout(cover_btns)
        cover_layout.addStretch()
        form.addLayout(cover_layout, r, 1)
        r += 1
        
        save_meta_btn = QPushButton("Save Metadata")
        save_meta_btn.setObjectName("saveMetaBtn")
        save_meta_btn.clicked.connect(self.save_metadata)
        save_meta_btn.setMinimumHeight(35)
        form.addWidget(save_meta_btn, r, 0, 1, 2)
        
        scroll.setWidget(content)
        layout.addWidget(scroll)
    
    def setup_menubar(self):
        menubar = self.menuBar()
        
        media_menu = menubar.addMenu("Media")
        open_action = QAction(
            high_quality_icon(resource_path("assets/icons/file.png"), 20, 20),
            "Open File...",
            media_menu,
        )
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.open_file)
        media_menu.addAction(open_action)
        media_menu.addSeparator()
        quit_action = QAction(
            high_quality_icon(resource_path("assets/icons/exit.png"), 20, 20),
            "Quit",
            media_menu,
        )
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        media_menu.addAction(quit_action)
        
        playback_menu = menubar.addMenu("Playback")
        play_action = QAction(
            high_quality_icon(resource_path("assets/icons/play.png"), 20, 20),
            "Play/Pause",
            playback_menu,
        )
        play_action.setShortcut("Space")
        play_action.triggered.connect(self.toggle_playback)
        playback_menu.addAction(play_action)
        stop_action = QAction(
            high_quality_icon(resource_path("assets/icons/stop.png"), 20, 20),
            "Stop",
            playback_menu,
        )
        stop_action.triggered.connect(self.stop_playback)
        playback_menu.addAction(stop_action)
        
        view_menu = menubar.addMenu("View")
        self.theme_action = QAction(
            high_quality_icon(resource_path("assets/icons/theme.png"), 20, 20),
            "Switch to Light Mode",
            view_menu,
        )
        self.theme_action.setShortcut("Ctrl+T")
        self.theme_action.triggered.connect(self.toggle_theme)
        view_menu.addAction(self.theme_action)
        view_menu.addSeparator()
        font_menu = view_menu.addMenu("Lyrics Font Size")
        for size in ["18", "20", "22", "24", "28", "32", "36"]:
            size_action = QAction(f"{size} pt", font_menu)
            size_action.triggered.connect(lambda checked, s=size: self.change_font_size(int(s)))
            font_menu.addAction(size_action)
        
        help_menu = menubar.addMenu("Help")
        about_action = QAction(
            high_quality_icon(resource_path("assets/icons/about.png"), 20, 20),
            "About",
            help_menu,
        )
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)
    
    def setup_statusbar(self):
        self.statusbar = QStatusBar()
        self.setStatusBar(self.statusbar)
        self.statusbar.showMessage("Welcome to Lyrics Player")
    
    def apply_theme(self):
        if self.dark_mode:
            bg = "#1a1a1a"
            surface = "#252525"
            surface2 = "#2d2d2d"
            text = "#e0e0e0"
            text_secondary = "#999999"
            accent = "#f0f0f0"
            accent_text = "#222222"
            border = "#333333"
            hover = "#353535"
            header_bg = "#1e1e1e"
            sidebar_bg = "#1a1a1a"
            scroll_bg = "#1a1a1a"
            input_bg = "#2d2d2d"
        else:
            bg = "#f0f0f0"
            surface = "#ffffff"
            surface2 = "#e8e8e8"
            text = "#333333"
            text_secondary = "#777777"
            accent = "#3f3f3f"
            accent_text = "#ffffff"
            border = "#d0d0d0"
            hover = "#e0e0e0"
            header_bg = "#f5f5f5"
            sidebar_bg = "#ebebeb"
            scroll_bg = "#f0f0f0"
            input_bg = "#ffffff"
        
        self.setStyleSheet(f"""
            QMainWindow {{ background-color: {bg}; }}
            #centralWidget {{ background-color: {bg}; }}
            #headerToolbar {{ background-color: {header_bg}; border-bottom: 1px solid {border}; padding: 3px 8px; spacing: 6px; }}
            QToolButton {{ color: {text_secondary}; padding: 4px 10px; border-radius: 4px; font-size: 11px; border: none; }}
            QToolButton:hover {{ background-color: {hover}; color: {text}; }}
            QToolButton::menu-indicator {{ image: none; }}
            #leftPanel {{ background-color: {sidebar_bg}; border-right: 1px solid {border}; }}
            #playlistHeader {{ background-color: {surface}; border-bottom: 1px solid {border}; }}
            #playlistWidget {{ background-color: {sidebar_bg}; color: {text}; border: none; outline: none; }}
            #playlistWidget::item {{ padding: 10px 12px; border-bottom: 1px solid {border}; }}
            #playlistWidget::item:selected {{ background-color: {accent}; color: {accent_text}; }}
            #playlistWidget::item:hover {{ background-color: {hover}; }}
            #rightPanel {{ background-color: {bg}; }}
            #songInfo {{ background-color: {surface}; border-bottom: 1px solid {border}; }}
            #lyricsScroll {{ background-color: {scroll_bg}; border: none; }}
            #lyricsContent {{ background-color: {scroll_bg}; }}
            #lyricsPage {{ background-color: {scroll_bg}; }}
            #metadataPage {{ background-color: {scroll_bg}; }}
            #metaScroll {{ background-color: {scroll_bg}; border: none; }}
            #metaContent {{ background-color: {scroll_bg}; }}
            #progressFrame {{ background-color: {surface}; border-top: 1px solid {border}; }}
            QLabel {{ color: {text}; background: transparent; }}
            QLineEdit, QTextEdit, #metaComment {{ background-color: {input_bg}; color: {text}; border: 1px solid {border}; border-radius: 4px; padding: 6px 10px; font-size: 12px; }}
            QLineEdit:focus, QTextEdit:focus {{ border-color: {accent}; }}
            QPushButton {{ background-color: {hover}; color: {text}; border: none; border-radius: 4px; padding: 8px 16px; }}
            QPushButton:hover {{ background-color: {accent}; color: {accent_text}; }}
            #saveMetaBtn {{ background-color: {accent}; color: {accent_text}; font-weight: bold; }}
            #metaCover {{ background-color: {input_bg}; border: 2px dashed {border}; border-radius: 8px; color: {text_secondary}; font-size: 12px; }}
            QSlider::groove:horizontal {{ height: 3px; background: {border}; border-radius: 1px; }}
            QSlider::handle:horizontal {{ background: {accent}; width: 10px; margin: -4px 0; border-radius: 5px; }}
            QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 1px; }}
            QStatusBar {{ background-color: {header_bg}; color: {text_secondary}; border-top: 1px solid {border}; font-size: 11px; }}
            QMenuBar {{ background-color: {header_bg}; color: {text}; border-bottom: 1px solid {border}; padding: 2px; }}
            QMenuBar::item:selected {{ background-color: {hover}; border-radius: 3px; }}
            QMenu {{ background-color: {surface}; color: {text}; border: 1px solid {border}; border-radius: 6px; padding: 4px; }}
            QMenu::item {{ padding: 6px 30px 6px 12px; border-radius: 3px; }}
            QMenu::item:selected {{ background-color: {accent}; color: {accent_text}; }}
            QMenu::separator {{ height: 1px; background: {border}; margin: 3px 8px; }}
            QScrollBar:vertical {{ background: {scroll_bg}; width: 8px; }}
            QScrollBar::handle:vertical {{ background: {border}; border-radius: 4px; min-height: 30px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
            QSplitter::handle {{ background-color: {border}; }}
            QScrollArea {{ border: none; background: transparent; }}
        """)
        
        self.cover_label.setStyleSheet(f"background-color: {surface2}; border-radius: 4px; color: {text_secondary}; font-size: 11px;")
        
        if hasattr(self, 'theme_action'):
            self.theme_action.setText("Switch to Light Mode" if self.dark_mode else "Switch to Dark Mode")
    
    def toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self.apply_theme()
    
    def toggle_repeat(self):
        self.repeat_mode = (self.repeat_mode + 1) % 3
        if self.repeat_mode == 0:
            self.repeat_btn.setText("R")
            self.repeat_btn.setToolTip("Repeat: Off")
        elif self.repeat_mode == 1:
            self.repeat_btn.setText("R1")
            self.repeat_btn.setToolTip("Repeat: One")
        else:
            self.repeat_btn.setText("RA")
            self.repeat_btn.setToolTip("Repeat: All")
    
    def toggle_shuffle(self):
        self.shuffle_mode = not self.shuffle_mode
        self.shuffle_btn.setText("S" if not self.shuffle_mode else "SH")
        self.shuffle_btn.setToolTip(f"Shuffle: {'On' if self.shuffle_mode else 'Off'}")
    
    def show_metadata_panel(self):
        if not self.audio.file_path:
            QMessageBox.warning(self, "Warning", "Please load an audio file first.")
            return
        self.load_metadata_into_form()
        self.content_stack.setCurrentIndex(1)
    
    def load_metadata_into_form(self):
        if not self.audio.file_path:
            return
        
        try:
            ext = os.path.splitext(self.audio.file_path)[1].lower()
            
            if ext == '.mp3':
                audio = MP3(self.audio.file_path, ID3=ID3)
                if audio.tags:
                    tags = audio.tags
                    self.meta_title.setText(str(tags.get('TIT2', '')))
                    self.meta_artist.setText(str(tags.get('TPE1', '')))
                    self.meta_album.setText(str(tags.get('TALB', '')))
                    self.meta_year.setText(str(tags.get('TDRC', '')))
                    self.meta_genre.setText(str(tags.get('TCON', '')))
                    self.meta_track.setText(str(tags.get('TRCK', '')))
                    self.original_cover = None
                    for tag in tags.values():
                        if hasattr(tag, 'data'):
                            self.original_cover = tag.data
                            self._show_meta_cover(tag.data)
                            break
                    
            elif ext == '.flac':
                audio = FLAC(self.audio.file_path)
                self.meta_title.setText(audio.get('title', [''])[0])
                self.meta_artist.setText(audio.get('artist', [''])[0])
                self.meta_album.setText(audio.get('album', [''])[0])
                self.meta_year.setText(audio.get('date', [''])[0])
                self.meta_genre.setText(audio.get('genre', [''])[0])
                self.meta_track.setText(audio.get('tracknumber', [''])[0])
                self.original_cover = None
                if audio.pictures:
                    self.original_cover = audio.pictures[0].data
                    self._show_meta_cover(audio.pictures[0].data)
                    
            elif ext == '.m4a':
                audio = MP4(self.audio.file_path)
                if audio.tags:
                    self.meta_title.setText(audio.tags.get('\xa9nam', [''])[0])
                    self.meta_artist.setText(audio.tags.get('\xa9ART', [''])[0])
                    self.meta_album.setText(audio.tags.get('\xa9alb', [''])[0])
                    self.meta_year.setText(audio.tags.get('\xa9day', [''])[0])
                    self.meta_genre.setText(audio.tags.get('\xa9gen', [''])[0])
                    trck = audio.tags.get('trkn', [(0, 0)])[0]
                    self.meta_track.setText(str(trck[0]) if trck[0] else '')
                    self.original_cover = None
                    if 'covr' in audio.tags:
                        self.original_cover = audio.tags['covr'][0]
                        self._show_meta_cover(audio.tags['covr'][0])
            
        except Exception as e:
            print(f"Error loading metadata: {e}")
    
    def _show_meta_cover(self, data):
        try:
            pixmap = QPixmap()
            pixmap.loadFromData(data)
            scaled = pixmap.scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.meta_cover_preview.setPixmap(scaled)
        except:
            self.meta_cover_preview.setText("Invalid")
    
    def metadata_load_cover(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Image", "", "Images (*.png *.jpg *.jpeg)")
        if path:
            with open(path, 'rb') as f:
                self.new_cover_data = f.read()
            pixmap = QPixmap(path)
            scaled = pixmap.scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.meta_cover_preview.setPixmap(scaled)
    
    def metadata_remove_cover(self):
        self.new_cover_data = None
        self.original_cover = None
        self.meta_cover_preview.setPixmap(QPixmap())
        self.meta_cover_preview.setText("No Cover")
    
    def save_metadata(self):
        if not self.audio.file_path:
            return
        
        try:
            ext = os.path.splitext(self.audio.file_path)[1].lower()
            
            if ext == '.mp3':
                self._save_mp3_metadata()
            elif ext == '.flac':
                self._save_flac_metadata()
            elif ext == '.m4a':
                self._save_m4a_metadata()
            
            QMessageBox.information(self, "Success", "Metadata saved!")
            self.load_audio(self.audio.file_path)
            self.content_stack.setCurrentIndex(0)
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Save failed: {str(e)}")
    
    def _save_mp3_metadata(self):
        audio = MP3(self.audio.file_path, ID3=ID3)
        if not audio.tags:
            audio.tags = ID3()
        
        tags = audio.tags
        tags.delall('TIT2'); tags.add(TIT2(encoding=3, text=self.meta_title.text()))
        tags.delall('TPE1'); tags.add(TPE1(encoding=3, text=self.meta_artist.text()))
        tags.delall('TALB'); tags.add(TALB(encoding=3, text=self.meta_album.text()))
        if self.meta_year.text(): tags.delall('TDRC'); tags.add(TDRC(encoding=3, text=self.meta_year.text()))
        if self.meta_genre.text(): tags.delall('TCON'); tags.add(TCON(encoding=3, text=self.meta_genre.text()))
        if self.meta_track.text(): tags.delall('TRCK'); tags.add(TRCK(encoding=3, text=self.meta_track.text()))
        if self.meta_comment.toPlainText(): tags.delall('COMM'); tags.add(COMM(encoding=3, text=self.meta_comment.toPlainText()))
        
        cover = self.new_cover_data if self.new_cover_data else self.original_cover
        tags.delall('APIC')
        if cover:
            from mutagen.id3 import APIC
            tags.add(APIC(encoding=3, mime='image/jpeg', type=3, desc='Cover', data=cover))
        
        audio.save()
    
    def _save_flac_metadata(self):
        audio = FLAC(self.audio.file_path)
        audio['title'] = self.meta_title.text()
        audio['artist'] = self.meta_artist.text()
        audio['album'] = self.meta_album.text()
        audio['date'] = self.meta_year.text()
        audio['genre'] = self.meta_genre.text()
        audio['tracknumber'] = self.meta_track.text()
        
        cover = self.new_cover_data if self.new_cover_data else self.original_cover
        audio.clear_pictures()
        if cover:
            from mutagen.flac import Picture
            pic = Picture()
            pic.type = 3; pic.mime = 'image/jpeg'; pic.data = cover
            audio.add_picture(pic)
        
        audio.save()
    
    def _save_m4a_metadata(self):
        audio = MP4(self.audio.file_path)
        if not audio.tags:
            from mutagen.mp4 import MP4Tags
            audio.tags = MP4Tags()
        
        audio.tags['\xa9nam'] = self.meta_title.text()
        audio.tags['\xa9ART'] = self.meta_artist.text()
        audio.tags['\xa9alb'] = self.meta_album.text()
        audio.tags['\xa9day'] = self.meta_year.text()
        audio.tags['\xa9gen'] = self.meta_genre.text()
        if self.meta_track.text():
            audio.tags['trkn'] = [(int(self.meta_track.text()), 0)]
        
        cover = self.new_cover_data if self.new_cover_data else self.original_cover
        if cover:
            from mutagen.mp4 import MP4Cover
            audio.tags['covr'] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
        
        audio.save()
    
    def open_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open Audio File", "",
            "Audio Files (*.mp3 *.wav *.ogg *.flac *.m4a);;All Files (*)"
        )
        if file_path:
            self.add_to_playlist(file_path)
            if self.current_track_index < 0:
                self.load_audio(file_path)
    
    def add_to_playlist(self, file_path):
        file_name = os.path.basename(file_path)
        item = QListWidgetItem(file_name)
        item.setData(Qt.ItemDataRole.UserRole, file_path)
        self.playlist_widget.addItem(item)
        self.playlist.append(file_path)
    
    def playlist_item_clicked(self, item):
        file_path = item.data(Qt.ItemDataRole.UserRole)
        self.load_audio(file_path)
    
    def load_audio(self, file_path):
        self.timer.stop()
        self.audio.stop()
        
        if not self.audio.load(file_path):
            QMessageBox.critical(self, "Error", "Could not load audio file.")
            return
        
        file_name = os.path.basename(file_path)
        artist, title = self.lyrics_engine.guess_artist_title(file_path)
        
        self.song_title_label.setText(title or file_name)
        self.song_artist_label.setText(artist or "")
        self.header_track_info.setText(f"{artist} - {title}" if artist else file_name)
        self.setWindowTitle(f"Lyrics Player - {file_name}")
        
        dm, ds = divmod(int(self.audio.duration), 60)
        self.total_time_label.setText(f"{dm:02d}:{ds:02d}")
        
        self.load_cover_art(file_path)
        self.new_cover_data = None
        
        lrc_path = self.lyrics_engine.find_lrc(file_path)
        if lrc_path:
            self.lyrics_engine.load(lrc_path)
            self.statusbar.showMessage(f"Loaded lyrics: {os.path.basename(lrc_path)}")
        else:
            base = os.path.splitext(file_path)[0]
            if artist and title:
                self.statusbar.showMessage(f"Searching lyrics for: {artist} - {title}")
                if self.lyrics_engine.fetch_synced_lrc(artist, title, base):
                    self.statusbar.showMessage("Synced lyrics downloaded!")
                else:
                    self.current_lyric_label.setText("No lyrics found")
            else:
                self.current_lyric_label.setText("No lyrics found")
        
        self.audio.play()
        self.timer.start()
        self.header_play_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPause))
        self.content_stack.setCurrentIndex(0)
    
    def load_cover_art(self, file_path):
        try:
            ext = os.path.splitext(file_path)[1].lower()
            cover_data = None
            
            if ext == '.mp3':
                try:
                    audio = MP3(file_path, ID3=ID3)
                    if audio.tags:
                        for tag in audio.tags.values():
                            if hasattr(tag, 'data'):
                                cover_data = tag.data
                                break
                except: pass
            elif ext == '.flac':
                try:
                    audio = FLAC(file_path)
                    if audio.pictures:
                        cover_data = audio.pictures[0].data
                except: pass
            elif ext == '.m4a':
                try:
                    audio = MP4(file_path)
                    if audio.tags and 'covr' in audio.tags:
                        cover_data = audio.tags['covr'][0]
                except: pass
            
            if cover_data:
                pixmap = QPixmap()
                pixmap.loadFromData(cover_data)
                scaled = pixmap.scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                self.cover_label.setPixmap(scaled)
                return
            
            title = self.song_title_label.text()
            self.cover_label.setText(title[0:2].upper() if title else "CD")
        except:
            self.cover_label.setText("CD")
    
    def toggle_playback(self):
        if not self.audio.file_path:
            self.open_file()
            return
        if self.audio.is_playing:
            self.audio.pause()
            self.timer.stop()
            self.header_play_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        else:
            self.audio.resume()
            self.timer.start()
            self.header_play_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPause))
    
    def stop_playback(self):
        self.timer.stop()
        self.audio.stop()
        self.header_play_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        self.progress_slider.setValue(0)
        self.current_time_label.setText("00:00")
        self.prev_lyric_label.setText("")
        self.next_lyric_label.setText("")
    
    def skip_time(self, seconds):
        if self.audio.file_path:
            new_pos = self.audio.get_position() + seconds
            self.audio.seek(new_pos)
            if not self.timer.isActive():
                self.timer.start()
                self.header_play_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPause))
    
    def seek_position(self, value):
        if self.audio.file_path and self.audio.duration > 0:
            self.audio.seek((value / 1000) * self.audio.duration)
    
    def change_volume(self, value):
        self.audio.set_volume(value / 100)
        if value == 0:
            self.header_volume_btn.setIcon(
                high_quality_icon(
                    resource_path("assets/icons/audio-volume-muted.png"), 20, 20
                )
            )
        elif value < 30:
            self.header_volume_btn.setIcon(
                high_quality_icon(
                    resource_path("assets/icons/audio-volume-low.png"), 20, 20
                )
            )
        elif value < 70:
            self.header_volume_btn.setIcon(
                high_quality_icon(
                    resource_path("assets/icons/audio-volume-medium.png"), 20, 20
                )
            )
        else:
            self.header_volume_btn.setIcon(
                high_quality_icon(
                    resource_path("assets/icons/audio-volume-high.png"), 20, 20
                )
            )
    
    def change_font_size(self, size):
        font = QFont("Segoe UI", size, QFont.Weight.Bold)
        self.current_lyric_label.setFont(font)
    
    def show_about(self):
        from core.utils import get_app_version

        QMessageBox.about(
            self,
            "About",
            f"Nyimbo v{get_app_version()}\n\nDesktop lyrics player.",
        )
    
    def update_playback(self):
        if not self.audio.is_playing:
            return
        
        pos = self.audio.get_position()
        pos_ms = pos * 1000
        
        m, s = divmod(int(pos), 60)
        dm, ds = divmod(int(self.audio.duration), 60)
        self.current_time_label.setText(f"{m:02d}:{s:02d}")
        self.header_time_label.setText(f"{m:02d}:{s:02d} / {dm:02d}:{ds:02d}")
        
        if self.audio.duration > 0:
            self.progress_slider.setValue(int((pos / self.audio.duration) * 1000))
        
        if self.lyrics_engine.has_lyrics():
            current, idx = self.lyrics_engine.get_current_lyric(pos_ms)
            if current and idx >= 0:
                self.current_lyric_label.setText(current)
                self.prev_lyric_label.setText(self.lyrics_engine.get_previous(idx) or "")
                self.next_lyric_label.setText(self.lyrics_engine.get_next(idx) or "")
    
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.accept()
    
    def dropEvent(self, event: QDropEvent):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(('.mp3', '.wav', '.ogg', '.flac', '.m4a')):
                self.add_to_playlist(path)
                if self.current_track_index < 0:
                    self.load_audio(path)
                break
    
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self.toggle_playback()
        elif event.key() == Qt.Key.Key_Left:
            self.skip_time(-10)
        elif event.key() == Qt.Key.Key_Right:
            self.skip_time(10)
        else:
            super().keyPressEvent(event)
    
    def closeEvent(self, event):
        self.timer.stop()
        self.audio.cleanup()
        event.accept()
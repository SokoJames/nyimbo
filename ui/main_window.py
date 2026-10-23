import os
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QSplitter,
    QFileDialog, QMenuBar, QMenu, QStatusBar,
    QMessageBox
)
from PyQt6.QtCore import Qt, QTimer, QSettings
from PyQt6.QtGui import QAction, QFont, QIcon, QPixmap

from mutagen.mp3 import MP3
from mutagen.id3 import ID3, TIT2, TPE1, TALB, TDRC, TCON, TRCK, COMM, APIC
from mutagen.flac import FLAC, Picture
from mutagen.mp4 import MP4
from mutagen.mp4 import MP4Cover

from core.audio_engine import AudioEngine
from core.video_engine import VideoEngine
from core.lyrics_engine import LyricsEngine
from core.lyrics_worker import LyricsFetchWorker
from core.utils import resource_path
from config.themes import get_theme
from ui.header_toolbar import HeaderToolbar
from ui.playlist_panel import PlaylistPanel
from ui.dashboard_panel import DashboardPanel
from ui.video_widget import VideoWidget
from ui.about_dialog import AboutPage
from ui.metadata_prompt import MetadataPrompt
from ui.floating_lyrics import FloatingLyrics
from ui.equalizer_panel import EqualizerPanel
from core.video_recorder import VideoRecorder
from core.equalizer import EQ_PRESETS


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        
        self.audio = AudioEngine()
        self.video_engine = VideoEngine()
        self.lyrics_engine = LyricsEngine()
        self.dark_mode = False
        self.original_cover = None
        self.new_cover_data = None
        self.current_cover_data = None
        self.repeat_mode = 0
        self.shuffle_mode = False
        self._floating_lyrics_enabled = False
        self.seek_pending = None
        self._lyrics_worker = None
        self._lyrics_pending_fetch = None
        self._song_finish_guard = False
        self._shuffle_bag = []
        self._is_video_mode = False
        self._audio_loaded = False
        self._current_media_path = None
        self._sync_offset = 0.0  # Fine-tuning offset for A/V sync
        self._video_started = False
        self._audio_started = False
        
        self.settings = QSettings("Nyimbo", "Nyimbo")
        self.floating_lyrics = FloatingLyrics(self)
        self.about_page = AboutPage(self)
        
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_playback)
        self.timer.setInterval(30)  # Faster timer for better sync
        
        self.header = HeaderToolbar(self)
        self.playlist_panel = PlaylistPanel(self)
        self.dashboard = DashboardPanel(self)
        self.equalizer_panel = EqualizerPanel(self)
        self.video_widget = VideoWidget()
        
        self.setup_ui()
        self.setup_menubar()
        self.setup_statusbar()
        
        # Connect video engine signals
        self.video_engine.frame_ready.connect(self.video_widget.set_frame)
        self.video_engine.video_finished.connect(self._on_video_finished)
        self.video_engine.position_changed.connect(self._on_video_position_changed)
        self.video_engine.audio_extracted.connect(self._on_audio_extracted)
        
        self.setAcceptDrops(True)
        self._restore_session()
        self.apply_theme()

        self.video_recorder = VideoRecorder(self)
    
    def setup_ui(self):
        self.setWindowTitle("Nyimbo")
        self.setMinimumSize(1000, 600)
        self.resize(1100, 650)
        
        central = QWidget()
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        self.addToolBar(self.header.get_toolbar())
        
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        splitter.addWidget(self.playlist_panel.get_frame())
        splitter.addWidget(self.dashboard.get_frame())
        splitter.setSizes([250, 750])
        
        main_layout.addWidget(splitter)
        
        self.content_stack = self.dashboard.get_stack()
        self.content_stack.insertWidget(1, self.video_widget)
        self.content_stack.addWidget(self.about_page)
        self.content_stack.addWidget(self.equalizer_panel.get_page())
        self._wire_equalizer()
    
    def setup_menubar(self):
        menubar = self.menuBar()
        
        media_menu = menubar.addMenu("Media")
        
        open_action = QAction(QIcon(resource_path("assets/icons/file.png")), "Open File...", media_menu)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.open_file)
        media_menu.addAction(open_action)
        
        open_folder_action = QAction(QIcon(resource_path("assets/icons/folder-music.png")), "Open Folder...", media_menu)
        open_folder_action.setShortcut("Ctrl+Shift+O")
        open_folder_action.triggered.connect(self.open_folder)
        media_menu.addAction(open_folder_action)
        
        media_menu.addSeparator()
        
        open_video_action = QAction(QIcon(resource_path("assets/icons/video.png")), "Open Video...", media_menu)
        open_video_action.setShortcut("Ctrl+V")
        open_video_action.triggered.connect(self.open_video_file)
        media_menu.addAction(open_video_action)
        
        media_menu.addSeparator()
        
        open_lrc_action = QAction(QIcon(resource_path("assets/icons/lyrics.png")), "Import Lyrics...", media_menu)
        open_lrc_action.setShortcut("Ctrl+L")
        open_lrc_action.triggered.connect(self.open_lrc_file)
        media_menu.addAction(open_lrc_action)
        
        media_menu.addSeparator()
        
        quit_action = QAction(QIcon(resource_path("assets/icons/exit.png")), "Quit", media_menu)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        media_menu.addAction(quit_action)
        
        playback_menu = menubar.addMenu("Playback")
        
        play_action = QAction(QIcon(resource_path("assets/icons/play.png")), "Play/Pause", playback_menu)
        play_action.setShortcut("Space")
        play_action.triggered.connect(self.toggle_playback)
        playback_menu.addAction(play_action)
        
        stop_action = QAction(QIcon(resource_path("assets/icons/stop.png")), "Stop", playback_menu)
        stop_action.triggered.connect(self.stop_playback)
        playback_menu.addAction(stop_action)
        
        playback_menu.addSeparator()
        
        prev_song_action = QAction(QIcon(resource_path("assets/icons/media-skip-backward-6.png")), "Previous Song", playback_menu)
        prev_song_action.setShortcut("P")
        prev_song_action.triggered.connect(self.prev_song)
        playback_menu.addAction(prev_song_action)

        next_song_action = QAction(QIcon(resource_path("assets/icons/media-skip-forward-6.png")), "Next Song", playback_menu)
        next_song_action.setShortcut("N")
        next_song_action.triggered.connect(self.next_song)
        playback_menu.addAction(next_song_action)
        
        view_menu = menubar.addMenu("View")
        
        self.theme_action = QAction(QIcon(resource_path("assets/icons/theme.png")), "Switch to Light Mode", view_menu)
        self.theme_action.setShortcut("Ctrl+T")
        self.theme_action.triggered.connect(self.toggle_theme)
        view_menu.addAction(self.theme_action)
        
        view_menu.addSeparator()
        
        float_action = QAction("Floating Lyrics", view_menu)
        float_action.setShortcut("Ctrl+F")
        float_action.setCheckable(True)
        float_action.setToolTip("Show lyrics in a floating overlay on top of other windows")
        float_action.triggered.connect(self.toggle_floating_lyrics)
        view_menu.addAction(float_action)
        self.float_action = float_action
        
        help_menu = menubar.addMenu("Help")
        
        about_action = QAction(QIcon(resource_path("assets/icons/about.png")), "About", help_menu)
        about_action.triggered.connect(self.show_about_page)
        help_menu.addAction(about_action)
    
    def setup_statusbar(self):
        self.statusbar = QStatusBar()
        self.setStatusBar(self.statusbar)
        self.statusbar.showMessage("Welcome to Nyimbo")
    
    def show_about_page(self):
        self.about_page.apply_theme()
        self.content_stack.setCurrentIndex(3)
    
    def toggle_floating_lyrics(self, checked=False):
        self._floating_lyrics_enabled = checked
        self._sync_floating_lyrics_visibility()

    def _sync_floating_lyrics_visibility(self):
        """Show or hide the floating lyrics widget based on the user's
        menu toggle. The widget is a top-level window that stays on top
        of everything regardless of whether the main window is minimized,
        matching the normal meaning of a 'floating overlay'."""
        enabled = getattr(self, "_floating_lyrics_enabled", False)
        print(f"[floating-lyrics-debug] enabled={enabled} "
              f"mainWindowVisible={self.isVisible()} "
              f"mainWindowMinimized={self.isMinimized()} "
              f"floatVisible={self.floating_lyrics.isVisible()} "
              f"floatMinimized={self.floating_lyrics.isMinimized()}", flush=True)
        if enabled:
            # Show as a real top-level overlay. Bring it forward and clear
            # any stale minimized state the WM might have applied.
            self.floating_lyrics.show()
            self.floating_lyrics.setWindowState(
                (self.floating_lyrics.windowState()
                 & ~Qt.WindowState.WindowMinimized)
                | Qt.WindowState.WindowActive
            )
            self.floating_lyrics.raise_()
        else:
            self.floating_lyrics.hide()

    def changeEvent(self, event):
        if event.type() == event.Type.WindowStateChange:
            self._sync_floating_lyrics_visibility()
        super().changeEvent(event)

    def hideEvent(self, event):
        # Fallback trigger: on some WMs minimizing under XWayland fires a
        # hide/unmap without ever flipping WindowStateChange the way Qt
        # expects, so we also re-check visibility here.
        self._sync_floating_lyrics_visibility()
        super().hideEvent(event)

    def showEvent(self, event):
        self._sync_floating_lyrics_visibility()
        super().showEvent(event)
    
    def apply_theme(self):
        theme_name = "Dark" if self.dark_mode else "Light"
        t = get_theme(theme_name)
        
        bg = t["bg"]
        surface = t["surface"]
        surface2 = t["surface2"]
        text = t["text"]
        text_secondary = t["text_secondary"]
        accent = t["accent"]
        border = t["border"]
        hover = t["hover"]
        header_bg = t["header_bg"]
        sidebar_bg = t["sidebar_bg"]
        scroll_bg = t["scroll_bg"]
        input_bg = t["input_bg"]
        
        self.setStyleSheet(f"""
            QMainWindow {{ background-color: {bg}; }}
            #centralWidget {{ background-color: {bg}; }}
            #headerToolbar {{ background-color: {header_bg}; border-bottom: 1px solid {border}; padding: 3px 8px; spacing: 6px; }}
            QToolButton {{ color: {text_secondary}; padding: 4px 10px; border-radius: 4px; font-size: 11px; border: none; }}
            QToolButton:hover {{ background-color: {hover}; color: {text}; }}
            QToolButton::menu-indicator {{ image: none; }}
            #leftPanel {{ background-color: {sidebar_bg}; border-right: 1px solid {border}; }}
            #playlistHeader {{ background-color: {surface}; border-bottom: 1px solid {border}; }}
            #playlistWidget {{ background-color: {sidebar_bg}; color: {text}; border: none; outline: none; font-size: 12px; }}
            #playlistWidget::item {{ padding: 10px 12px; border-bottom: 1px solid {border}; }}
            #playlistWidget::item:selected {{ background-color: {hover}; color: {text}; }}
            #playlistWidget::item:hover {{ background-color: {hover}; }}
            #rightPanel {{ background-color: {bg}; }}
            #songInfo {{ background-color: {surface}; border-bottom: 1px solid {border}; }}
            #lyricsScroll {{ background-color: {scroll_bg}; border: none; }}
            #lyricsContent {{ background-color: {scroll_bg}; }}
            #lyricsPage {{ background-color: {scroll_bg}; }}
            #videoWidget {{ background-color: #000000; }}
            #metadataPage {{ background-color: {scroll_bg}; }}
            #metaScroll {{ background-color: {scroll_bg}; border: none; }}
            #metaContent {{ background-color: {scroll_bg}; }}
            #progressFrame {{ background-color: {surface}; border-top: 1px solid {border}; }}
            QLabel {{ color: {text}; background: transparent; }}
            QLineEdit, QTextEdit, #metaComment {{ background-color: {input_bg}; color: {text}; border: 1px solid {border}; border-radius: 4px; padding: 6px 10px; font-size: 12px; }}
            QLineEdit:focus, QTextEdit:focus {{ border-color: {accent}; }}
            QPushButton {{ background-color: {hover}; color: {text}; border: none; border-radius: 4px; padding: 8px 16px; }}
            QPushButton:hover {{ background-color: {hover}; color: {text}; }}
            #saveMetaBtn {{ background-color: {accent}; color: white; font-weight: bold; }}
            #saveMetaBtn:hover {{ background-color: {accent}; color: white; }}
            #metaCover {{ background-color: {input_bg}; border: 2px dashed {border}; border-radius: 8px; color: {text_secondary}; font-size: 12px; }}
            QSlider::groove:horizontal {{ height: 3px; background: {border}; border-radius: 1px; }}
            QSlider::handle:horizontal {{ background: {accent}; width: 10px; margin: -4px 0; border-radius: 5px; }}
            QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 1px; }}
            #equalizerPage {{ background-color: {scroll_bg}; }}
            #eqTitle {{ color: {text}; font-size: 16px; font-weight: bold; }}
            #eqValueLabel {{ color: {text_secondary}; font-size: 11px; }}
            #eqFreqLabel {{ color: {text_secondary}; font-size: 11px; }}
            QSlider#eqSlider::groove:vertical {{ width: 3px; background: {border}; border-radius: 1px; }}
            QSlider#eqSlider::handle:vertical {{ background: {accent}; height: 12px; margin: 0 -5px; border-radius: 6px; }}
            QSlider#eqSlider::sub-page:vertical {{ background: {border}; border-radius: 1px; }}
            QSlider#eqSlider::add-page:vertical {{ background: {accent}; border-radius: 1px; }}
            QComboBox {{ background-color: {input_bg}; color: {text}; border: 1px solid {border}; border-radius: 4px; padding: 4px 8px; }}
            QComboBox QAbstractItemView {{ background-color: {surface}; color: {text}; selection-background-color: {hover}; }}
            QCheckBox {{ color: {text}; }}
            QStatusBar {{ background-color: {header_bg}; color: {text_secondary}; border-top: 1px solid {border}; font-size: 11px; }}
            QMenuBar {{ background-color: {header_bg}; color: {text}; border-bottom: 1px solid {border}; padding: 2px; }}
            QMenuBar::item:selected {{ background-color: {hover}; border-radius: 3px; }}
            QMenu {{ background-color: {surface}; color: {text}; border: 1px solid {border}; border-radius: 6px; padding: 4px; }}
            QMenu::item {{ padding: 6px 30px 6px 12px; border-radius: 3px; }}
            QMenu::item:selected {{ background-color: {hover}; color: {text}; }}
            QMenu::separator {{ height: 1px; background: {border}; margin: 3px 8px; }}
            QScrollBar:vertical {{ background: {scroll_bg}; width: 8px; }}
            QScrollBar::handle:vertical {{ background: {border}; border-radius: 4px; min-height: 30px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
            QSplitter::handle {{ background-color: {border}; }}
            QScrollArea {{ border: none; background: transparent; }}
            QLabel#aboutLogo {{ }}
            QLabel#aboutName {{ color: {text}; }}
            QLabel#aboutMotto {{ color: {text_secondary}; }}
            QLabel#aboutVersion {{ color: {text_secondary}; }}
            QLabel#aboutSeparator {{ background-color: {border}; }}
            QPushButton#aboutGitHub {{ color: {accent}; background-color: transparent; border: none; text-decoration: underline; }}
            QPushButton#aboutGitHub:hover {{ opacity: 0.7; }}
            QLabel#aboutContribute {{ color: {text_secondary}; }}
            QPushButton#aboutAuthorsBtn {{ color: {accent}; background-color: transparent; border: none; text-decoration: underline; }}
            QPushButton#aboutAuthorsBtn:hover {{ opacity: 0.7; }}
            QPushButton#aboutLicenseBtn {{ color: {accent}; background-color: transparent; border: none; text-decoration: underline; }}
            QPushButton#aboutLicenseBtn:hover {{ opacity: 0.7; }}
            QPushButton#aboutCreditsBtn {{ color: {accent}; background-color: transparent; border: none; text-decoration: underline; }}
            QPushButton#aboutCreditsBtn:hover {{ opacity: 0.7; }}
            QScrollArea#aboutScroll {{ background-color: {bg}; border: none; }}
            QWidget#aboutContent {{ background-color: {bg}; }}
            QLabel#aboutTitle {{ color: {text}; }}
            QLabel#aboutAuthorText {{ color: {text}; }}
            QLabel#aboutSectionTitle {{ color: {text}; }}
            QLabel#aboutLink {{ color: {accent}; background: transparent; }}
            QLabel#aboutLink:hover {{ opacity: 0.7; }}
            QLabel#aboutLicenseText {{ color: {text}; }}
            QPushButton#aboutBackBtn {{ 
                background-color: transparent; 
                border: none; 
                padding: 0px;
            }}
        """)
        
        self.dashboard.cover_label.setStyleSheet(f"background-color: {surface2}; border-radius: 4px; color: {text_secondary}; font-size: 11px;")
        
        if hasattr(self, 'theme_action'):
            self.theme_action.setText("Switch to Light Mode" if self.dark_mode else "Switch to Dark Mode")
        
        self._update_repeat_style()
        self._update_shuffle_style()
    
    def toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self.apply_theme()
        self.about_page.apply_theme()
    
    def _update_repeat_style(self):
        t = get_theme("Dark" if self.dark_mode else "Light")
        if self.repeat_mode > 0:
            self.header.repeat_btn.setStyleSheet(f"QToolButton {{ color: {t['accent']}; background-color: {t['hover']}; border-radius: 4px; padding: 4px 10px; }}")
        else:
            self.header.repeat_btn.setStyleSheet("")
    
    def _update_shuffle_style(self):
        t = get_theme("Dark" if self.dark_mode else "Light")
        if self.shuffle_mode:
            self.header.shuffle_btn.setStyleSheet(f"QToolButton {{ color: {t['accent']}; background-color: {t['hover']}; border-radius: 4px; padding: 4px 10px; }}")
        else:
            self.header.shuffle_btn.setStyleSheet("")
    
    def toggle_repeat(self):
        self.repeat_mode = (self.repeat_mode + 1) % 3
        tips = {0: "Repeat: Off", 1: "Repeat: One", 2: "Repeat: All"}
        self.header.repeat_btn.setToolTip(tips[self.repeat_mode])
        self._update_repeat_style()
    
    def toggle_shuffle(self):
        self.shuffle_mode = not self.shuffle_mode
        self._shuffle_bag = []
        self.header.shuffle_btn.setToolTip(f"Shuffle: {'On' if self.shuffle_mode else 'Off'}")
        self._update_shuffle_style()

    def on_playlist_changed(self):
        self._shuffle_bag = []
    
    def show_metadata_panel(self):
        if not self.audio.file_path:
            QMessageBox.warning(self, "Warning", "Please load an audio file first.")
            return
        self._load_metadata_into_form()
        self.content_stack.setCurrentIndex(2)

    def show_equalizer_panel(self):
        self.content_stack.setCurrentIndex(4)

    def _wire_equalizer(self):
        ep = self.equalizer_panel
        for i, slider in enumerate(ep.sliders):
            slider.valueChanged.connect(lambda value, idx=i: self._on_eq_slider_changed(idx, value))
        ep.preset_combo.currentTextChanged.connect(self._on_eq_preset_changed)
        ep.enable_checkbox.toggled.connect(self._on_eq_enabled_toggled)
        ep.reset_btn.clicked.connect(self._on_eq_reset)
        ep.sync_sliders_to_gains(self.audio.equalizer.gains)
        ep.preset_combo.blockSignals(True)
        ep.preset_combo.setCurrentText(self.audio.equalizer.preset_name)
        ep.preset_combo.blockSignals(False)

    def _on_eq_slider_changed(self, band_index, slider_value):
        gain_db = self.equalizer_panel.slider_value_to_db(slider_value)
        self.audio.equalizer.set_gain(band_index, gain_db)
        self.equalizer_panel.set_value_label(band_index, gain_db)
        combo = self.equalizer_panel.preset_combo
        combo.blockSignals(True)
        combo.setCurrentText("Custom")
        combo.blockSignals(False)

    def _on_eq_preset_changed(self, name):
        if name not in EQ_PRESETS:
            return
        self.audio.equalizer.load_preset(name)
        self.equalizer_panel.sync_sliders_to_gains(self.audio.equalizer.gains)

    def _on_eq_enabled_toggled(self, checked):
        self.audio.equalizer.set_enabled(checked)

    def _on_eq_reset(self):
        self.equalizer_panel.preset_combo.setCurrentText("Flat")
    
    def _load_metadata_into_form(self):
        if not self.audio.file_path:
            return
        try:
            ext = os.path.splitext(self.audio.file_path)[1].lower()
            d = self.dashboard
            if ext == '.mp3':
                audio = MP3(self.audio.file_path, ID3=ID3)
                if audio.tags:
                    tags = audio.tags
                    d.meta_title.setText(str(tags.get('TIT2', '')))
                    d.meta_artist.setText(str(tags.get('TPE1', '')))
                    d.meta_album.setText(str(tags.get('TALB', '')))
                    d.meta_year.setText(str(tags.get('TDRC', '')))
                    d.meta_genre.setText(str(tags.get('TCON', '')))
                    d.meta_track.setText(str(tags.get('TRCK', '')))
                    self.original_cover = None
                    for tag in tags.values():
                        if hasattr(tag, 'data'):
                            self.original_cover = tag.data
                            self._show_meta_cover(tag.data)
                            break
            elif ext == '.flac':
                audio = FLAC(self.audio.file_path)
                d.meta_title.setText(audio.get('title', [''])[0])
                d.meta_artist.setText(audio.get('artist', [''])[0])
                d.meta_album.setText(audio.get('album', [''])[0])
                d.meta_year.setText(audio.get('date', [''])[0])
                d.meta_genre.setText(audio.get('genre', [''])[0])
                d.meta_track.setText(audio.get('tracknumber', [''])[0])
                self.original_cover = None
                if audio.pictures:
                    self.original_cover = audio.pictures[0].data
                    self._show_meta_cover(audio.pictures[0].data)
            elif ext == '.m4a':
                audio = MP4(self.audio.file_path)
                if audio.tags:
                    d.meta_title.setText(audio.tags.get('\xa9nam', [''])[0])
                    d.meta_artist.setText(audio.tags.get('\xa9ART', [''])[0])
                    d.meta_album.setText(audio.tags.get('\xa9alb', [''])[0])
                    d.meta_year.setText(audio.tags.get('\xa9day', [''])[0])
                    d.meta_genre.setText(audio.tags.get('\xa9gen', [''])[0])
                    trck = audio.tags.get('trkn', [(0, 0)])[0]
                    d.meta_track.setText(str(trck[0]) if trck[0] else '')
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
            self.dashboard.meta_cover.setPixmap(scaled)
        except Exception as e:
            print(f"Could not preview cover image: {e}")
            self.dashboard.meta_cover.setPixmap(QPixmap(resource_path("assets/icons/song.png")).scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    
    def metadata_load_cover(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Image", "", "Images (*.png *.jpg *.jpeg)")
        if path:
            with open(path, 'rb') as f:
                self.new_cover_data = f.read()
            pixmap = QPixmap(path)
            scaled = pixmap.scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.dashboard.meta_cover.setPixmap(scaled)
    
    def metadata_remove_cover(self):
        self.new_cover_data = None
        self.original_cover = None
        self.dashboard.meta_cover.setPixmap(QPixmap(resource_path("assets/icons/song.png")).scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    
    def save_metadata(self):
        if not self.audio.file_path:
            return
        try:
            ext = os.path.splitext(self.audio.file_path)[1].lower()
            d = self.dashboard
            if ext == '.mp3':
                audio = MP3(self.audio.file_path, ID3=ID3)
                if not audio.tags:
                    audio.tags = ID3()
                tags = audio.tags
                tags.delall('TIT2'); tags.add(TIT2(encoding=3, text=d.meta_title.text()))
                tags.delall('TPE1'); tags.add(TPE1(encoding=3, text=d.meta_artist.text()))
                tags.delall('TALB'); tags.add(TALB(encoding=3, text=d.meta_album.text()))
                if d.meta_year.text(): tags.delall('TDRC'); tags.add(TDRC(encoding=3, text=d.meta_year.text()))
                if d.meta_genre.text(): tags.delall('TCON'); tags.add(TCON(encoding=3, text=d.meta_genre.text()))
                if d.meta_track.text(): tags.delall('TRCK'); tags.add(TRCK(encoding=3, text=d.meta_track.text()))
                if d.meta_comment.toPlainText(): tags.delall('COMM'); tags.add(COMM(encoding=3, text=d.meta_comment.toPlainText()))
                cover = self.new_cover_data if self.new_cover_data else self.original_cover
                tags.delall('APIC')
                if cover: tags.add(APIC(encoding=3, mime='image/jpeg', type=3, desc='Cover', data=cover))
                audio.save()
            elif ext == '.flac':
                audio = FLAC(self.audio.file_path)
                audio['title'] = d.meta_title.text()
                audio['artist'] = d.meta_artist.text()
                audio['album'] = d.meta_album.text()
                audio['date'] = d.meta_year.text()
                audio['genre'] = d.meta_genre.text()
                audio['tracknumber'] = d.meta_track.text()
                cover = self.new_cover_data if self.new_cover_data else self.original_cover
                audio.clear_pictures()
                if cover:
                    pic = Picture(); pic.type = 3; pic.mime = 'image/jpeg'; pic.data = cover
                    audio.add_picture(pic)
                audio.save()
            elif ext == '.m4a':
                audio = MP4(self.audio.file_path)
                if not audio.tags:
                    from mutagen.mp4 import MP4Tags
                    audio.tags = MP4Tags()
                audio.tags['\xa9nam'] = d.meta_title.text()
                audio.tags['\xa9ART'] = d.meta_artist.text()
                audio.tags['\xa9alb'] = d.meta_album.text()
                audio.tags['\xa9day'] = d.meta_year.text()
                audio.tags['\xa9gen'] = d.meta_genre.text()
                if d.meta_track.text(): audio.tags['trkn'] = [(int(d.meta_track.text()), 0)]
                cover = self.new_cover_data if self.new_cover_data else self.original_cover
                if cover: audio.tags['covr'] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
                audio.save()
            QMessageBox.information(self, "Success", "Metadata saved!")
            self.load_audio(self.audio.file_path)
            self.content_stack.setCurrentIndex(0)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Save failed: {str(e)}")
    
    def open_file(self):
        file_paths, _ = QFileDialog.getOpenFileNames(
            self, "Open Audio File", "",
            "Audio Files (*.mp3 *.wav *.ogg *.flac *.m4a);;All Files (*)"
        )
        for fp in file_paths:
            self.playlist_panel.add_item(fp)
        if file_paths and not self.audio.file_path:
            self.load_audio(file_paths[0])
    
    def open_video_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open Video File", "",
            "Video Files (*.mp4 *.avi *.mkv *.mov *.webm);;All Files (*)"
        )
        if file_path:
            self.playlist_panel.add_item(file_path)
            if not self.audio.file_path:
                self.load_audio(file_path)
    
    def open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder", "", QFileDialog.Option.ShowDirsOnly)
        if folder:
            self.playlist_panel.add_album(folder)
    
    def open_lrc_file(self):
        if not self.audio.file_path:
            QMessageBox.warning(self, "Warning", "Please load an audio file first.")
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open Lyrics File", os.path.dirname(self.audio.file_path),
            "Lyrics Files (*.lrc *.txt);;All Files (*)"
        )
        if file_path:
            with open(file_path, 'r', encoding='utf-8') as f:
                lrc_content = f.read()
            if self.lyrics_engine.load_from_string(lrc_content):
                self.lyrics_engine.embed_lyrics(self.audio.file_path, lrc_content)
                self.statusbar.showMessage("Imported and embedded lyrics into audio file")
            else:
                QMessageBox.warning(self, "Error", "Could not parse lyrics file.")
    
    def playlist_item_clicked(self, item):
        item_type = item.data(self.playlist_panel.TYPE_ROLE)
        if item_type in ('song', 'single'):
            file_path = item.data(self.playlist_panel.PATH_ROLE)
            if file_path and os.path.exists(file_path):
                self.load_audio(file_path)
    
    def _on_audio_extracted(self, audio_path):
        """Handle extracted audio from video - now properly synchronized."""
        if not audio_path or not os.path.exists(audio_path):
            return
        
        # Load the extracted audio
        if self.audio.load(audio_path):
            self._audio_loaded = True
            
            # Set video's external clock to audio's position for sync
            self.video_engine.set_external_clock(self.audio.get_position)
            
            # Update UI with audio duration
            dm, ds = divmod(int(self.audio.duration), 60)
            self.dashboard.total_time.setText(f"{dm:02d}:{ds:02d}")
            
            # If video is already playing, start audio
            if self.video_engine.is_playing:
                self.audio.play()
        else:
            self._audio_loaded = False
            # No audio, use video's internal clock
            self.video_engine.set_external_clock(None)

    def load_audio(self, file_path, autoplay=True):
        # Stop everything first
        self.timer.stop()
        self.audio.stop()
        self.video_engine.stop()
        self._is_video_mode = False
        self._audio_loaded = False
        self._video_started = False
        self._audio_started = False
        self._cancel_lyrics_fetch()
        self._lyrics_pending_fetch = None
        self._current_media_path = file_path
        self._sync_offset = 0.0

        audio_file_path = file_path
        display_name = os.path.basename(file_path)

        # Check if it's a video file
        if VideoEngine.is_video_file(file_path):
            self._is_video_mode = True
            if not self.video_engine.load(file_path):
                QMessageBox.critical(self, "Error", "Could not load video file.")
                return
            
            # Audio will be loaded when extracted signal fires
            extracted_audio = self.video_engine.get_audio_path()
            if extracted_audio and os.path.exists(extracted_audio):
                if self.audio.load(extracted_audio):
                    self._audio_loaded = True
                    self.video_engine.set_external_clock(self.audio.get_position)
            else:
                # No audio yet, wait for extraction
                self.video_engine.set_external_clock(None)
            
            display_name = os.path.basename(self.video_engine.video_path)
        else:
            # Audio file
            self._audio_loaded = self.audio.load(file_path)
            if not self._audio_loaded:
                QMessageBox.critical(self, "Error", "Could not load audio file.")
                return
            self.video_engine.set_external_clock(self.audio.get_position)

        # Get artist/title for lyrics
        tagged_artist, tagged_title = self._read_tagged_title_artist(
            self.video_engine.video_path if self._is_video_mode and self.video_engine.video_path else file_path
        )
        guessed_artist, guessed_title = self.lyrics_engine.guess_artist_title(file_path)
        artist = tagged_artist or guessed_artist
        title = tagged_title or guessed_title
        self.dashboard.title_label.setText(title or display_name)
        self.dashboard.artist_label.setText(artist or "")

        # Update duration
        if self._audio_loaded:
            dm, ds = divmod(int(self.audio.duration), 60)
        else:
            dm, ds = divmod(int(self.video_engine.duration), 60)
        
        self.dashboard.total_time.setText(f"{dm:02d}:{ds:02d}")
        self.setWindowTitle(f"Nyimbo - {display_name}")

        if not self._is_video_mode:
            self._load_cover_art(file_path)
        self.new_cover_data = None

        # Reset lyrics
        self.lyrics_engine.lyrics = []
        self.lyrics_engine.current_index = -1
        self.lyrics_engine.timing_offset = 0
        self.dashboard.set_current_lyric("")
        self.dashboard.set_prev_lyric("")
        self.dashboard.set_next_lyric("")
        self.video_widget.clear()

        self._song_finish_guard = False
        
        if autoplay:
            self._start_playback()
        else:
            self.header.set_play_icon(QIcon(resource_path("assets/icons/play.png")))

        # Look for lyrics
        lrc_content = self.lyrics_engine.find_or_extract_lyrics(file_path)
        if lrc_content and lrc_content.strip():
            self.lyrics_engine.load_from_string(lrc_content)
            self.statusbar.showMessage("Loaded lyrics")
            return

        if autoplay and self._is_video_mode:
            # Start lyrics search for video
            self.dashboard.set_current_lyric("Searching lyrics online...")
            self.statusbar.showMessage(f"Searching lyrics for: {artist or '?'} - {title or display_name}...")
            self._start_lyrics_autofetch(file_path, artist, title)
        elif autoplay and not self._is_video_mode:
            self._start_lyrics_autofetch(file_path, artist, title)
        else:
            self._lyrics_pending_fetch = (file_path, artist, title)

    def _start_playback(self):
        """Start both audio and video with proper synchronization."""
        if self._is_video_mode:
            # Start video
            self.video_engine.play()
            self.content_stack.setCurrentIndex(1)
            
            # Start audio immediately if loaded, otherwise wait
            if self._audio_loaded and self.audio.is_playing == False:
                self.audio.play()
                self._audio_started = True
            
            self.timer.start()
            self.header.set_play_icon(QIcon(resource_path("assets/icons/pause.png")))
            self._video_started = True
        else:
            # Audio only
            if self._audio_loaded:
                self.audio.play()
                self.content_stack.setCurrentIndex(0)
                self.timer.start()
                self.header.set_play_icon(QIcon(resource_path("assets/icons/pause.png")))
                self._audio_started = True

    def show_lyrics_view(self):
        self.content_stack.setCurrentIndex(0)

    def _start_lyrics_autofetch(self, file_path, artist, title):
        self._lyrics_worker = LyricsFetchWorker(self.lyrics_engine, file_path, artist, title)
        self._lyrics_worker.finished.connect(self._on_lyrics_autofetch_finished)
        self._lyrics_worker.start()

    def _cancel_lyrics_fetch(self):
        worker = self._lyrics_worker
        if worker is not None and worker.isRunning():
            try:
                worker.finished.disconnect()
            except TypeError:
                pass
            worker.quit()
            worker.wait(200)
        self._lyrics_worker = None

    def _on_lyrics_autofetch_finished(self, file_path, content, artist, title):
        self._lyrics_worker = None
        if file_path != self._current_media_path:
            return
        if content and content.strip():
            self.lyrics_engine.load_from_string(content)
            self.statusbar.showMessage("Lyrics found and embedded!")
        else:
            reason = self.lyrics_engine.last_error
            if reason:
                self.statusbar.showMessage(reason)
            self._prompt_manual_lyrics(file_path, artist, title)

    def _prompt_manual_lyrics(self, file_path, artist, title):
        if file_path != self._current_media_path:
            return
        self.statusbar.showMessage("No lyrics found automatically")
        prompt = MetadataPrompt(self, file_path, artist, title)
        if prompt.exec() == MetadataPrompt.DialogCode.Accepted:
            if prompt.accepted:
                artist, title = prompt.get_artist_title()
                self.statusbar.showMessage(f"Searching lyrics for: {artist} - {title}")
                self.dashboard.set_current_lyric("Searching lyrics online...")
                self._start_manual_lyrics_fetch(file_path, artist, title)
            else:
                lrc_content = self.lyrics_engine.find_or_extract_lyrics(file_path)
                if lrc_content:
                    self.lyrics_engine.load_from_string(lrc_content)
                    self.statusbar.showMessage("Imported lyrics embedded!")
                else:
                    self.dashboard.set_current_lyric("No lyrics found")
        else:
            self.dashboard.set_current_lyric("No lyrics loaded")

    def _start_manual_lyrics_fetch(self, file_path, artist, title):
        self._cancel_lyrics_fetch()
        self._lyrics_worker = LyricsFetchWorker(self.lyrics_engine, file_path, artist, title)
        self._lyrics_worker.finished.connect(self._on_manual_lyrics_fetch_finished)
        self._lyrics_worker.start()

    def _on_manual_lyrics_fetch_finished(self, file_path, content, artist, title):
        self._lyrics_worker = None
        if file_path != self._current_media_path:
            return
        if content and content.strip():
            self.lyrics_engine.load_from_string(content)
            self.statusbar.showMessage("Lyrics downloaded and embedded!")
        else:
            reason = self.lyrics_engine.last_error or "No lyrics found online"
            self.statusbar.showMessage(reason)
            self.dashboard.set_current_lyric(reason)
    
    def _read_tagged_title_artist(self, file_path):
        try:
            ext = os.path.splitext(file_path)[1].lower()
            if ext == '.mp3':
                audio = MP3(file_path, ID3=ID3)
                if audio.tags:
                    title = str(audio.tags.get('TIT2', '')).strip()
                    artist = str(audio.tags.get('TPE1', '')).strip()
                    return artist, title
            elif ext == '.flac':
                audio = FLAC(file_path)
                title = (audio.get('title', [''])[0] or '').strip()
                artist = (audio.get('artist', [''])[0] or '').strip()
                return artist, title
            elif ext == '.m4a':
                audio = MP4(file_path)
                if audio.tags:
                    title = str(audio.tags.get('\xa9nam', [''])[0]).strip()
                    artist = str(audio.tags.get('\xa9ART', [''])[0]).strip()
                    return artist, title
            elif ext in ('.mp4', '.avi', '.mkv', '.mov', '.webm'):
                name = os.path.splitext(os.path.basename(file_path))[0]
                return '', name
        except Exception as e:
            print(f"Could not read tagged title/artist for '{file_path}': {e}")
        return '', ''

    def _load_cover_art(self, file_path):
        try:
            ext = os.path.splitext(file_path)[1].lower()
            cover_data = None
            if ext == '.mp3':
                audio = MP3(file_path, ID3=ID3)
                if audio.tags:
                    for tag in audio.tags.values():
                        if hasattr(tag, 'data'): cover_data = tag.data; break
            elif ext == '.flac':
                audio = FLAC(file_path)
                if audio.pictures: cover_data = audio.pictures[0].data
            elif ext == '.m4a':
                audio = MP4(file_path)
                if audio.tags and 'covr' in audio.tags: cover_data = audio.tags['covr'][0]
            if cover_data:
                pixmap = QPixmap(); pixmap.loadFromData(cover_data)
                self.dashboard.cover_label.setPixmap(pixmap.scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                self.current_cover_data = cover_data
                return
        except Exception as e:
            print(f"Could not load cover art for '{file_path}': {e}")
        self.current_cover_data = None
        self.dashboard.cover_label.setPixmap(QPixmap(resource_path("assets/icons/song.png")).scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    
    def toggle_playback(self):
        if self._is_video_mode:
            if self.video_engine.is_playing:
                # Pause
                self.video_engine.pause()
                if self._audio_loaded:
                    self.audio.pause()
                self.timer.stop()
                self.header.set_play_icon(QIcon(resource_path("assets/icons/play.png")))
                self._video_started = False
                self._audio_started = False
            else:
                # Resume
                if self.seek_pending is not None:
                    if self._audio_loaded:
                        self.audio.seek(self.seek_pending)
                    self.video_engine.seek(self.seek_pending)
                    self.seek_pending = None
                
                self.video_engine.play()
                if self._audio_loaded:
                    self.audio.play()
                    self._audio_started = True
                self.timer.start()
                self.header.set_play_icon(QIcon(resource_path("assets/icons/pause.png")))
                self._video_started = True
                
                if self._lyrics_pending_fetch:
                    file_path, artist, title = self._lyrics_pending_fetch
                    self._lyrics_pending_fetch = None
                    if file_path == self._current_media_path:
                        self.dashboard.set_current_lyric("Searching lyrics online...")
                        self.statusbar.showMessage(f"Searching lyrics for: {artist or '?'} - {title or ''}...")
                        self._start_lyrics_autofetch(file_path, artist, title)
            return

        if not self.audio.file_path: 
            self.open_file()
            return
        
        if self.audio.is_playing:
            self.audio.pause()
            self.timer.stop()
            self.header.set_play_icon(QIcon(resource_path("assets/icons/play.png")))
            self._audio_started = False
        else:
            if self.seek_pending is not None:
                self.audio.seek(self.seek_pending)
                self.seek_pending = None
            first_play = not self.audio.started
            if first_play:
                self.audio.play()
            else:
                self.audio.resume()
            self.timer.start()
            self.header.set_play_icon(QIcon(resource_path("assets/icons/pause.png")))
            self.show_lyrics_view()
            self._audio_started = True
            
            if first_play and self._lyrics_pending_fetch:
                file_path, artist, title = self._lyrics_pending_fetch
                self._lyrics_pending_fetch = None
                if file_path == self._current_media_path:
                    self.dashboard.set_current_lyric("Searching lyrics online...")
                    self.statusbar.showMessage(f"Searching lyrics for: {artist or '?'} - {title or ''}...")
                    self._start_lyrics_autofetch(file_path, artist, title)
    
    def stop_playback(self):
        self.timer.stop()
        self.audio.stop()
        self.video_engine.stop()
        self._is_video_mode = False
        self._audio_loaded = False
        self._video_started = False
        self._audio_started = False
        self.header.set_play_icon(QIcon(resource_path("assets/icons/play.png")))
        self.dashboard.progress_slider.setValue(0)
        self.dashboard.current_time.setText("00:00")
        self.dashboard.set_prev_lyric("")
        self.dashboard.set_next_lyric("")
        self.seek_pending = None
        self.video_widget.clear()
        self.content_stack.setCurrentIndex(0)
    
    def skip_time(self, seconds):
        if self._is_video_mode:
            # Get current position from audio (more accurate)
            current_pos = self.audio.get_position() if self._audio_loaded else self.video_engine.get_position()
            new_pos = max(0, current_pos + seconds)
            
            # Seek both
            if self._audio_loaded:
                self.audio.seek(new_pos)
            self.video_engine.seek(new_pos)
            
            # If paused, update pending seek
            if not self.video_engine.is_playing:
                self.seek_pending = new_pos
        elif self.audio.file_path:
            new_pos = max(0, self.audio.get_position() + seconds)
            self.audio.seek(new_pos)
            if not self.audio.is_playing:
                self.seek_pending = new_pos
        
        if not self.timer.isActive():
            self.timer.start()
            self.header.set_play_icon(QIcon(resource_path("assets/icons/pause.png")))
    
    def on_slider_pressed(self): pass
    
    def on_slider_moved(self, value):
        duration = self.audio.duration if self._audio_loaded else (self.video_engine.duration if self._is_video_mode else 0)
        if duration > 0:
            position = (value / 1000) * duration
            m, s = divmod(int(position), 60)
            self.dashboard.current_time.setText(f"{m:02d}:{s:02d}")
            self.seek_pending = position
    
    def on_slider_released(self):
        if self.seek_pending is not None:
            # Seek both audio and video to the same position
            if self._is_video_mode:
                self.video_engine.seek(self.seek_pending)
                if self._audio_loaded:
                    self.audio.seek(self.seek_pending)
            elif self._audio_loaded:
                self.audio.seek(self.seek_pending)
            
            # If paused, keep the position for when playback resumes
            if not self.video_engine.is_playing and not self.audio.is_playing:
                pass  # Keep self.seek_pending for resume
            else:
                self.seek_pending = None
    
    def change_volume(self, value):
        self.audio.set_volume(value / 100)
        icons = {0: "muted", 30: "low", 70: "medium"}
        icon = "high"
        for t, n in icons.items():
            if value <= t: icon = n; break
        self.header.set_volume_icon(QIcon(resource_path(f"assets/icons/audio-volume-{icon}.png")))
    
    def change_font_size(self, size):
        self.dashboard.set_lyric_font_size(size)
    
    def _on_video_finished(self):
        self._on_song_finished()

    def _on_video_position_changed(self, position):
        """Drive video captions from each rendered frame's timestamp."""
        if not self.lyrics_engine.has_lyrics():
            return
        current, idx = self.lyrics_engine.get_current_lyric(position * 1000)
        self.video_widget.update_lyrics(current if (current and idx >= 0) else "")
    
    def update_playback(self):
        """Update UI during playback with proper sync."""
        if self._is_video_mode:
            if not self.video_engine.is_playing:
                return
            pos = self.video_engine.get_position()
        else:
            if not self.audio.is_playing:
                return
            pos = self.audio.get_position()

        # Check if song finished
        if self._audio_loaded and not self.audio.is_busy() and pos > 0.2:
            self._on_song_finished()
            return
        
        if not self._audio_loaded and self._is_video_mode:
            if pos >= self.video_engine.duration:
                self._on_song_finished()
                return

        # Update position display
        pos_ms = pos * 1000
        m, s = divmod(int(pos), 60)
        duration = self.audio.duration if self._audio_loaded else (self.video_engine.duration if self._is_video_mode else 0)
        
        if duration > 0:
            dm, ds = divmod(int(duration), 60)
            self.dashboard.total_time.setText(f"{dm:02d}:{ds:02d}")
            self.dashboard.current_time.setText(f"{m:02d}:{s:02d}")
            self.dashboard.progress_slider.blockSignals(True)
            self.dashboard.progress_slider.setValue(int((pos / duration) * 1000))
            self.dashboard.progress_slider.blockSignals(False)

        # Update lyrics
        current_text, prev_text, nxt_text = "", "", ""

        if self.lyrics_engine.has_lyrics():
            current, idx = self.lyrics_engine.get_current_lyric(pos_ms)
            if current and idx >= 0:
                current_text = current
                prev_text = self.lyrics_engine.get_previous(idx) or ""
                nxt_text = self.lyrics_engine.get_next(idx) or ""

                if not self._is_video_mode:
                    self.dashboard.animate_lyrics(current_text, prev_text, nxt_text)
                    
                if hasattr(self, 'floating_lyrics') and self.floating_lyrics.isVisible():
                    self.floating_lyrics.update_lyrics(current_text, prev_text, nxt_text)

        if hasattr(self, 'video_recorder') and self.video_recorder and self.video_recorder.is_recording:
            self.video_recorder.write_frame(current_text, prev_text, nxt_text, position_seconds=pos)

    def _on_song_finished(self):
        if self._song_finish_guard:
            return
        self._song_finish_guard = True
        self.timer.stop()
        self.audio.stop()
        self.video_engine.stop()

        if self.repeat_mode == 1:
            self._song_finish_guard = False
            if self._audio_loaded:
                self.audio.seek(0)
            if self._is_video_mode:
                self.video_engine.seek(0)
                self.video_engine.play()
            self.timer.start()
            return

        self._advance_to_next(auto=True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls(): event.accept()
    
    def dropEvent(self, event):
        first_to_load = None
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if os.path.isdir(path):
                self.playlist_panel.add_album(path)
            elif path.lower().endswith(('.mp3', '.wav', '.ogg', '.flac', '.m4a', '.wma')):
                self.playlist_panel.add_item(path)
                if first_to_load is None:
                    first_to_load = path
            elif VideoEngine.is_video_file(path):
                self.playlist_panel.add_item(path)
                if first_to_load is None:
                    first_to_load = path
        if first_to_load and not self.audio.file_path:
            self.load_audio(first_to_load)

    def prev_song(self):
        playlist = self.playlist_panel.get_list()
        count = playlist.count()
        if count == 0:
            return
        current_row = playlist.currentRow()
        if current_row <= 0:
            return
        prev_row = current_row - 1
        while prev_row >= 0:
            item = playlist.item(prev_row)
            item_type = item.data(self.playlist_panel.TYPE_ROLE)
            if item_type in ('song', 'single'):
                file_path = item.data(self.playlist_panel.PATH_ROLE)
                if file_path and os.path.exists(file_path):
                    playlist.setCurrentRow(prev_row)
                    self.load_audio(file_path)
                    return
            prev_row -= 1

    def next_song(self):
        self._advance_to_next(auto=False)

    def _advance_to_next(self, auto: bool):
        playlist = self.playlist_panel.get_list()
        count = playlist.count()
        if count == 0:
            if auto:
                self.stop_playback()
            return
        current_row = playlist.currentRow()
        if self.shuffle_mode and count > 1:
            next_row = self._next_shuffle_row(current_row, count)
            if next_row is not None:
                playlist.setCurrentRow(next_row)
                item = playlist.item(next_row)
                item_type = item.data(self.playlist_panel.TYPE_ROLE)
                if item_type in ('song', 'single'):
                    file_path = item.data(self.playlist_panel.PATH_ROLE)
                    if file_path and os.path.exists(file_path):
                        self.load_audio(file_path)
                        return
        else:
            next_row = current_row + 1
            while next_row < count:
                item = playlist.item(next_row)
                item_type = item.data(self.playlist_panel.TYPE_ROLE)
                if item_type in ('song', 'single'):
                    file_path = item.data(self.playlist_panel.PATH_ROLE)
                    if file_path and os.path.exists(file_path):
                        playlist.setCurrentRow(next_row)
                        self.load_audio(file_path)
                        return
                next_row += 1
            if self.repeat_mode == 2 and count > 0:
                next_row = 0
                while next_row < count:
                    item = playlist.item(next_row)
                    item_type = item.data(self.playlist_panel.TYPE_ROLE)
                    if item_type in ('song', 'single'):
                        file_path = item.data(self.playlist_panel.PATH_ROLE)
                        if file_path and os.path.exists(file_path):
                            playlist.setCurrentRow(next_row)
                            self.load_audio(file_path)
                            return
                    next_row += 1
            if auto:
                self.stop_playback()

    def _next_shuffle_row(self, current_row: int, count: int):
        if not self._shuffle_bag:
            import random
            playlist = self.playlist_panel.get_list()
            playable_rows = []
            for i in range(count):
                item = playlist.item(i)
                item_type = item.data(self.playlist_panel.TYPE_ROLE)
                if item_type in ('song', 'single'):
                    playable_rows.append(i)
            self._shuffle_bag = [i for i in playable_rows if i != current_row]
            random.shuffle(self._shuffle_bag)
            if not self._shuffle_bag:
                return None
        return self._shuffle_bag.pop() if self._shuffle_bag else None

    def keyPressEvent(self, event):
        if not self.isActiveWindow():
            super().keyPressEvent(event)
            return
        if event.key() == Qt.Key.Key_Space:
            self.toggle_playback()
        elif event.key() == Qt.Key.Key_Left:
            self.skip_time(-5)
        elif event.key() == Qt.Key.Key_Right:
            self.skip_time(5)
        elif event.key() == Qt.Key.Key_Up:
            self.header.volume_slider.setValue(min(100, self.header.volume_slider.value() + 5))
        elif event.key() == Qt.Key.Key_Down:
            self.header.volume_slider.setValue(max(0, self.header.volume_slider.value() - 5))
        elif event.key() == Qt.Key.Key_P:
            self.prev_song()
        elif event.key() == Qt.Key.Key_N:
            self.next_song()
        elif event.key() == Qt.Key.Key_Plus or event.key() == Qt.Key.Key_Equal:
            if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
                current_font = self.dashboard.get_lyric_font_size()
                self.change_font_size(min(48, current_font + 2))
        elif event.key() == Qt.Key.Key_Minus:
            if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
                current_font = self.dashboard.get_lyric_font_size()
                self.change_font_size(max(12, current_font - 2))
        elif event.key() == Qt.Key.Key_Escape:
            if self._is_video_mode:
                self.content_stack.setCurrentIndex(0)
        else:
            super().keyPressEvent(event)
    
    def closeEvent(self, event):
        self._save_session()
        self.floating_lyrics.close()
        self.timer.stop()
        self.video_engine.cleanup()
        self._cancel_lyrics_fetch()
        self.audio.cleanup()
        event.accept()

    def _save_session(self):
        playlist = self.playlist_panel.get_list()
        paths = []
        for i in range(playlist.count()):
            item = playlist.item(i)
            if item:
                item_type = item.data(self.playlist_panel.TYPE_ROLE)
                if item_type == 'single':
                    paths.append(item.data(self.playlist_panel.PATH_ROLE))
                elif item_type == 'album':
                    album = item.data(self.playlist_panel.ALBUM_ROLE)
                    if album:
                        paths.append(album['path'])
        self.settings.setValue("playlist/paths", paths)
        self.settings.setValue("playlist/current_row", playlist.currentRow())
        self.settings.setValue("playback/volume", self.header.volume_slider.value())
        self.settings.setValue("playback/repeat_mode", self.repeat_mode)
        self.settings.setValue("playback/shuffle_mode", self.shuffle_mode)
        self.settings.setValue("ui/dark_mode", self.dark_mode)
        self.settings.setValue("ui/geometry", self.saveGeometry())
        self.settings.setValue("ui/floating_lyrics_enabled", self._floating_lyrics_enabled)

    def _restore_session(self):
        paths = self.settings.value("playlist/paths", [])
        if isinstance(paths, str):
            paths = [paths] if paths else []
        for p in paths or []:
            if p and os.path.exists(p):
                if os.path.isdir(p):
                    self.playlist_panel.add_album(p)
                elif os.path.isfile(p):
                    self.playlist_panel.add_item(p)
        self.header.volume_slider.setValue(self.settings.value("playback/volume", 80, type=int))
        self.repeat_mode = self.settings.value("playback/repeat_mode", 0, type=int)
        tips = {0: "Repeat: Off", 1: "Repeat: One", 2: "Repeat: All"}
        self.header.repeat_btn.setToolTip(tips.get(self.repeat_mode, "Repeat: Off"))
        self.shuffle_mode = self.settings.value("playback/shuffle_mode", False, type=bool)
        self.header.shuffle_btn.setToolTip(f"Shuffle: {'On' if self.shuffle_mode else 'Off'}")
        self.dark_mode = self.settings.value("ui/dark_mode", False, type=bool)
        self._floating_lyrics_enabled = self.settings.value("ui/floating_lyrics_enabled", False, type=bool)
        self.float_action.setChecked(self._floating_lyrics_enabled)
        geometry = self.settings.value("ui/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        playlist = self.playlist_panel.get_list()
        count = playlist.count()
        if count:
            row = self.settings.value("playlist/current_row", 0, type=int)
            row = max(0, min(row, count - 1))
            playlist.setCurrentRow(row)
            item = playlist.currentItem()
            if item:
                item_type = item.data(self.playlist_panel.TYPE_ROLE)
                if item_type in ('song', 'single'):
                    self.load_audio(item.data(self.playlist_panel.PATH_ROLE), autoplay=False)
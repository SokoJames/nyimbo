import os
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QSplitter,
    QFileDialog, QMenuBar, QMenu, QStatusBar,
    QMessageBox
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QFont, QIcon, QPixmap

from mutagen.mp3 import MP3
from mutagen.id3 import ID3, TIT2, TPE1, TALB, TDRC, TCON, TRCK, COMM, APIC
from mutagen.flac import FLAC, Picture
from mutagen.mp4 import MP4
from mutagen.mp4 import MP4Cover

from core.audio_engine import AudioEngine
from core.lyrics_engine import LyricsEngine
from core.utils import resource_path
from config.themes import get_theme
from ui.header_toolbar import HeaderToolbar
from ui.playlist_panel import PlaylistPanel
from ui.dashboard_panel import DashboardPanel
from ui.about_dialog import AboutPage
from ui.metadata_prompt import MetadataPrompt
from ui.floating_lyrics import FloatingLyrics
from core.video_recorder import VideoRecorder


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        
        self.audio = AudioEngine()
        self.lyrics_engine = LyricsEngine()
        self.dark_mode = False
        self.original_cover = None
        self.new_cover_data = None
        self.repeat_mode = 0
        self.shuffle_mode = False
        self.seek_pending = None
        self.floating_lyrics = FloatingLyrics(self)
        self.about_page = AboutPage(self)
        
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_playback)
        self.timer.setInterval(50)
        
        self.header = HeaderToolbar(self)
        self.playlist_panel = PlaylistPanel(self)
        self.dashboard = DashboardPanel(self)
        
        self.setup_ui()
        self.setup_menubar()
        self.setup_statusbar()
        
        self.setAcceptDrops(True)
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
        self.content_stack.addWidget(self.about_page)
    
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
        float_action.triggered.connect(self.toggle_floating_lyrics)
        view_menu.addAction(float_action)
        
        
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
        self.content_stack.setCurrentIndex(2)
    
    def toggle_floating_lyrics(self):
        if self.floating_lyrics.isVisible():
            self.floating_lyrics.hide()
        else:
            self.floating_lyrics.show()
    
    def changeEvent(self, event):
        if event.type() == event.Type.WindowStateChange:
            if self.isMinimized():
                self.floating_lyrics.show()
            else:
                self.floating_lyrics.hide()
        super().changeEvent(event)
    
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
            
            /* About Page styles */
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
        self.header.shuffle_btn.setToolTip(f"Shuffle: {'On' if self.shuffle_mode else 'Off'}")
        self._update_shuffle_style()
    
    def show_metadata_panel(self):
        if not self.audio.file_path:
            QMessageBox.warning(self, "Warning", "Please load an audio file first.")
            return
        self._load_metadata_into_form()
        self.content_stack.setCurrentIndex(1)
    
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
        except:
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
    
    def open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder", "", QFileDialog.Option.ShowDirsOnly)
        if folder:
            audio_extensions = ('.mp3', '.wav', '.ogg', '.flac', '.m4a', '.wma')
            audio_files = []
            for root, dirs, files in os.walk(folder):
                for file in sorted(files):
                    if file.lower().endswith(audio_extensions):
                        audio_files.append(os.path.join(root, file))
            for fp in audio_files:
                self.playlist_panel.add_item(fp)
            if audio_files and not self.audio.file_path:
                self.load_audio(audio_files[0])
    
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
        
        self.dashboard.title_label.setText(title or file_name)
        self.dashboard.artist_label.setText(artist or "")
        self.setWindowTitle(f"Nyimbo - {file_name}")
        
        dm, ds = divmod(int(self.audio.duration), 60)
        self.dashboard.total_time.setText(f"{dm:02d}:{ds:02d}")
        
        self._load_cover_art(file_path)
        self.new_cover_data = None
        
        lrc_content = self.lyrics_engine.find_or_extract_lyrics(file_path)
        if lrc_content:
            self.lyrics_engine.load_from_string(lrc_content)
            self.statusbar.showMessage("Loaded lyrics from audio file")
        else:
            prompt = MetadataPrompt(self, file_path, artist, title)
            if prompt.exec() == MetadataPrompt.DialogCode.Accepted:
                if prompt.accepted:
                    artist, title = prompt.get_artist_title()
                    self.statusbar.showMessage(f"Searching lyrics for: {artist} - {title}")
                    lrc_content = self.lyrics_engine.download_lrc(file_path, artist, title)
                    if lrc_content:
                        self.lyrics_engine.load_from_string(lrc_content)
                        self.statusbar.showMessage("Synced lyrics downloaded and embedded!")
                    else:
                        self.dashboard.current_lyric.setText("No lyrics found online")
                else:
                    lrc_content = self.lyrics_engine.find_or_extract_lyrics(file_path)
                    if lrc_content:
                        self.lyrics_engine.load_from_string(lrc_content)
                        self.statusbar.showMessage("Imported lyrics embedded!")
                    else:
                        self.dashboard.current_lyric.setText("No lyrics found")
            else:
                self.dashboard.current_lyric.setText("No lyrics loaded")
        
        self.audio.play()
        self.timer.start()
        self.header.set_play_icon(QIcon(resource_path("assets/icons/pause.png")))
        self.content_stack.setCurrentIndex(0)
    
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
                return
        except: pass
        self.dashboard.cover_label.setPixmap(QPixmap(resource_path("assets/icons/song.png")).scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    
    def toggle_playback(self):
        if not self.audio.file_path: self.open_file(); return
        if self.audio.is_playing:
            self.audio.pause(); self.timer.stop()
            self.header.set_play_icon(QIcon(resource_path("assets/icons/play.png")))
        else:
            if self.seek_pending is not None: self.audio.seek(self.seek_pending); self.seek_pending = None
            self.audio.resume(); self.timer.start()
            self.header.set_play_icon(QIcon(resource_path("assets/icons/pause.png")))
    
    def stop_playback(self):
        self.timer.stop(); self.audio.stop()
        self.header.set_play_icon(QIcon(resource_path("assets/icons/play.png")))
        self.dashboard.progress_slider.setValue(0); self.dashboard.current_time.setText("00:00")
        self.dashboard.prev_lyric.setText(""); self.dashboard.next_lyric.setText("")
        self.seek_pending = None
    
    def skip_time(self, seconds):
        if self.audio.file_path:
            self.audio.seek(self.audio.get_position() + seconds)
            if not self.timer.isActive(): self.timer.start(); self.header.set_play_icon(QIcon(resource_path("assets/icons/pause.png")))
    
    def on_slider_pressed(self): pass
    
    def on_slider_moved(self, value):
        if self.audio.file_path and self.audio.duration > 0:
            position = (value / 1000) * self.audio.duration
            m, s = divmod(int(position), 60); self.dashboard.current_time.setText(f"{m:02d}:{s:02d}")
            self.seek_pending = position
    
    def on_slider_released(self):
        if self.seek_pending is not None and self.audio.is_playing:
            self.audio.seek(self.seek_pending); self.seek_pending = None
    
    def change_volume(self, value):
        self.audio.set_volume(value / 100)
        icons = {0: "muted", 30: "low", 70: "medium"}
        icon = "high"
        for t, n in icons.items():
            if value <= t: icon = n; break
        self.header.set_volume_icon(QIcon(resource_path(f"assets/icons/audio-volume-{icon}.png")))
    
    def change_font_size(self, size):
        self.dashboard.current_lyric.setFont(QFont("Segoe UI", size, QFont.Weight.Bold))
    
    def update_playback(self):
        if not self.audio.is_playing: return
        pos = self.audio.get_position(); pos_ms = pos * 1000
        m, s = divmod(int(pos), 60); dm, ds = divmod(int(self.audio.duration), 60)
        self.dashboard.current_time.setText(f"{m:02d}:{s:02d}")
        if self.audio.duration > 0:
            self.dashboard.progress_slider.blockSignals(True)
            self.dashboard.progress_slider.setValue(int((pos / self.audio.duration) * 1000))
            self.dashboard.progress_slider.blockSignals(False)
        if self.lyrics_engine.has_lyrics():
            current, idx = self.lyrics_engine.get_current_lyric(pos_ms)
            if current and idx >= 0:
                self.dashboard.current_lyric.setText(current)
                prev = self.lyrics_engine.get_previous(idx) or ""
                nxt = self.lyrics_engine.get_next(idx) or ""
                self.dashboard.prev_lyric.setText(prev)
                self.dashboard.next_lyric.setText(nxt)
                if self.floating_lyrics.isVisible():
                    self.floating_lyrics.update_lyrics(current, prev, nxt)
    
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls(): event.accept()
    
    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if os.path.isdir(path):
                audio_files = []
                for root, dirs, files in os.walk(path):
                    for file in sorted(files):
                        if file.lower().endswith(('.mp3', '.wav', '.ogg', '.flac', '.m4a', '.wma')):
                            audio_files.append(os.path.join(root, file))
                for fp in audio_files: self.playlist_panel.add_item(fp)
                if audio_files and not self.audio.file_path: self.load_audio(audio_files[0])
            elif path.lower().endswith(('.mp3', '.wav', '.ogg', '.flac', '.m4a')):
                self.playlist_panel.add_item(path)
                if not self.audio.file_path: self.load_audio(path)
            break

    def prev_song(self):
        """Play previous song in playlist"""
        current_row = self.playlist_panel.list_widget.currentRow()
        if current_row > 0:
            self.playlist_panel.list_widget.setCurrentRow(current_row - 1)
            item = self.playlist_panel.list_widget.currentItem()
            if item:
                self.load_audio(item.data(Qt.ItemDataRole.UserRole))

    def next_song(self):
        """Play next song in playlist"""
        current_row = self.playlist_panel.list_widget.currentRow()
        if current_row < self.playlist_panel.list_widget.count() - 1:
            self.playlist_panel.list_widget.setCurrentRow(current_row + 1)
            item = self.playlist_panel.list_widget.currentItem()
            if item:
                self.load_audio(item.data(Qt.ItemDataRole.UserRole))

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
                current_font = self.dashboard.current_lyric.font().pointSize()
                self.change_font_size(min(48, current_font + 2))
        elif event.key() == Qt.Key.Key_Minus:
            if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
                current_font = self.dashboard.current_lyric.font().pointSize()
                self.change_font_size(max(12, current_font - 2))
        else:
            super().keyPressEvent(event)
    
    
    def closeEvent(self, event):
        self.floating_lyrics.close()
        self.timer.stop()
        self.audio.cleanup()
        event.accept()
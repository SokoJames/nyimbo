from PyQt6.QtWidgets import QToolBar, QToolButton, QLabel, QSlider, QSizePolicy, QFileDialog, QMessageBox
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QFont, QIcon, QPixmap
from core.utils import resource_path


class HeaderToolbar:
    def __init__(self, parent):
        self.parent = parent
        self.toolbar = QToolBar()
        self.toolbar.setObjectName("headerToolbar")
        self.toolbar.setMovable(False)
        self.toolbar.setIconSize(QSize(20, 20))
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        
        self._setup()
    
    def _setup(self):
        # Logo image
        logo_label = QLabel()
        logo_pixmap = QPixmap(resource_path("assets/icons/logo.png"))
        if not logo_pixmap.isNull():
            logo_label.setPixmap(logo_pixmap.scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            logo_label.setText("NYIMBO")
            logo_label.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        logo_label.setStyleSheet("padding: 0 10px;")
        self.toolbar.addWidget(logo_label)
        
        # Play
        self.play_btn = QToolButton()
        self.play_btn.setIcon(QIcon(resource_path("assets/icons/play.png")))
        self.play_btn.setText("Play")
        self.play_btn.clicked.connect(self.parent.toggle_playback)
        self.toolbar.addWidget(self.play_btn)
        
        # Stop
        self.stop_btn = QToolButton()
        self.stop_btn.setIcon(QIcon(resource_path("assets/icons/stop.png")))
        self.stop_btn.setText("Stop")
        self.stop_btn.clicked.connect(self.parent.stop_playback)
        self.toolbar.addWidget(self.stop_btn)
        
        # Previous Song
        self.prev_btn = QToolButton()
        self.prev_btn.setIcon(QIcon(resource_path("assets/icons/media-skip-backward-6.png")))
        self.prev_btn.setText("Prev")
        self.prev_btn.setToolTip("Previous Song")
        self.prev_btn.clicked.connect(self.parent.prev_song)
        self.toolbar.addWidget(self.prev_btn)
        
        # Next Song
        self.next_btn = QToolButton()
        self.next_btn.setIcon(QIcon(resource_path("assets/icons/media-skip-forward-6.png")))
        self.next_btn.setText("Next")
        self.next_btn.setToolTip("Next Song")
        self.next_btn.clicked.connect(self.parent.next_song)
        self.toolbar.addWidget(self.next_btn)
        
        # Repeat
        self.repeat_btn = QToolButton()
        self.repeat_btn.setIcon(QIcon(resource_path("assets/icons/media-playlist-repeat.png")))
        self.repeat_btn.setToolTip("Repeat: Off")
        self.repeat_btn.clicked.connect(self.parent.toggle_repeat)
        self.toolbar.addWidget(self.repeat_btn)
        
        # Shuffle
        self.shuffle_btn = QToolButton()
        self.shuffle_btn.setIcon(QIcon(resource_path("assets/icons/media-playlist-shuffle.png")))
        self.shuffle_btn.setToolTip("Shuffle: Off")
        self.shuffle_btn.clicked.connect(self.parent.toggle_shuffle)
        self.toolbar.addWidget(self.shuffle_btn)
        
        # Volume
        self.volume_btn = QToolButton()
        self.volume_btn.setIcon(QIcon(resource_path("assets/icons/audio-volume-high.png")))
        self.volume_btn.setText("Vol")
        self.toolbar.addWidget(self.volume_btn)
        
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.valueChanged.connect(self.parent.change_volume)
        self.volume_slider.setFixedWidth(80)
        self.toolbar.addWidget(self.volume_slider)
        
        # Font Size
        self.font_btn = QToolButton()
        self.font_btn.setIcon(QIcon(resource_path("assets/icons/preferences-desktop-font-2.png")))
        self.font_btn.setText("Font")
        self.font_btn.setToolTip("Change lyrics font size")
        self.font_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        from PyQt6.QtWidgets import QMenu
        font_menu = QMenu(self.font_btn)
        for size in ["18", "20", "22", "24", "28", "32", "36"]:
            action = font_menu.addAction(f"{size} pt")
            action.triggered.connect(lambda checked, s=size: self.parent.change_font_size(int(s)))
        self.font_btn.setMenu(font_menu)
        self.toolbar.addWidget(self.font_btn)
        
        # View Lyrics
        self.view_lyrics_btn = QToolButton()
        self.view_lyrics_btn.setText("Lyrics")
        self.view_lyrics_btn.setIcon(QIcon(resource_path("assets/icons/view.png")))
        self.view_lyrics_btn.clicked.connect(self.parent.show_lyrics_view)
        self.toolbar.addWidget(self.view_lyrics_btn)
        
        # View Info
        self.view_info_btn = QToolButton()
        self.view_info_btn.setText("Info")
        self.view_info_btn.setIcon(QIcon(resource_path("assets/icons/configurations.png")))
        self.view_info_btn.clicked.connect(lambda: self.parent.show_metadata_panel())
        self.toolbar.addWidget(self.view_info_btn)

        # Equalizer
        self.equalizer_btn = QToolButton()
        self.equalizer_btn.setText("EQ")
        self.equalizer_btn.setIcon(QIcon(resource_path("assets/icons/view-media-playlist.png")))
        self.equalizer_btn.setToolTip("Equalizer")
        self.equalizer_btn.clicked.connect(lambda: self.parent.show_equalizer_panel())
        self.toolbar.addWidget(self.equalizer_btn)

        # Record Video
        self.record_btn = QToolButton()
        self.record_btn.setIcon(QIcon(resource_path("assets/icons/record.png")))
        self.record_btn.setText("Record")
        self.record_btn.setToolTip("Record lyrics video")
        self.record_btn.clicked.connect(self._toggle_recording)
        self.toolbar.addWidget(self.record_btn)
    
    def _toggle_recording(self):
        if self.parent.video_recorder.recording:
            # Stop recording
            self.parent.video_recorder.stop_recording()
            self.record_btn.setIcon(QIcon(resource_path("assets/icons/record.png")))
            self.record_btn.setText("Record")
            self.record_btn.setStyleSheet("")
            self.record_btn.setToolTip("Record lyrics video")
            
            # Get song title for default filename
            song_title = self.parent.dashboard.title_label.text()
            if song_title == "No track selected":
                song_title = "nyimbo_lyrics"
            safe_title = "".join(c for c in song_title if c.isalnum() or c in (' ', '-', '_')).strip()
            default_name = f"{safe_title} (Official Nyimbo Lyric Video).mp4"
            
            file_path, _ = QFileDialog.getSaveFileName(
                self.parent, "Export Lyrics Video", default_name,
                "MP4 Video (*.mp4);;All Files (*)"
            )
            if file_path:
                result = self.parent.video_recorder.export_video(
                    file_path, self.parent.audio.file_path
                )
                if result:
                    QMessageBox.information(self.parent, "Success", "Video exported successfully!")
                else:
                    QMessageBox.critical(self.parent, "Error", "Export failed. Is FFmpeg installed?")
            
            self.parent.video_recorder.cleanup()
        else:
            # Restart song and start recording
            if self.parent.audio.file_path:
                self.parent.audio.stop()
                self.parent.audio.play()
                self.parent.timer.start()
                self.parent.header.set_play_icon(QIcon(resource_path("assets/icons/pause.png")))
                
                if self.parent.video_recorder.start_recording():
                    self.record_btn.setIcon(QIcon(resource_path("assets/icons/recording.png")))
                    self.record_btn.setText("Stop")
                    self.record_btn.setStyleSheet("QToolButton { color: #e74c3c; }")
                    self.record_btn.setToolTip("Stop recording")
    
    def get_toolbar(self):
        return self.toolbar
    
    def set_play_icon(self, icon):
        self.play_btn.setIcon(icon)
    
    def set_volume_icon(self, icon):
        self.volume_btn.setIcon(icon)
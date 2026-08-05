from PyQt6.QtWidgets import QToolBar, QToolButton, QLabel, QSlider, QSizePolicy, QStyle
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QFont, QIcon, QPixmap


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
        logo_pixmap = QPixmap("assets/icons/logo.png")
        if not logo_pixmap.isNull():
            logo_label.setPixmap(logo_pixmap.scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            logo_label.setText("NYIMBO")
            logo_label.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        logo_label.setStyleSheet("padding: 0 10px;")
        self.toolbar.addWidget(logo_label)
        self.toolbar.addSeparator()
        
        # Play
        self.play_btn = QToolButton()
        self.play_btn.setIcon(QIcon("assets/icons/play.png"))
        self.play_btn.setText("Play")
        self.play_btn.clicked.connect(self.parent.toggle_playback)
        self.toolbar.addWidget(self.play_btn)
        
        # Stop
        self.stop_btn = QToolButton()
        self.stop_btn.setIcon(QIcon("assets/icons/stop.png"))
        self.stop_btn.setText("Stop")
        self.stop_btn.clicked.connect(self.parent.stop_playback)
        self.toolbar.addWidget(self.stop_btn)
        
        # Previous
        self.prev_btn = QToolButton()
        self.prev_btn.setIcon(self.parent.style().standardIcon(QStyle.StandardPixmap.SP_MediaSkipBackward))
        self.prev_btn.setText("Prev")
        self.prev_btn.clicked.connect(lambda: self.parent.skip_time(-10))
        self.toolbar.addWidget(self.prev_btn)
        
        # Next
        self.next_btn = QToolButton()
        self.next_btn.setIcon(self.parent.style().standardIcon(QStyle.StandardPixmap.SP_MediaSkipForward))
        self.next_btn.setText("Next")
        self.next_btn.clicked.connect(lambda: self.parent.skip_time(10))
        self.toolbar.addWidget(self.next_btn)
        
        self.toolbar.addSeparator()
        
        # Repeat
        self.repeat_btn = QToolButton()
        self.repeat_btn.setIcon(QIcon("assets/icons/media-playlist-repeat.png"))
        self.repeat_btn.setToolTip("Repeat: Off")
        self.repeat_btn.clicked.connect(self.parent.toggle_repeat)
        self.toolbar.addWidget(self.repeat_btn)
        
        # Shuffle
        self.shuffle_btn = QToolButton()
        self.shuffle_btn.setIcon(QIcon("assets/icons/media-playlist-shuffle.png"))
        self.shuffle_btn.setToolTip("Shuffle: Off")
        self.shuffle_btn.clicked.connect(self.parent.toggle_shuffle)
        self.toolbar.addWidget(self.shuffle_btn)
        
        self.toolbar.addSeparator()
        
        # Volume
        self.volume_btn = QToolButton()
        self.volume_btn.setIcon(QIcon("assets/icons/audio-volume-high.png"))
        self.volume_btn.setText("Vol")
        self.toolbar.addWidget(self.volume_btn)
        
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.valueChanged.connect(self.parent.change_volume)
        self.volume_slider.setFixedWidth(80)
        self.toolbar.addWidget(self.volume_slider)
        
        self.toolbar.addSeparator()
        
        # View Lyrics
        self.view_lyrics_btn = QToolButton()
        self.view_lyrics_btn.setText("Lyrics")
        self.view_lyrics_btn.setIcon(QIcon("assets/icons/view.png"))
        self.view_lyrics_btn.clicked.connect(lambda: self.parent.content_stack.setCurrentIndex(0))
        self.toolbar.addWidget(self.view_lyrics_btn)
        
        # View Info
        self.view_info_btn = QToolButton()
        self.view_info_btn.setText("Info")
        self.view_info_btn.setIcon(QIcon("assets/icons/configurations.png"))
        self.view_info_btn.clicked.connect(lambda: self.parent.show_metadata_panel())
        self.toolbar.addWidget(self.view_info_btn)
        
        self.toolbar.addSeparator()
        
        # Track info
        self.track_info = QLabel("No track loaded")
        self.track_info.setFont(QFont("Segoe UI", 10))
        self.track_info.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.toolbar.addWidget(self.track_info)
        
        # Time display
        self.time_label = QLabel("--:-- / --:--")
        self.time_label.setFont(QFont("Segoe UI", 10))
        self.toolbar.addWidget(self.time_label)
    
    def get_toolbar(self):
        return self.toolbar
    
    def set_play_icon(self, icon):
        self.play_btn.setIcon(icon)
    
    def set_volume_icon(self, icon):
        self.volume_btn.setIcon(icon)
    
    def set_track_info(self, text):
        self.track_info.setText(text)
    
    def set_time(self, text):
        self.time_label.setText(text)
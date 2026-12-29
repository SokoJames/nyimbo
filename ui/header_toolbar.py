from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QWidget,
    QToolButton, QLabel, QSlider, QMessageBox, QSizePolicy,
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QFont
from core.utils import (
    app_logo_path,
    high_quality_cover_pixmap,
    high_quality_icon,
    resource_path,
)


class HeaderToolbar:
    """Full-width bottom media player bar holding track info, centered
    transport + compact seek bar, and volume/tools."""

    def __init__(self, parent):
        self.parent = parent
        self.toolbar = QFrame()
        self.toolbar.setObjectName("playerBar")
        self.toolbar.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self._icon_size = QSize(18, 18)
        self._hero_icon_size = QSize(20, 20)
        self._progress_slot_layout = None
        self._track_info_layout = None
        self._controls_divider = None

        self._setup()

    def _make_icon_button(self, icon_name, tooltip, callback, size=34, icon_size=None, obj_name="playerIconBtn"):
        btn = QToolButton()
        btn.setObjectName(obj_name)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setIcon(self.icon(icon_name, size=(icon_size or self._icon_size).width()))
        btn.setIconSize(icon_size or self._icon_size)
        btn.setFixedSize(size, size)
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if callback is not None:
            btn.clicked.connect(callback)
        return btn

    def _setup(self):
        root = QVBoxLayout(self.toolbar)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Row 1: Progress / spectrum bar aligned flush with the controls below
        self._progress_slot = QWidget()
        self._progress_slot.setObjectName("playerProgressSlot")
        self._progress_slot_layout = QHBoxLayout(self._progress_slot)
        self._progress_slot_layout.setContentsMargins(0, 0, 0, 0)
        self._progress_slot_layout.setSpacing(0)
        root.addWidget(self._progress_slot)

        # Row 2: 3-column aligned controls row (Track Info | Transport | Volume + Tools)
        controls_row = QWidget()
        controls_row.setObjectName("playerControlsRow")
        grid = QGridLayout(controls_row)
        grid.setContentsMargins(16, 4, 16, 10)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(0)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 0)
        grid.setColumnStretch(2, 1)

        # Left zone: Now Playing (dashboard cover/title/artist get docked here)
        self._track_info_container = QWidget()
        self._track_info_container.setObjectName("playerTrackInfo")
        self._track_info_container.setMinimumWidth(140)
        self._track_info_container.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        self._track_info_layout = QHBoxLayout(self._track_info_container)
        self._track_info_layout.setContentsMargins(0, 0, 0, 0)
        self._track_info_layout.setSpacing(12)

        # Fallback logo placeholder shown until dashboard widgets attach
        self._logo_label = QLabel()
        self._logo_label.setFixedSize(44, 44)
        self._logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_pixmap = high_quality_cover_pixmap(
            app_logo_path(),
            30,
            30,
            dpr=self._logo_label.devicePixelRatioF(),
        )
        if not logo_pixmap.isNull():
            self._logo_label.setPixmap(logo_pixmap)
        else:
            self._logo_label.setText("N")
            self._logo_label.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        self._track_info_layout.addWidget(self._logo_label)
        grid.addWidget(
            self._track_info_container,
            0, 0,
            alignment=Qt.AlignmentFlag.AlignVCenter,
        )

        # Center zone: Transport controls centered on the same axis as track info & tools
        transport = QWidget()
        transport.setObjectName("playerTransport")
        transport_layout = QHBoxLayout(transport)
        transport_layout.setContentsMargins(0, 0, 0, 0)
        transport_layout.setSpacing(6)

        self.shuffle_btn = self._make_icon_button(
            "media-playlist-shuffle.png",
            "Shuffle: Off",
            self.parent.toggle_shuffle,
            size=32,
        )
        self.prev_btn = self._make_icon_button(
            "media-skip-backward-6.png",
            "Previous Song",
            self.parent.prev_song,
            size=32,
        )
        self.play_btn = self._make_icon_button(
            "play.png",
            "Play / Pause",
            self.parent.toggle_playback,
            size=36,
            icon_size=self._hero_icon_size,
            obj_name="playerPlayBtn",
        )
        self.next_btn = self._make_icon_button(
            "media-skip-forward-6.png",
            "Next Song",
            self.parent.next_song,
            size=32,
        )
        self.repeat_btn = self._make_icon_button(
            "media-playlist-repeat.png",
            "Repeat: Off",
            self.parent.toggle_repeat,
            size=32,
        )
        self.stop_btn = self._make_icon_button(
            "stop.png",
            "Stop",
            self.parent.stop_playback,
            size=32,
            icon_size=QSize(15, 15),
        )

        transport_layout.addWidget(self.shuffle_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addWidget(self.prev_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addSpacing(2)
        transport_layout.addWidget(self.play_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addSpacing(2)
        transport_layout.addWidget(self.next_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addWidget(self.repeat_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addWidget(self.stop_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(
            transport,
            0, 1,
            alignment=Qt.AlignmentFlag.AlignCenter,
        )

        # Right zone: Volume + tools (Lyrics, Metadata, EQ, YouTube, Record)
        right = QWidget()
        right.setObjectName("playerRightControls")
        right_layout = QHBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(3)

        self.volume_btn = self._make_icon_button(
            "audio-volume-high.png",
            "Volume",
            None,
            size=30,
        )

        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("playerVolumeSlider")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.setFixedWidth(74)
        self.volume_slider.setToolTip("Volume")
        self.volume_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.volume_slider.valueChanged.connect(self.parent.change_volume)

        self._controls_divider = QFrame()
        self._controls_divider.setObjectName("playerDivider")
        self._controls_divider.setFixedSize(1, 18)

        self.view_lyrics_btn = self._make_icon_button(
            "view.png",
            "Lyrics",
            self.parent.show_lyrics_view,
            size=30,
        )
        # Keep text value for MainWindow's Lyrics/Video toggle check
        self.view_lyrics_btn.setText("Lyrics")

        self.view_info_btn = self._make_icon_button(
            "metadata.png",
            "Metadata",
            lambda: self.parent.show_metadata_panel(),
            size=30,
        )
        self.equalizer_btn = self._make_icon_button(
            "view-media-equalizer.png",
            "Equalizer",
            lambda: self.parent.show_equalizer_panel(),
            size=30,
        )
        self.youtube_btn = self._make_icon_button(
            "YouTube.png",
            "Connect to YouTube or upload a video",
            self.parent.show_youtube_menu,
            size=30,
        )
        self.record_btn = self._make_icon_button(
            "record.png",
            "Record lyrics video",
            self._toggle_recording,
            size=30,
        )
        self.record_btn.setText("Record")

        right_layout.addWidget(self.volume_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        right_layout.addWidget(self.volume_slider, alignment=Qt.AlignmentFlag.AlignVCenter)
        right_layout.addSpacing(5)
        right_layout.addWidget(self._controls_divider, alignment=Qt.AlignmentFlag.AlignVCenter)
        right_layout.addSpacing(5)
        right_layout.addWidget(self.view_lyrics_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        right_layout.addWidget(self.view_info_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        right_layout.addWidget(self.equalizer_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        right_layout.addWidget(self.youtube_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        right_layout.addWidget(self.record_btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        grid.addWidget(
            right,
            0, 2,
            alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )

        root.addWidget(controls_row)

    def attach_dashboard_widgets(self, dashboard):
        """Dock the dashboard's progress bar into Row 1 (flush with the panel
        edges) and track info into Row 2's left zone."""
        # Move progress bar into Row 1, aligned edge-to-edge with Row 2
        progress_frame = dashboard.progress_frame
        prog_layout = progress_frame.layout()
        if prog_layout is not None:
            prog_layout.setContentsMargins(16, 6, 16, 2)
            prog_layout.setSpacing(10)
        progress_frame.setMaximumHeight(34)
        progress_frame.setMinimumHeight(30)
        dashboard.progress_slider.setFixedHeight(24)
        dashboard.current_time.setFont(QFont("Segoe UI", 9))
        dashboard.total_time.setFont(QFont("Segoe UI", 9))
        dashboard.current_time.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        dashboard.total_time.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        dashboard.current_time.setFixedWidth(46)
        dashboard.total_time.setFixedWidth(46)
        self._progress_slot_layout.addWidget(progress_frame)
        progress_frame.show()

        # Replace placeholder logo with the live cover/title/artist widgets
        if self._logo_label is not None:
            self._track_info_layout.removeWidget(self._logo_label)
            self._logo_label.deleteLater()
            self._logo_label = None

        dashboard.cover_label.setFixedSize(44, 44)
        dashboard.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_logo = high_quality_cover_pixmap(
            app_logo_path(),
            30,
            30,
            dpr=dashboard.cover_label.devicePixelRatioF(),
        )
        if not idle_logo.isNull():
            dashboard.cover_label.setPixmap(idle_logo)

        dashboard.title_label.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        dashboard.artist_label.setFont(QFont("Segoe UI", 9))

        details = QWidget()
        details.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        details_layout = QVBoxLayout(details)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.setSpacing(2)
        details_layout.addWidget(dashboard.title_label)
        details_layout.addWidget(dashboard.artist_label)

        self._track_info_layout.addWidget(
            dashboard.cover_label,
            alignment=Qt.AlignmentFlag.AlignVCenter,
        )
        self._track_info_layout.addWidget(
            details,
            1,
            alignment=Qt.AlignmentFlag.AlignVCenter,
        )

        dashboard.mark_player_bar_attached()

    def _toggle_recording(self):
        if self.parent.video_recorder.recording:
            recording_stopped = self.parent.video_recorder.stop_recording()
            self.parent._update_playback_timer_rate()
            self.record_btn.setIcon(self.icon("record.png"))
            self.record_btn.setText("Record")
            self.record_btn.setStyleSheet("")
            self.record_btn.setToolTip("Record lyrics video")
            if not recording_stopped:
                QMessageBox.critical(
                    self.parent,
                    "Recording failed",
                    "The recording could not be finalized:\n"
                    f"{self.parent.video_recorder.last_error}",
                )
                return

            song_title = self.parent.dashboard.title_label.text()
            self.parent._prompt_after_recording(song_title, automatic=False)
        else:
            if not self.parent.audio.file_path:
                QMessageBox.warning(
                    self.parent,
                    "No track loaded",
                    "Please load an audio file before recording a lyrics video.",
                )
                return
            self.parent.show_video_templates()

    def get_toolbar(self):
        return self.toolbar

    def icon(self, filename, size=None):
        path = resource_path(f"assets/icons/{filename}")
        dim = int(size or self._icon_size.width())
        return high_quality_icon(
            path,
            dim,
            dim,
            dpr=self.toolbar.devicePixelRatioF(),
        )

    def set_play_icon(self, icon):
        self.play_btn.setIcon(icon)

    def set_volume_icon(self, icon):
        self.volume_btn.setIcon(icon)

    def set_video_mode(self, is_video: bool):
        """Hide audio-only controls during video playback."""
        audio_only = not bool(is_video)
        self.view_lyrics_btn.setVisible(audio_only)
        self.view_info_btn.setVisible(audio_only)
        self.equalizer_btn.setVisible(audio_only)
        self.record_btn.setVisible(audio_only)

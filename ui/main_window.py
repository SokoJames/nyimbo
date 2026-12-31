import base64
import hashlib
import os
import re
import shutil
import sys
import tempfile
import time
from PyQt6.QtWidgets import (
    QMainWindow, QDialog, QWidget, QVBoxLayout, QSplitter,
    QFileDialog, QMenuBar, QMenu, QStatusBar,
    QMessageBox, QProgressDialog
)
from PyQt6.QtCore import (
    Qt, QDate, QObject, QPoint, QRunnable, QTimer, QSettings, QThreadPool, QStandardPaths, QUrl, pyqtSignal, pyqtSlot,
)
from PyQt6.QtGui import QAction, QDesktopServices, QFont, QGuiApplication, QIcon, QPixmap

import miniaudio
from mutagen import File as MutagenFile
from mutagen.mp3 import MP3
from mutagen.id3 import (
    ID3, TIT2, TPE1, TPE2, TALB, TDRC, TCON, TRCK, COMM, APIC, TXXX,
)
from mutagen.flac import FLAC, Picture
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE

from core.audio_engine import AudioDecodeWorker, AudioEngine
from core.media_library import MEDIA_EXTENSIONS
from core.video_engine import VideoEngine
from core.lyrics_engine import LyricsEngine
from core.lyrics_worker import LyricsFetchWorker
from core.sync_engine import WordAlignmentWorker
from core.updater import (
    GITHUB_RELEASES_PAGE_URL,
    UpdateCheckWorker,
    UpdateDownloadWorker,
    launch_downloaded_update,
    select_release_asset,
)
from core.utils import build_app_icon, get_app_version, high_quality_cover_pixmap, resource_path
from core.windows_integration import (
    WindowsTaskbarToolbar,
    refresh_window_taskbar_icon,
)
from config.themes import get_theme
from config.youtube import (
    YOUTUBE_OAUTH_CLIENT_JSON_PATH,
    get_youtube_oauth_client_config,
    is_placeholder_oauth_client_json,
)
from ui.header_toolbar import HeaderToolbar
from ui.playlist_panel import PlaylistPanel
from ui.dashboard_panel import DashboardPanel
from ui.video_widget import VideoWidget
from ui.floating_video import FloatingVideoWindow
from ui.about_dialog import AboutPage
from ui.metadata_prompt import MetadataPrompt
from ui.lyrics_sync_dialog import LyricsSyncDialog, LyricsTimingDialog
from ui.loop_section_dialog import LoopSectionDialog, format_timestamp
from ui.floating_lyrics import FloatingLyrics
from ui.equalizer_panel import EqualizerPanel
from ui.youtube_upload_dialog import YouTubeUploadDialog
from core.video_recorder import VideoExportWorker, VideoRecorder
from core.equalizer import EQ_PRESETS
from core.youtube_uploader import YouTubeUploadWorker
from core.video_templates import VIDEO_TEMPLATES, DEFAULT_TEMPLATE_ID


class _VideoLyricsExtractSignals(QObject):
    completed = pyqtSignal(int, str, object)


class _VideoLyricsExtractWorker(QRunnable):
    def __init__(self, request_id, file_path):
        super().__init__()
        self.request_id = request_id
        self.file_path = file_path
        self.signals = _VideoLyricsExtractSignals()

    def run(self):
        content = None
        try:
            content = LyricsEngine().find_or_extract_lyrics(
                self.file_path, allow_subprocess=True
            )
        except Exception:
            content = None
        self.signals.completed.emit(self.request_id, self.file_path, content)


class MainWindow(QMainWindow):
    PLAYBACK_TIMER_INTERVAL_MS = 30
    VIDEO_POPOUT_TIMER_INTERVAL_MS = 100
    BACKGROUND_TIMER_INTERVAL_MS = 100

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
        self._loop_start = None
        self._loop_end = None
        self._loop_adjusting = False
        self._last_loop_preview_seek = 0.0
        self.seek_pending = None
        self._lyrics_worker = None
        self._lyrics_workers = set()
        self._lyrics_pending_fetch = None
        self._word_alignment_worker = None
        self._pending_word_alignment = None
        self._lyrics_sync_active = False
        self._lyrics_sync_song_finished = False
        self._song_finish_guard = False
        self._shuffle_bag = []
        self._is_video_mode = False
        self._audio_loaded = False
        self._audio_loading = False
        self._current_media_path = None
        self._current_artist = ""
        self._current_title = ""
        self._current_primary_artist = ""
        self._current_secondary_artists = []
        self._current_featured_artists = []
        self._floating_video_window = None
        self._main_hidden_for_video_popout = False
        self._sync_offset = 0.0  # Fine-tuning offset for A/V sync
        self._video_started = False
        self._audio_started = False
        self._audio_load_generation = 0
        self._audio_load_workers = {}
        self._taskbar_icon_refreshed = False
        self._taskbar_toolbar = WindowsTaskbarToolbar()
        self._last_total_time_text = "00:00"
        self._last_current_time_text = "00:00"
        self._last_slider_value = 0
        self._pending_restore_position = None
        self._last_video_caption = None
        self._app_active = True
        self._video_lyrics_workers = {}
        app = QGuiApplication.instance()
        if app is not None:
            self._app_active = (
                app.applicationState() == Qt.ApplicationState.ApplicationActive
            )
            app.applicationStateChanged.connect(self._on_application_state_changed)
        
        self.settings = QSettings("Nyimbo", "Nyimbo")
        self._saved_lyric_font_size = (
            self.settings.value("lyrics/font_size", type=int)
            if self.settings.contains("lyrics/font_size")
            else None
        )
        self.floating_lyrics = FloatingLyrics(self)
        self.about_page = AboutPage(self)
        
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_playback)
        self.timer.setInterval(self.PLAYBACK_TIMER_INTERVAL_MS)
        
        self.header = HeaderToolbar(self)
        self.playlist_panel = PlaylistPanel(self)
        self.dashboard = DashboardPanel(self)
        if self._saved_lyric_font_size is not None:
            self.dashboard.set_configured_lyric_font_size(
                max(12, min(48, self._saved_lyric_font_size))
            )
        saved_template = self.settings.value(
            "dashboard/template_id", "", type=str
        )
        self._dashboard_template_id = (
            saved_template
            if saved_template in {t["id"] for t in VIDEO_TEMPLATES}
            else ""
        )
        self.dashboard.set_template(self._dashboard_template_id)
        self.equalizer_panel = EqualizerPanel(self)
        self._video_captions_enabled = self.settings.value(
            "video/captions_enabled", True, type=bool
        )
        self.video_widget = VideoWidget()
        self.video_widget.set_captions_enabled(self._video_captions_enabled)
        self.video_widget.popout_requested.connect(self.toggle_video_popout)
        self.video_widget.fullscreen_requested.connect(self.toggle_video_fullscreen)
        self.video_widget.edit_lyrics_requested.connect(self.upload_and_sync_lyrics)
        self.video_widget.captions_toggled.connect(self._on_video_captions_toggled)
        self.video_engine.set_video_output(self.video_widget.video_surface)
        self._word_alignment_pool = QThreadPool(self)
        self._word_alignment_pool.setMaxThreadCount(1)
        self._audio_load_pool = QThreadPool(self)
        self._audio_load_pool.setMaxThreadCount(2)
        self._youtube_pool = QThreadPool(self)
        self._youtube_pool.setMaxThreadCount(1)
        self._youtube_worker = None
        self._youtube_action = ""
        self._youtube_progress_dialog = None
        self._youtube_cleanup_video_path = None
        self._pending_youtube_upload = None
        self._youtube_token_path = os.path.join(
            QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.AppDataLocation
            ) or os.path.expanduser("~"),
            "youtube_token.json",
        )
        if os.path.isfile(self._youtube_token_path):
            channel_title = self.settings.value(
                "youtube/channel_title", "", type=str
            )
            self._update_youtube_account_tooltip(
                f"YouTube channel connected: {channel_title}"
                if channel_title
                else "YouTube channel connected"
            )
        
        self.setup_ui()
        self.setup_menubar()
        self.setup_statusbar()
        
        # Connect video engine signals
        self.video_engine.video_finished.connect(self._on_video_finished)
        self.video_engine.position_changed.connect(self._on_video_position_changed)
        self.video_engine.duration_changed.connect(self._on_video_duration_changed)
        self.video_engine.error_occurred.connect(self._on_video_error)
        self.video_engine.spectrum_changed.connect(
            self._on_video_spectrum_changed
        )
        
        self.setAcceptDrops(True)
        self._restore_session()
        self.apply_theme()

        self.video_recorder = VideoRecorder(self)
        self._video_export_worker = None
        self._video_export_title = ""
        self._video_export_automatic = False
        self._video_export_progress_dialog = None
        self._update_check_worker = None
        self._update_download_worker = None
        self._update_progress_dialog = None
        self._update_check_timer = QTimer(self)
        self._update_check_timer.setSingleShot(True)
        self._update_check_timer.timeout.connect(self.check_for_updates_silently)
        self._update_check_timer.start(3000)
        QTimer.singleShot(50, self.playlist_panel.start_library_scan)
    
    def setup_ui(self):
        self.setWindowTitle("Nyimbo")
        if self.windowIcon().isNull():
            app_icon = build_app_icon()
            if not app_icon.isNull():
                self.setWindowIcon(app_icon)
        self.setMinimumSize(1000, 600)
        self.resize(1100, 650)
        
        central = QWidget()
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        splitter.addWidget(self.playlist_panel.get_frame())
        splitter.addWidget(self.dashboard.get_frame())
        splitter.setSizes([250, 750])

        main_layout.addWidget(splitter, 1)
        self.header.attach_dashboard_widgets(self.dashboard)
        self.dashboard.attach_player_bar(self.header.get_toolbar())
        
        self.content_stack = self.dashboard.get_stack()
        self.content_stack.insertWidget(1, self.video_widget)
        self.content_stack.addWidget(self.about_page)
        self.content_stack.addWidget(self.equalizer_panel.get_page())
        self.content_stack.addWidget(
            self.dashboard.get_video_templates_page()
        )
        self._wire_equalizer()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocus()
    
    def setup_menubar(self):
        menubar = self.menuBar()
        
        media_menu = menubar.addMenu("Media")
        
        open_action = QAction(self.header.icon("file.png"), "Open File...", media_menu)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.open_file)
        media_menu.addAction(open_action)
        
        open_folder_action = QAction(self.header.icon("folder-music.png"), "Open Folder...", media_menu)
        open_folder_action.setShortcut("Ctrl+Shift+O")
        open_folder_action.triggered.connect(self.open_folder)
        media_menu.addAction(open_folder_action)
        
        media_menu.addSeparator()
        
        open_video_action = QAction(self.header.icon("video.png"), "Open Video...", media_menu)
        open_video_action.setShortcut("Ctrl+V")
        open_video_action.triggered.connect(self.open_video_file)
        media_menu.addAction(open_video_action)
        
        media_menu.addSeparator()
        
        open_lrc_action = QAction(self.header.icon("lyrics.png"), "Import Lyrics...", media_menu)
        open_lrc_action.setShortcut("Ctrl+L")
        open_lrc_action.triggered.connect(self.open_lrc_file)
        media_menu.addAction(open_lrc_action)
        
        media_menu.addSeparator()
        
        quit_action = QAction(self.header.icon("exit.png"), "Quit", media_menu)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        media_menu.addAction(quit_action)
        
        playback_menu = menubar.addMenu("Playback")
        
        play_action = QAction(self.header.icon("play.png"), "Play/Pause", playback_menu)
        play_action.setShortcut("Space")
        play_action.triggered.connect(self.toggle_playback)
        playback_menu.addAction(play_action)
        
        stop_action = QAction(self.header.icon("stop.png"), "Stop", playback_menu)
        stop_action.triggered.connect(self.stop_playback)
        playback_menu.addAction(stop_action)
        
        playback_menu.addSeparator()
        
        prev_song_action = QAction(self.header.icon("media-skip-backward-6.png"), "Previous Song", playback_menu)
        prev_song_action.setShortcut("P")
        prev_song_action.triggered.connect(self.prev_song)
        playback_menu.addAction(prev_song_action)

        next_song_action = QAction(self.header.icon("media-skip-forward-6.png"), "Next Song", playback_menu)
        next_song_action.setShortcut("N")
        next_song_action.triggered.connect(self.next_song)
        playback_menu.addAction(next_song_action)

        playback_menu.addSeparator()

        self.loop_section_action = QAction("Toggle Section Loop (A-B)", playback_menu)
        self.loop_section_action.setShortcut("Ctrl+B")
        self.loop_section_action.triggered.connect(self.toggle_loop_section)
        playback_menu.addAction(self.loop_section_action)

        self.set_loop_a_action = QAction("Set Loop Start (A)", playback_menu)
        self.set_loop_a_action.setShortcut("Ctrl+[")
        self.set_loop_a_action.triggered.connect(self.set_loop_start_now)
        playback_menu.addAction(self.set_loop_a_action)

        self.set_loop_b_action = QAction("Set Loop End (B)", playback_menu)
        self.set_loop_b_action.setShortcut("Ctrl+]")
        self.set_loop_b_action.triggered.connect(self.set_loop_end_now)
        playback_menu.addAction(self.set_loop_b_action)

        self.clear_loop_action = QAction("Clear Section Loop", playback_menu)
        self.clear_loop_action.setShortcut("Ctrl+Shift+B")
        self.clear_loop_action.setEnabled(False)
        self.clear_loop_action.triggered.connect(lambda: self.clear_loop_section())
        playback_menu.addAction(self.clear_loop_action)
        
        view_menu = menubar.addMenu("View")
        
        self.theme_action = QAction(self.header.icon("theme.png"), "Switch to Light Mode", view_menu)
        self.theme_action.setShortcut("Ctrl+T")
        self.theme_action.triggered.connect(self.toggle_theme)
        view_menu.addAction(self.theme_action)


        help_menu = menubar.addMenu("Help")

        check_updates_action = QAction(
            self.header.icon("update.png"), "Check for Updates...", help_menu
        )
        check_updates_action.triggered.connect(lambda: self.check_for_updates(manual=True))
        help_menu.addAction(check_updates_action)

        about_action = QAction(self.header.icon("about.png"), "About", help_menu)
        about_action.triggered.connect(self.show_about_page)
        help_menu.addAction(about_action)

        self.connected_accounts_menu = menubar.addMenu("Connected Accounts")
        self.youtube_account_menu = self.connected_accounts_menu.addMenu(
            self.header.icon("YouTube.png"), "YouTube"
        )
        self.youtube_account_menu.aboutToShow.connect(self._populate_youtube_menu)
    
    def setup_statusbar(self):
        self.statusbar = QStatusBar()
        self.setStatusBar(self.statusbar)
        self.statusbar.hide()

    def _show_status_message(self, message: str, timeout_ms: int = 0):
        bar = self.statusBar()
        if bar is not None:
            bar.showMessage(message, timeout_ms)

    def check_for_updates_silently(self):
        self.check_for_updates(manual=False)

    def check_for_updates(self, manual: bool = True):
        if (
            self._update_check_worker is not None
            and self._update_check_worker.isRunning()
        ):
            if manual:
                self._show_status_message("Already checking for updates...", 5000)
            return
        if (
            self._update_download_worker is not None
            and self._update_download_worker.isRunning()
        ):
            if manual:
                self._show_status_message("An update download is already in progress.", 5000)
            return

        if manual:
            self._show_status_message("Checking GitHub releases for updates...", 5000)
        worker = UpdateCheckWorker(get_app_version(), manual=manual, parent=self)
        self._update_check_worker = worker
        worker.check_finished.connect(self._on_update_check_finished)
        worker.start()

    @pyqtSlot(bool, object, str)
    def _on_update_check_finished(self, manual, release, error):
        worker = self._update_check_worker
        self._update_check_worker = None
        if worker is not None:
            worker.wait()
            worker.deleteLater()

        if error:
            if manual:
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Icon.Warning)
                box.setWindowTitle("Update Check Failed")
                box.setText(
                    "Could not check GitHub releases for updates.\n\n"
                    f"Details: {error}"
                )
                open_btn = box.addButton(
                    "Open Releases Page", QMessageBox.ButtonRole.ActionRole
                )
                box.addButton(QMessageBox.StandardButton.Ok)
                box.exec()
                if box.clickedButton() == open_btn:
                    QDesktopServices.openUrl(QUrl(GITHUB_RELEASES_PAGE_URL))
            return

        if not release:
            if manual:
                self._show_status_message(
                    f"Nyimbo v{get_app_version()} is up to date.", 8000
                )
                QMessageBox.information(
                    self,
                    "Up to Date",
                    f"You are already using the latest version of Nyimbo (v{get_app_version()}).",
                )
            return

        skipped = self.settings.value("updates/skipped_version", "", type=str)
        if not manual and skipped and skipped == release["version"]:
            return

        self._prompt_update_available(release, manual=manual)

    def _prompt_update_available(self, release: dict, manual: bool = False):
        current = get_app_version()
        latest = release.get("version") or release.get("tag_name") or ""
        notes = (release.get("body") or "").strip()
        if len(notes) > 600:
            notes = notes[:600].rstrip() + "..."

        asset = select_release_asset(release.get("assets") or [])
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Update Available")
        summary = (
            f"A new version of Nyimbo is available!\n\n"
            f"Current version: v{current}\n"
            f"Latest version: v{latest}"
        )
        if notes:
            summary += f"\n\nRelease notes:\n{notes}"
        box.setText(summary)

        download_btn = None
        if asset is not None:
            download_btn = box.addButton(
                "Download & Install", QMessageBox.ButtonRole.AcceptRole
            )
        view_btn = box.addButton(
            "View on GitHub", QMessageBox.ButtonRole.ActionRole
        )
        skip_btn = None
        if not manual:
            skip_btn = box.addButton(
                "Skip This Version", QMessageBox.ButtonRole.DestructiveRole
            )
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.exec()

        clicked = box.clickedButton()
        if download_btn is not None and clicked == download_btn:
            self._start_update_download(asset, latest)
        elif clicked == view_btn:
            QDesktopServices.openUrl(
                QUrl(release.get("html_url") or GITHUB_RELEASES_PAGE_URL)
            )
        elif skip_btn is not None and clicked == skip_btn:
            self.settings.setValue("updates/skipped_version", latest)

    def _start_update_download(self, asset: dict, version_str: str):
        if (
            self._update_download_worker is not None
            and self._update_download_worker.isRunning()
        ):
            return
        self._show_status_message(f"Downloading Nyimbo v{version_str}...")
        worker = UpdateDownloadWorker(
            asset["url"],
            asset["name"],
            expected_sha256=asset.get("digest") or "",
            parent=self,
        )
        self._update_download_worker = worker
        progress = QProgressDialog(
            f"Downloading Nyimbo v{version_str}...",
            "Cancel",
            0,
            100,
            self,
        )
        progress.setWindowTitle("Downloading Update")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.canceled.connect(worker.cancel)
        progress.show()
        self._update_progress_dialog = progress

        worker.download_progress.connect(self._on_update_download_progress)
        worker.download_finished.connect(self._on_update_download_finished)
        worker.start()

    @pyqtSlot(int, int)
    def _on_update_download_progress(self, downloaded, total):
        dialog = self._update_progress_dialog
        if dialog is None:
            return
        if total > 0:
            dialog.setRange(0, 100)
            dialog.setValue(min(100, int(downloaded * 100 / total)))
        else:
            dialog.setRange(0, 0)

    @pyqtSlot(bool, str)
    def _on_update_download_finished(self, succeeded, result):
        worker = self._update_download_worker
        self._update_download_worker = None
        dialog = self._update_progress_dialog
        self._update_progress_dialog = None
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()
        if worker is not None:
            worker.wait()
            worker.deleteLater()

        if not succeeded:
            self._show_status_message("Update download failed.", 8000)
            if "canceled" not in result.lower():
                QMessageBox.warning(
                    self,
                    "Update Download Failed",
                    f"Could not download the update:\n{result}",
                )
            return

        try:
            launched, should_quit = launch_downloaded_update(result)
        except OSError as exc:
            launched, should_quit = False, False
            QMessageBox.warning(
                self,
                "Update Ready",
                f"Update downloaded to:\n{result}\n\nCould not launch automatically: {exc}",
            )
            return

        if should_quit:
            self.close()
            return
        if launched:
            self._show_status_message(f"Update downloaded to: {result}", 15000)
            QMessageBox.information(
                self,
                "Update Downloaded",
                f"The update was downloaded to:\n{result}",
            )
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(result))
    
    def show_about_page(self):
        self.about_page.apply_theme()
        self.content_stack.setCurrentIndex(3)
    
    def _sync_floating_lyrics_visibility(self):
        """Show lyrics while media plays behind the main or pop-out window."""
        is_playing = self.audio.is_playing or self.video_engine.is_playing
        hidden_with_video = (
            self.isHidden()
            and self._floating_video_window is not None
            and self._floating_video_window.isVisible()
        )
        if (self.isMinimized() or hidden_with_video) and is_playing:
            if (
                self._is_video_mode
                and self._floating_video_window is not None
                and self._floating_video_window.isVisible()
            ):
                self._floating_video_window._force_show_unminimized()
                self.floating_lyrics.hide()
                return
            if not self.floating_lyrics.isVisible():
                self.floating_lyrics._force_show_unminimized()
            else:
                self.floating_lyrics.raise_()
        else:
            self.floating_lyrics.hide()

    def _is_ui_actively_visible(self):
        return (
            not self.isMinimized()
            and self.isVisible()
            and self._app_active
        )

    def _on_application_state_changed(self, state):
        self._app_active = (state == Qt.ApplicationState.ApplicationActive)
        self._update_playback_timer_rate()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            self._update_playback_timer_rate()
            QTimer.singleShot(0, self._sync_floating_lyrics_visibility)

    def hideEvent(self, event):
        # Fallback trigger: on some WMs minimizing under XWayland fires a
        # hide/unmap without ever flipping WindowStateChange the way Qt
        # expects, so we also re-check visibility here.
        super().hideEvent(event)
        QTimer.singleShot(0, self._sync_floating_lyrics_visibility)

    def _refresh_windows_taskbar_icon(self):
        if sys.platform == "win32" and QGuiApplication.platformName() == "windows":
            refresh_window_taskbar_icon(int(self.winId()))

    def _attach_windows_taskbar_toolbar(self, force_readd=False):
        if sys.platform == "win32" and QGuiApplication.platformName() == "windows":
            self._taskbar_toolbar.attach(int(self.winId()), force_readd=force_readd)
            self._sync_taskbar_playback_state()

    def _refresh_windows_taskbar_toolbar_theme(self):
        if sys.platform == "win32" and QGuiApplication.platformName() == "windows":
            self._taskbar_toolbar.refresh_theme()

    def _sync_taskbar_playback_state(self, is_playing=None):
        if not hasattr(self, "_taskbar_toolbar"):
            return
        if is_playing is None:
            if self._is_video_mode:
                is_playing = bool(self.video_engine.is_playing)
            elif self._audio_loading:
                is_playing = bool(self._pending_audio_autoplay)
            else:
                is_playing = bool(self._audio_loaded and self.audio.is_playing)
        if hasattr(self, "header") and hasattr(self.header, "set_playing_state"):
            self.header.set_playing_state(bool(is_playing))
        self._taskbar_toolbar.set_playing(bool(is_playing))

    def nativeEvent(self, eventType, message):
        if (
            sys.platform == "win32"
            and hasattr(self, "_taskbar_toolbar")
            and bytes(eventType) in (b"windows_generic_MSG", b"windows_dispatcher_MSG")
        ):
            action = self._taskbar_toolbar.handle_native_message(int(message))
            if action == "taskbar_created":
                QTimer.singleShot(
                    0, lambda: self._attach_windows_taskbar_toolbar(force_readd=True)
                )
            elif action == "theme_changed":
                QTimer.singleShot(0, self._refresh_windows_taskbar_toolbar_theme)
            elif action == "prev":
                QTimer.singleShot(0, self.prev_song)
                return True, 0
            elif action == "play_pause":
                QTimer.singleShot(0, self.toggle_playback)
                return True, 0
            elif action == "next":
                QTimer.singleShot(0, self.next_song)
                return True, 0
        # Return (False, 0) instead of super().nativeEvent(...) because PyQt6's
        # default QWidget.nativeEvent returns (False, None), which causes a SIP
        # access violation on 64-bit Windows when converting None to qintptr*.
        return False, 0

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._sync_floating_lyrics_visibility)
        if (
            not self._taskbar_icon_refreshed
            and sys.platform == "win32"
            and QGuiApplication.platformName() == "windows"
        ):
            self._taskbar_icon_refreshed = True
            QTimer.singleShot(0, self._refresh_windows_taskbar_icon)
            QTimer.singleShot(0, self._attach_windows_taskbar_toolbar)
            QTimer.singleShot(500, self._refresh_windows_taskbar_icon)
            QTimer.singleShot(500, self._attach_windows_taskbar_toolbar)

    def toggle_video_popout(self, fullscreen=False, position=None):
        if not self._is_video_mode:
            return
        if self._floating_video_window and self._floating_video_window.isVisible():
            self._return_video_to_main()
            return

        self.content_stack.setCurrentIndex(1)
        window = FloatingVideoWindow(
            self.video_widget, self, fullscreen=fullscreen
        )
        if position is not None and not fullscreen:
            window.move(position)
        self._floating_video_window = window
        self._update_playback_timer_rate()
        window.closed.connect(self._on_video_popout_closed)
        window.return_requested.connect(self._return_video_to_main)
        window.fullscreen_changed.connect(self._on_video_fullscreen_changed)
        self.video_widget.set_detached(True)
        self.hide()
        if fullscreen:
            window.return_to_main_after_fullscreen = True
            window.showFullScreen()
            window.fullscreen_changed.emit(True)
        else:
            window.show()
        window.raise_()
        window.activateWindow()
        self.video_widget.show()
        self.video_widget._sync_video_overlays()
        self._refresh_video_caption()

    def _refresh_video_caption(self):
        if not self._is_video_mode or not self.lyrics_engine.has_lyrics():
            return
        self._last_video_caption = None
        self._on_video_position_changed(self.video_engine.get_position())
        self.video_widget._sync_caption_overlay()

    def toggle_video_captions(self, enabled=None):
        if enabled is None:
            enabled = not self._video_captions_enabled
        self._on_video_captions_toggled(bool(enabled))

    def _on_video_captions_toggled(self, enabled):
        enabled = bool(enabled)
        self._video_captions_enabled = enabled
        self.settings.setValue("video/captions_enabled", enabled)
        if self.video_widget.is_captions_enabled() != enabled:
            self.video_widget.set_captions_enabled(enabled)
        if enabled:
            self._refresh_video_caption()

    def _update_playback_timer_rate(self):
        popout_active = (
            self._floating_video_window is not None
            and self._floating_video_window.isVisible()
        )
        recording = getattr(self, "video_recorder", None) is not None and self.video_recorder.is_recording
        ui_active = self._is_ui_actively_visible()
        if hasattr(self, "video_engine"):
            self.video_engine.set_spectrum_enabled(ui_active or recording)
        if recording:
            interval = self.PLAYBACK_TIMER_INTERVAL_MS
        elif popout_active:
            interval = self.VIDEO_POPOUT_TIMER_INTERVAL_MS
        elif not ui_active:
            interval = self.BACKGROUND_TIMER_INTERVAL_MS
        else:
            interval = self.PLAYBACK_TIMER_INTERVAL_MS
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)

    def toggle_video_fullscreen(self):
        if not self._is_video_mode:
            return
        if self._floating_video_window is None:
            self.toggle_video_popout(fullscreen=True)
            return
        self._floating_video_window.toggle_fullscreen()

    def _on_video_fullscreen_changed(self, fullscreen):
        self.video_widget.set_fullscreen(fullscreen)
        self.video_widget._sync_video_overlays()
        self._refresh_video_caption()
        window = self._floating_video_window
        if (
            not fullscreen
            and window is not None
            and window.return_to_main_after_fullscreen
        ):
            window.return_to_main_after_fullscreen = False
            QTimer.singleShot(0, self._return_video_to_main)

    def _return_video_to_main(self, show_main=True):
        window = self._floating_video_window
        if window is None:
            return
        self._floating_video_window = None
        self._update_playback_timer_rate()
        window.closed.disconnect(self._on_video_popout_closed)
        window.return_requested.disconnect(self._return_video_to_main)
        self.content_stack.insertWidget(1, self.video_widget)
        window.close()
        window.deleteLater()
        self.video_widget.set_detached(False)
        self.video_widget.set_fullscreen(False)

        if self._is_video_mode:
            self.content_stack.setCurrentIndex(1)
        self._main_hidden_for_video_popout = False
        if show_main:
            self.showNormal()
            self.raise_()
            self.activateWindow()
        self.video_widget._sync_video_overlays()
        self._refresh_video_caption()

    def _on_video_popout_closed(self):
        window = self._floating_video_window
        if window is None:
            return
        self._floating_video_window = None
        self._update_playback_timer_rate()
        window.return_requested.disconnect(self._return_video_to_main)
        self.content_stack.insertWidget(1, self.video_widget)
        window.deleteLater()
        self.video_widget.set_detached(False)
        self.video_widget.set_fullscreen(False)

        if self._is_video_mode:
            self.content_stack.setCurrentIndex(1)
        self._main_hidden_for_video_popout = False
        self.showNormal()
        self.raise_()
        self.activateWindow()
    
    def apply_theme(self):
        theme_name = "Dark" if self.dark_mode else "Light"
        t = get_theme(theme_name)
        
        bg = t["bg"]
        surface = t["surface"]
        surface2 = t["surface2"]
        text = t["text"]
        text_secondary = t["text_secondary"]
        accent = t["accent"]
        accent_text = "#222222" if self.dark_mode else "#ffffff"
        selected_item_text = "#ffffff" if self.dark_mode else "#000000"
        border = t["border"]
        subtle_border = "rgba(255, 255, 255, 0.06)" if self.dark_mode else "rgba(0, 0, 0, 0.08)"
        splitter_hover = "rgba(255, 255, 255, 0.18)" if self.dark_mode else "rgba(0, 0, 0, 0.22)"
        focus_border = "rgba(255, 255, 255, 0.22)" if self.dark_mode else "rgba(0, 0, 0, 0.25)"
        scroll_handle = "rgba(255, 255, 255, 0.16)" if self.dark_mode else "rgba(0, 0, 0, 0.18)"
        scroll_handle_hover = "rgba(255, 255, 255, 0.34)" if self.dark_mode else "rgba(0, 0, 0, 0.36)"
        hover = t["hover"]
        header_bg = t["header_bg"]
        sidebar_bg = t["sidebar_bg"]
        scroll_bg = t["scroll_bg"]
        input_bg = t["input_bg"]
        
        self.setStyleSheet(f"""
            QMainWindow {{ background-color: {bg}; }}
            QDialog, QMessageBox {{ background-color: {bg}; color: {text}; }}
            QMessageBox QLabel {{ color: {text}; background: transparent; }}
            #centralWidget {{ background-color: {bg}; }}
            #headerToolbar {{ background-color: {header_bg}; border-bottom: 1px solid {subtle_border}; padding: 3px 8px; spacing: 6px; }}
            #playerBar {{ background-color: {header_bg}; border-top: 1px solid {subtle_border}; }}
            #playerProgressSlot, #playerCenterColumn, #playerControlsRow, #playerTrackInfo, #playerTransport, #playerTransportButtons, #playerRightControls, #playerVolumeControl, #playerVolumeWrap {{ background: transparent; border: none; }}
            #playerVolumePct {{ color: {text_secondary}; background: transparent; }}
            #playerTitleLabel {{ color: {text}; background: transparent; }}
            #playerArtistLabel {{ color: {text_secondary}; background: transparent; }}
            #playerDivider {{ background-color: {subtle_border}; border: none; }}
            QToolButton {{ color: {text_secondary}; padding: 4px 10px; border-radius: 4px; font-size: 11px; border: none; }}
            QToolButton:hover {{ background-color: {hover}; color: {text}; }}
            QToolButton#playerIconBtn {{ color: {text_secondary}; background: transparent; border: none; border-radius: 4px; padding: 0px; outline: none; }}
            QToolButton#playerIconBtn:hover {{ background-color: {hover}; color: {text}; }}
            QToolButton#playerIconBtn:pressed {{ background-color: {hover}; color: {text}; }}
            QToolButton#playerPlayBtn {{ color: {text}; background: transparent; border: none; padding: 0px; outline: none; }}
            QToolButton#playerPlayBtn:hover {{ background: transparent; color: {text}; }}
            QToolButton#playerPlayBtn:pressed {{ background: transparent; color: {text}; }}
            QToolTip {{ background-color: {surface}; color: {text}; border: 1px solid {border}; border-radius: 5px; padding: 4px 8px; font-family: "Consolas", "Courier New", monospace; font-size: 11px; }}
            QSlider#playerVolumeSlider::groove:horizontal {{ height: 3px; background: {border}; border-radius: 1px; }}
            QSlider#playerVolumeSlider::handle:horizontal {{ background: {accent}; width: 10px; height: 10px; margin: -4px 0; border-radius: 5px; }}
            QSlider#playerVolumeSlider::sub-page:horizontal {{ background: {accent}; border-radius: 1px; }}
            QToolButton#lyricsResyncButton {{ color: {text_secondary}; background: transparent; padding: 0px; font-size: 18px; }}
            QToolButton#lyricsResyncButton:hover {{ background-color: transparent; color: {text}; }}
            QToolButton#pageReturnLyricsBtn {{ color: {text_secondary}; background: transparent; border: none; border-radius: 6px; padding: 0px; outline: none; }}
            QToolButton#pageReturnLyricsBtn:hover {{ background-color: {hover}; color: {text}; }}
            QToolButton#pageReturnLyricsBtn:pressed {{ background-color: {hover}; color: {text}; }}
            QToolButton::menu-indicator {{ image: none; }}
            QProgressDialog {{ background-color: {bg}; color: {text}; }}
            QProgressBar {{ background-color: {input_bg}; color: {text_secondary}; border: 1px solid {border}; border-radius: 4px; text-align: center; }}
            QProgressBar::chunk {{ background-color: {accent}; border-radius: 3px; }}
            #leftPanel {{ background-color: {sidebar_bg}; border: none; }}
            #playlistSearchWrap {{ background-color: {sidebar_bg}; border: none; }}
            QLineEdit#playlistSearch {{ background-color: {surface}; color: {text}; border: 1px solid {subtle_border}; border-radius: 8px; padding: 6px 12px; font-size: 12px; }}
            QLineEdit#playlistSearch:focus {{ background-color: {input_bg}; border: 1px solid {focus_border}; }}
            #playlistHeader {{ background-color: {surface}; border-bottom: 1px solid {subtle_border}; }}
            #playlistWidget, #playlistVideos, #playlistSingles {{ background-color: {sidebar_bg}; color: {text}; border: none; outline: none; font-size: 12px; padding: 6px; }}
            #playlistWidget::item, #playlistVideos::item, #playlistSingles::item {{ padding: 0px; border: none; border-radius: 8px; }}
            #playlistWidget::item:hover, #playlistVideos::item:hover, #playlistSingles::item:hover {{ background-color: {hover}; }}
            #playlistWidget::item:selected, #playlistVideos::item:selected, #playlistSingles::item:selected {{ background-color: {hover}; color: {selected_item_text}; border-left: 3px solid {accent}; }}
            #playlistWidget::item:selected:hover, #playlistVideos::item:selected:hover, #playlistSingles::item:selected:hover {{ background-color: {hover}; }}
            #playlistTabs::pane {{ border: none; }}
            #playlistTabs QTabBar::tab {{ color: {text_secondary}; background-color: {sidebar_bg}; border: none; border-bottom: 1px solid {subtle_border}; padding: 8px 6px; }}
            #playlistTabs QTabBar::tab:hover {{ color: {text}; }}
            #playlistTabs QTabBar::tab:selected {{ color: {accent}; border-bottom: 2px solid {accent}; }}
            #pinnedAlbumHeader {{ background-color: {sidebar_bg}; color: {text}; border: none; outline: none; }}
            #pinnedAlbumHeader::item {{ padding: 0px; border: none; border-radius: 8px; }}
            #rightPanel {{ background-color: {bg}; }}
            #songInfo {{ background-color: {surface}; border-bottom: 1px solid {subtle_border}; }}
            #lyricsScroll {{ background-color: {scroll_bg}; border: none; }}
            #lyricsContent {{ background-color: {scroll_bg}; }}
            #lyricsPage {{ background-color: {scroll_bg}; }}
            #videoWidget {{ background-color: #000000; }}
            #metadataPage {{ background-color: {scroll_bg}; }}
            #metaScroll {{ background-color: {scroll_bg}; border: none; }}
            #metaContent {{ background-color: {scroll_bg}; }}
            QLabel#metadataSectionTitle {{ color: {accent}; font-size: 13px; font-weight: bold; padding: 10px 0 5px; border-bottom: 1px solid {border}; }}
            QLineEdit#metadataPrimaryArtist, QLineEdit#metadataCreditInput {{ background-color: {input_bg}; color: {text}; border: 1px solid {border}; border-radius: 5px; padding: 7px 10px; }}
            QLineEdit#metadataPrimaryArtist:focus, QLineEdit#metadataCreditInput:focus, QComboBox#metaGenreCombo:focus, QDateEdit#metaYearEdit:focus {{ border: 1px solid {accent}; }}
            QToolButton#metadataAddButton {{ color: {accent_text}; background-color: {accent}; border: none; border-radius: 15px; min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px; padding: 0px; font-size: 17px; font-weight: bold; }}
            QToolButton#metadataAddButton:hover {{ background-color: {accent}; }}
            QToolButton#metadataRemoveButton {{ color: {text_secondary}; background-color: {surface2}; border: 1px solid {border}; border-radius: 12px; min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px; padding: 0px; font-size: 16px; }}
            QToolButton#metadataRemoveButton:hover {{ color: {text}; background-color: {hover}; }}
            QComboBox#metaGenreCombo QAbstractItemView {{ background-color: {surface}; color: {text}; selection-background-color: {accent}; selection-color: {accent_text}; }}
            QCalendarWidget#metaYearCalendar {{ background-color: {surface}; color: {text}; border: 1px solid {border}; }}
            QCalendarWidget#metaYearCalendar QWidget#qt_calendar_navigationbar {{ background-color: {surface2}; border-bottom: 1px solid {border}; }}
            QCalendarWidget#metaYearCalendar QToolButton {{ color: {text}; background-color: transparent; border: none; border-radius: 3px; padding: 4px; }}
            QCalendarWidget#metaYearCalendar QToolButton:hover {{ background-color: {hover}; }}
            QCalendarWidget#metaYearCalendar QSpinBox {{ color: {text}; background-color: {surface2}; border: 1px solid {border}; border-radius: 3px; padding: 2px; }}
            QCalendarWidget#metaYearCalendar QAbstractItemView {{ color: {text}; background-color: {surface}; selection-background-color: {accent}; selection-color: {accent_text}; alternate-background-color: {surface2}; outline: 0; }}
            QCalendarWidget#metaYearCalendar QAbstractItemView::item:hover {{ background-color: {hover}; }}
            QCalendarWidget#metaYearCalendar QAbstractItemView::item:selected {{ color: {accent_text}; background-color: {accent}; }}
            #progressFrame {{ background-color: transparent; border: none; }}
            QLabel {{ color: {text}; background: transparent; }}
            QLineEdit, QTextEdit, QPlainTextEdit, #metaComment {{ background-color: {input_bg}; color: {text}; border: 1px solid {border}; border-radius: 4px; padding: 6px 10px; font-size: 12px; }}
            QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{ border-color: {accent}; }}
            QListWidget {{ background-color: {surface}; color: {text}; border: 1px solid {border}; border-radius: 6px; }}
            QPushButton {{ background-color: {hover}; color: {text}; border: none; border-radius: 4px; padding: 8px 16px; }}
            QPushButton:hover {{ background-color: {hover}; color: {text}; }}
            #saveMetaBtn {{ background-color: {accent}; color: {accent_text}; font-weight: bold; }}
            #saveMetaBtn:hover {{ background-color: {accent}; color: {accent_text}; }}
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
            QStatusBar {{ background-color: {header_bg}; color: {text_secondary}; border-top: 1px solid {subtle_border}; font-size: 11px; }}
            QMenuBar {{ background-color: {header_bg}; color: {text}; border-bottom: 1px solid {subtle_border}; padding: 2px 4px; }}
            QMenuBar::item {{ padding: 4px 10px; border-radius: 4px; }}
            QMenuBar::item:selected {{ background-color: {hover}; border-radius: 4px; }}
            QMenu {{ background-color: {surface}; color: {text}; border: 1px solid {subtle_border}; border-radius: 8px; padding: 4px; }}
            QMenu::item {{ padding: 6px 30px 6px 12px; border-radius: 4px; }}
            QMenu::item:selected {{ background-color: {hover}; color: {text}; }}
            QMenu::separator {{ height: 1px; background: {subtle_border}; margin: 4px 8px; }}
            QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 1px; border: none; }}
            QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 1px 4px; border: none; }}
            QScrollBar::handle:vertical {{ background: {scroll_handle}; border-radius: 3px; min-height: 32px; margin: 0 1px; }}
            QScrollBar::handle:horizontal {{ background: {scroll_handle}; border-radius: 3px; min-width: 32px; margin: 1px 0; }}
            QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {scroll_handle_hover}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; border: none; }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; border: none; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
            QSplitter::handle {{ background-color: {subtle_border}; }}
            QSplitter::handle:hover {{ background-color: {splitter_hover}; }}
            QScrollArea {{ border: none; background: transparent; }}
            QLabel#aboutLogo {{ }}
            QLabel#aboutName {{ color: {text}; }}
            QLabel#aboutMotto {{ color: {text_secondary}; }}
            QLabel#aboutVersion {{ color: {text_secondary}; }}
            QLabel#aboutSeparator {{ background-color: {border}; }}
            QPushButton#aboutGitHub {{ color: {accent}; background-color: transparent; border: none; text-decoration: underline; }}
            QPushButton#aboutGitHub:hover {{ opacity: 0.7; }}
            QPushButton#aboutUpdatesBtn {{ color: {accent}; background-color: transparent; border: 1px solid {border}; border-radius: 4px; padding: 5px 14px; }}
            QPushButton#aboutUpdatesBtn:hover {{ background-color: {hover}; }}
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
        
        self.playlist_panel.apply_theme(t)
        self.dashboard.apply_theme(t)
        if hasattr(self.header, "apply_theme"):
            self.header.apply_theme(t)
        self.dashboard.cover_label.setStyleSheet(f"background-color: {surface2}; border-radius: 6px; color: {text_secondary}; font-size: 11px;")
        
        if hasattr(self, 'theme_action'):
            self.theme_action.setText("Switch to Light Mode" if self.dark_mode else "Switch to Dark Mode")
        
        self._update_repeat_style()
        self._update_shuffle_style()
        self._update_loop_section_ui()
    
    def toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self.apply_theme()
        self.about_page.apply_theme()
    
    def _update_repeat_style(self):
        t = get_theme("Dark" if self.dark_mode else "Light")
        if self.repeat_mode > 0:
            self.header.repeat_btn.setStyleSheet(
                f"QToolButton {{ color: {t['accent']}; background-color: {t['hover']}; border: none; border-radius: 4px; padding: 0px; }}"
            )
        else:
            self.header.repeat_btn.setStyleSheet("")
    
    def _update_shuffle_style(self):
        t = get_theme("Dark" if self.dark_mode else "Light")
        if self.shuffle_mode:
            self.header.shuffle_btn.setStyleSheet(
                f"QToolButton {{ color: {t['accent']}; background-color: {t['hover']}; border: none; border-radius: 4px; padding: 0px; }}"
            )
        else:
            self.header.shuffle_btn.setStyleSheet("")
    
    def toggle_repeat(self):
        self.repeat_mode = (self.repeat_mode + 1) % 3
        self._update_repeat_button()
        self._update_repeat_style()

    def _update_repeat_button(self):
        icon = (
            "media-playlist-repeat-1.png"
            if self.repeat_mode == 1
            else "media-playlist-repeat.png"
        )
        self.header.repeat_btn.setIcon(
            QIcon(resource_path(os.path.join("assets", "icons", icon)))
        )
        tips = {0: "Repeat: Off", 1: "Repeat: One", 2: "Repeat: All"}
        self.header.repeat_btn.setToolTip(
            tips.get(self.repeat_mode, tips[0])
        )
    
    def toggle_shuffle(self):
        self.shuffle_mode = not self.shuffle_mode
        self._shuffle_bag = []
        self.header.shuffle_btn.setToolTip(f"Shuffle: {'On' if self.shuffle_mode else 'Off'}")
        self._update_shuffle_style()

    def _get_current_duration(self):
        if self._audio_loaded and self.audio.duration > 0:
            return float(self.audio.duration)
        if self._is_video_mode and self.video_engine.duration > 0:
            return float(self.video_engine.duration)
        return 0.0

    def _get_current_position(self):
        if self.seek_pending is not None and not self._is_media_playing():
            return max(0.0, float(self.seek_pending))
        if self._is_video_mode:
            return max(0.0, float(self.video_engine.get_position()))
        if self._audio_loaded:
            return max(0.0, float(self.audio.get_position()))
        return 0.0

    def _has_active_section_loop(self):
        return (
            self._loop_start is not None
            and self._loop_end is not None
            and self._loop_end > self._loop_start
        )

    def _seek_to_position(self, target_seconds, *, start_if_paused=False):
        duration = self._get_current_duration()
        target = max(0.0, float(target_seconds))
        if duration > 0:
            target = min(target, duration)

        is_playing = self._is_media_playing()
        if is_playing:
            self.seek_pending = None
            if self._is_video_mode:
                self.video_engine.seek(target)
                if self._audio_loaded:
                    self.audio.seek(target)
            elif self._audio_loaded:
                self.audio.seek(target)
            if not self.timer.isActive():
                self.timer.start()
            self.header.set_play_icon(self.header.icon("pause.png"))
            self._sync_taskbar_playback_state(True)
        else:
            self.seek_pending = target
            if start_if_paused and (self._is_video_mode or self.audio.file_path):
                self.toggle_playback()

        m, s = divmod(int(target), 60)
        current_text = f"{m:02d}:{s:02d}"
        self._last_current_time_text = current_text
        self.dashboard.current_time.setText(current_text)
        if duration > 0:
            slider_value = int((target / duration) * 1000)
            self._last_slider_value = slider_value
            self.dashboard.progress_slider.blockSignals(True)
            self.dashboard.progress_slider.setValue(slider_value)
            self.dashboard.progress_slider.blockSignals(False)

    def _update_loop_section_ui(self):
        duration = self._get_current_duration()
        self.dashboard.progress_slider.set_duration(duration)
        start = self._loop_start
        end = self._loop_end

        if duration > 0 and start is not None:
            start_ratio = max(0.0, min(1.0, start / duration))
            end_ratio = (
                max(0.0, min(1.0, end / duration))
                if end is not None and end > start
                else None
            )
            self.dashboard.progress_slider.set_loop_range(start_ratio, end_ratio)
        else:
            self.dashboard.progress_slider.clear_loop_range()

        clear_action = getattr(self, "clear_loop_action", None)
        if clear_action is not None:
            clear_action.setEnabled(start is not None or end is not None)

    def toggle_loop_section(self, anchor_seconds=None):
        if self._loop_start is not None or self._loop_end is not None:
            self.clear_loop_section()
            return False

        duration = self._get_current_duration()
        if duration <= 0:
            return False

        pos = (
            max(0.0, min(duration, float(anchor_seconds)))
            if anchor_seconds is not None
            else self._get_current_position()
        )
        span = min(30.0, max(5.0, duration * 0.25))
        if duration <= 5.0:
            start = 0.0
            end = duration
        elif anchor_seconds is not None or pos >= 1.0:
            start = min(pos, max(0.0, duration - span))
            end = min(duration, start + span)
        else:
            start = duration * 0.25
            end = min(duration, max(start + 5.0, duration * 0.55))

        return self.set_loop_section(
            start,
            end,
            jump_to_start=True,
            start_playback=True,
        )

    def on_timeline_loop_toggle(self, ratio):
        duration = self._get_current_duration()
        if duration <= 0:
            return
        if self._loop_start is not None or self._loop_end is not None:
            self.clear_loop_section()
            return
        anchor = max(0.0, min(duration, float(ratio) * duration))
        self.toggle_loop_section(anchor_seconds=anchor)

    def on_timeline_loop_changed(self, start_ratio, end_ratio, preview_ratio=None):
        duration = self._get_current_duration()
        if duration <= 0 or end_ratio <= start_ratio:
            return
        self._loop_adjusting = True
        self._loop_start = max(0.0, min(duration, float(start_ratio) * duration))
        self._loop_end = max(0.0, min(duration, float(end_ratio) * duration))
        self._update_loop_section_ui()

        target_ratio = start_ratio if preview_ratio is None else preview_ratio
        preview_sec = max(0.0, min(max(0.0, duration - 0.35), float(target_ratio) * duration))
        now = time.monotonic()
        if (
            self._last_loop_preview_seek == 0.0
            or (now - self._last_loop_preview_seek) >= 0.11
        ):
            self._last_loop_preview_seek = now
            self._seek_to_position(preview_sec, start_if_paused=True)

    def on_timeline_loop_finished(self, start_ratio, end_ratio, mode):
        self._loop_adjusting = False
        self._last_loop_preview_seek = 0.0
        duration = self._get_current_duration()
        if duration <= 0 or end_ratio <= start_ratio:
            return
        start = max(0.0, min(duration, float(start_ratio) * duration))
        end = max(0.0, min(duration, float(end_ratio) * duration))
        if end <= start:
            return
        self._loop_start = start
        self._loop_end = end
        self._update_loop_section_ui()

        self._seek_to_position(start, start_if_paused=True)

        self._show_status_message(
            f"Looping {format_timestamp(start)} – {format_timestamp(end)}",
            5000,
        )

    def set_loop_start_at(self, seconds):
        duration = self._get_current_duration()
        if duration <= 0:
            return False
        pos = max(0.0, min(duration, float(seconds)))
        if self._loop_end is not None and pos < self._loop_end:
            return self.set_loop_section(
                pos, self._loop_end, jump_to_start=True, start_playback=True
            )
        # If B wasn't set or is before new A, create a ready-to-drag window starting at pos
        span = min(30.0, max(5.0, duration * 0.2))
        if pos + 1.0 < duration:
            return self.set_loop_section(
                pos,
                min(duration, pos + span),
                jump_to_start=True,
                start_playback=True,
            )
        self._loop_start = pos
        self._loop_end = None
        self._update_loop_section_ui()
        return True

    def set_loop_end_at(self, seconds):
        duration = self._get_current_duration()
        if duration <= 0:
            return False
        pos = max(0.0, min(duration, float(seconds)))
        start = self._loop_start if self._loop_start is not None else max(0.0, pos - min(30.0, max(5.0, duration * 0.2)))
        if pos <= start:
            start = max(0.0, pos - min(15.0, pos))
        if pos <= start:
            return False
        return self.set_loop_section(
            start, pos, jump_to_start=True, start_playback=True
        )

    def set_loop_section(
        self,
        start_sec,
        end_sec,
        *,
        jump_to_start=True,
        start_playback=False,
    ):
        start = max(0.0, float(start_sec))
        end = max(0.0, float(end_sec))
        duration = self._get_current_duration()
        if duration > 0:
            end = min(end, duration)
        if end <= start:
            return False

        self._loop_start = start
        self._loop_end = end
        self._update_loop_section_ui()

        if jump_to_start:
            pos = self._get_current_position()
            if pos < start or pos >= end - 0.1 or (start_playback and not self._is_media_playing()):
                self._seek_to_position(start, start_if_paused=start_playback)
        elif start_playback and not self._is_media_playing():
            self.toggle_playback()

        self._show_status_message(
            f"Looping {format_timestamp(start)} – {format_timestamp(end)}",
            5000,
        )
        return True

    def set_loop_start_now(self):
        if not (self._current_media_path or self._audio_loaded or self._is_video_mode):
            return False
        pos = self._get_current_position()
        if self._loop_end is not None and pos < self._loop_end:
            return self.set_loop_section(pos, self._loop_end, jump_to_start=False)
        self._loop_start = pos
        self._loop_end = None
        self._update_loop_section_ui()
        self._show_status_message(
            f"Loop Start (A) set at {format_timestamp(pos)}",
            4000,
        )
        return True

    def set_loop_end_now(self):
        if not (self._current_media_path or self._audio_loaded or self._is_video_mode):
            return False
        pos = self._get_current_position()
        start = self._loop_start if self._loop_start is not None else 0.0
        if pos <= start:
            self._show_status_message(
                "Loop End (B) must be after Start (A).",
                4000,
            )
            return False
        return self.set_loop_section(start, pos, jump_to_start=True)

    def clear_loop_section(self, silent=False):
        had_loop = self._loop_start is not None or self._loop_end is not None
        self._loop_start = None
        self._loop_end = None
        self._loop_adjusting = False
        self._last_loop_preview_seek = 0.0
        self._update_loop_section_ui()
        if had_loop and not silent:
            self._show_status_message("Section loop cleared.", 3000)

    def show_loop_section_dialog(self):
        if not (self._current_media_path or self._audio_loaded or self._is_video_mode):
            QMessageBox.information(
                self,
                "Loop Section",
                "Load a song or video first to repeat a section.",
            )
            return

        dialog_parent = (
            self._floating_video_window
            if self._floating_video_window is not None
            and self._floating_video_window.isVisible()
            else self
        )
        dialog = LoopSectionDialog(
            dialog_parent,
            track_title=self.dashboard.title_label.text(),
            duration=self._get_current_duration(),
            get_current_position=self._get_current_position,
            initial_start=self._loop_start,
            initial_end=self._loop_end,
            dark_mode=self.dark_mode,
        )
        try:
            result = dialog.exec()
        finally:
            if hasattr(self, "video_widget"):
                self.video_widget._sync_video_overlays()

        if result != LoopSectionDialog.DialogCode.Accepted:
            return
        if dialog.clear_requested:
            self.clear_loop_section()
            return
        if dialog.start_seconds is not None and dialog.end_seconds is not None:
            self.set_loop_section(
                dialog.start_seconds,
                dialog.end_seconds,
                jump_to_start=True,
                start_playback=True,
            )

    def show_loop_section_context_menu(self, global_pos, click_ratio=None):
        menu = QMenu(self)
        duration = self._get_current_duration()
        has_media = bool(
            (self._current_media_path or self._audio_loaded or self._is_video_mode)
            and duration > 0
        )
        has_loop = self._loop_start is not None or self._loop_end is not None

        if has_loop:
            clear_act = menu.addAction("Remove Section Loop")
            clear_act.triggered.connect(lambda: self.clear_loop_section())
            menu.addSeparator()
        elif click_ratio is not None and has_media:
            click_secs = max(0.0, min(duration, float(click_ratio) * duration))
            add_act = menu.addAction(
                f"Loop Section from {format_timestamp(click_secs)}"
            )
            add_act.triggered.connect(
                lambda: self.toggle_loop_section(anchor_seconds=click_secs)
            )
            menu.addSeparator()

        if click_ratio is not None and has_media:
            click_secs = max(0.0, min(duration, float(click_ratio) * duration))
            ts = format_timestamp(click_secs)
            set_a_act = menu.addAction(f"Set Start (A) at {ts}")
            set_a_act.triggered.connect(lambda: self.set_loop_start_at(click_secs))

            set_b_act = menu.addAction(f"Set End (B) at {ts}")
            set_b_act.triggered.connect(lambda: self.set_loop_end_at(click_secs))
        else:
            set_a_act = menu.addAction("Set Start (A) Here")
            set_a_act.setEnabled(has_media)
            set_a_act.triggered.connect(self.set_loop_start_now)

            set_b_act = menu.addAction("Set End (B) Here")
            set_b_act.setEnabled(has_media)
            set_b_act.triggered.connect(self.set_loop_end_now)

        menu.exec(global_pos)

    def on_playlist_changed(self):
        self._shuffle_bag = []
    
    def toggle_metadata_panel(self):
        if self.content_stack.currentIndex() == 2:
            self.show_lyrics_view()
            return
        self.show_metadata_panel()

    def show_metadata_panel(self):
        if self._is_video_mode or not self._current_media_path:
            QMessageBox.warning(self, "Warning", "Please load an audio file first.")
            return
        supported_types = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}
        extension = os.path.splitext(self._current_media_path)[1].lower()
        if extension not in supported_types:
            QMessageBox.warning(
                self,
                "Metadata editing unavailable",
                f"Metadata editing is not supported for {extension or 'this file type'}.",
            )
            return
        if not self._load_metadata_into_form():
            return
        self.content_stack.setCurrentIndex(2)

    def _update_youtube_account_tooltip(self, text: str):
        yt_btn = getattr(self.header, "youtube_btn", None)
        if yt_btn is not None:
            yt_btn.setToolTip(text)

    def _populate_youtube_menu(self, menu=None):
        target_menu = menu if menu is not None else getattr(self, "youtube_account_menu", None)
        if target_menu is None:
            return
        target_menu.clear()
        connected = os.path.isfile(self._youtube_token_path)
        channel_title = (
            self.settings.value("youtube/channel_title", "", type=str)
            if connected
            else ""
        )
        if connected:
            status_action = target_menu.addAction(
                f"Connected: {channel_title}"
                if channel_title
                else "YouTube channel connected"
            )
            status_action.setEnabled(False)
            target_menu.addSeparator()
        connect_label = (
            "Switch / Reconnect YouTube channel..."
            if connected else "Connect YouTube channel..."
        )
        connect_action = target_menu.addAction(connect_label)
        target_menu.addSeparator()
        disconnect_action = target_menu.addAction("Disconnect channel")
        busy = self._youtube_worker is not None
        connect_action.setEnabled(not busy)
        disconnect_action.setEnabled(connected and not busy)
        connect_action.triggered.connect(self.connect_youtube_account)
        disconnect_action.triggered.connect(self.disconnect_youtube_account)

    def show_youtube_menu(self):
        menu = QMenu(self)
        MainWindow._populate_youtube_menu(self, menu)
        yt_btn = getattr(self.header, "youtube_btn", None)
        if yt_btn is not None:
            menu.exec(
                yt_btn.mapToGlobal(yt_btn.rect().topLeft())
                - QPoint(0, menu.sizeHint().height())
            )
        else:
            menu.exec(self.mapToGlobal(QPoint(16, self.menuBar().height())))

    def _resolve_youtube_auth(self):
        client_config = get_youtube_oauth_client_config()
        if client_config is not None:
            return None, client_config
        client_secrets_path = self._ensure_youtube_client_secrets()
        if not client_secrets_path:
            return None, None
        return client_secrets_path, None

    def _ensure_youtube_client_secrets(self):
        configured_path = self.settings.value(
            "youtube/client_secrets_path", "", type=str
        )
        if (
            configured_path
            and os.path.isfile(configured_path)
            and not is_placeholder_oauth_client_json(configured_path)
        ):
            return configured_path

        bundled_path = resource_path(YOUTUBE_OAUTH_CLIENT_JSON_PATH)
        if os.path.isfile(bundled_path) and not is_placeholder_oauth_client_json(
            bundled_path
        ):
            return bundled_path

        QMessageBox.warning(
            self,
            "YouTube unavailable",
            "YouTube integration is not configured in this build of Nyimbo.",
        )
        return None

    def connect_youtube_account(self):
        client_secrets_path, client_config = self._resolve_youtube_auth()
        if client_secrets_path or client_config:
            self._start_youtube_worker(
                client_secrets_path,
                action="connect",
                client_config=client_config,
                force_reauth=True,
            )

    def _start_youtube_worker(
        self,
        client_secrets_path,
        action,
        video_path=None,
        title="",
        description="",
        visibility="private",
        client_config=None,
        force_reauth=False,
        cleanup_video_path=None,
    ):
        if self._youtube_worker is not None:
            self.statusBar().showMessage(
                "A YouTube operation is already in progress."
            )
            return
        worker = YouTubeUploadWorker(
            client_secrets_path,
            self._youtube_token_path,
            video_path,
            title,
            description,
            visibility,
            client_config=client_config,
            force_reauth=force_reauth,
        )
        worker.signals.progress.connect(self._on_youtube_upload_progress)
        worker.signals.completed.connect(self._on_youtube_operation_completed)
        worker.signals.failed.connect(self._on_youtube_operation_failed)
        self._youtube_worker = worker
        self._youtube_action = action
        self._youtube_cleanup_video_path = cleanup_video_path
        if action == "upload":
            self._youtube_progress_dialog = QProgressDialog(
                "Uploading video to YouTube...",
                "",
                0,
                100,
                self,
            )
            self._youtube_progress_dialog.setCancelButton(None)
            self._youtube_progress_dialog.setWindowTitle("YouTube upload")
            self._youtube_progress_dialog.setWindowModality(
                Qt.WindowModality.NonModal
            )
            self._youtube_progress_dialog.setAutoClose(False)
            self._youtube_progress_dialog.setAutoReset(False)
            self._youtube_progress_dialog.setMinimumDuration(0)
            self._youtube_progress_dialog.show()
            self.statusBar().showMessage("Uploading video to YouTube...")
        else:
            self.statusBar().showMessage(
                "Waiting for YouTube channel authorization in your browser..."
            )
        self._youtube_pool.start(worker)

    @pyqtSlot(int)
    def _on_youtube_upload_progress(self, progress):
        if self._youtube_progress_dialog is not None:
            self._youtube_progress_dialog.setValue(progress)

    def _close_youtube_progress(self):
        progress_dialog = self._youtube_progress_dialog
        self._youtube_progress_dialog = None
        if progress_dialog is not None:
            progress_dialog.close()
            progress_dialog.deleteLater()

    def _cleanup_youtube_temp_video(self):
        temp_path = self._youtube_cleanup_video_path
        self._youtube_cleanup_video_path = None
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass

    @pyqtSlot(str)
    def _on_youtube_operation_completed(self, result):
        action = self._youtube_action
        worker = self._youtube_worker
        self._youtube_action = ""
        self._youtube_worker = None
        self._close_youtube_progress()
        self._cleanup_youtube_temp_video()
        if action == "connect":
            channel_title = getattr(worker, "connected_channel_title", "")
            if not channel_title and result.startswith("Connected YouTube channel: "):
                channel_title = result.split("Connected YouTube channel: ", 1)[1].strip()
            if channel_title:
                self.settings.setValue("youtube/channel_title", channel_title)
                self._update_youtube_account_tooltip(
                    f"YouTube channel connected: {channel_title}"
                )
            else:
                self._update_youtube_account_tooltip(
                    "YouTube channel connected"
                )
            self.statusBar().showMessage(result, 10000)
            QMessageBox.information(self, "YouTube channel connected", result)
            return

        self.statusBar().showMessage(
            f"YouTube upload complete: {result}", 15000
        )
        result_dialog = QMessageBox(self)
        result_dialog.setWindowTitle("YouTube upload complete")
        result_dialog.setTextFormat(Qt.TextFormat.RichText)
        result_dialog.setText(
            "Your video was uploaded. It may take a little while to process.<br>"
            f"<a href='{result}'>{result}</a>"
        )
        result_dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
        result_dialog.exec()

    @pyqtSlot(str)
    def _on_youtube_operation_failed(self, error):
        action = self._youtube_action
        self._youtube_action = ""
        self._youtube_worker = None
        self._close_youtube_progress()
        self._cleanup_youtube_temp_video()
        if action == "connect":
            self._update_youtube_account_tooltip(
                "Connect to YouTube or upload a video"
            )
        self.statusBar().showMessage(f"YouTube operation failed: {error}", 15000)
        QMessageBox.warning(
            self,
            "YouTube operation failed",
            error,
        )

    def disconnect_youtube_account(self):
        answer = QMessageBox.question(
            self,
            "Disconnect YouTube",
            "Remove Nyimbo's saved YouTube authorization from this computer?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if os.path.exists(self._youtube_token_path):
            try:
                os.remove(self._youtube_token_path)
            except OSError as exc:
                QMessageBox.warning(
                    self,
                    "Could not disconnect YouTube",
                    f"The saved authorization could not be removed: {exc}",
                )
                return
        self.settings.remove("youtube/channel_title")
        self._update_youtube_account_tooltip(
            "Connect to YouTube or upload a video"
        )
        self.statusBar().showMessage("YouTube channel disconnected.", 10000)

    def show_equalizer_panel(self):
        if self.content_stack.currentIndex() == 4:
            self.show_lyrics_view()
            return
        self.content_stack.setCurrentIndex(4)

    def show_video_templates(self):
        page = self.dashboard.video_templates_page
        page.set_mode("record")
        page.refresh()
        self.content_stack.setCurrentWidget(page)

    def on_lyrics_edit_button_clicked(self, anchor):
        if getattr(self.video_recorder, "is_recording", False):
            self.toggle_recording()
            return
        self.show_lyrics_options_menu(anchor)

    def show_lyrics_options_menu(self, anchor):
        menu = QMenu(self)
        sync_action = menu.addAction("Sync lyrics...")
        template_action = menu.addAction("Change template...")
        menu.addSeparator()
        eq_action = menu.addAction(
            self.header.icon("view-media-equalizer.png", size=16),
            "Equalizer",
        )
        record_action = menu.addAction(
            self.header.icon("record.png", size=16),
            "Record lyrics video",
        )

        sync_action.triggered.connect(
            lambda: self.upload_and_sync_lyrics()
        )
        template_action.triggered.connect(self.choose_dashboard_template)
        eq_action.triggered.connect(self.show_equalizer_panel)
        record_action.triggered.connect(self.toggle_recording)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def toggle_recording(self):
        if self.video_recorder.recording:
            recording_stopped = self.video_recorder.stop_recording()
            self._update_playback_timer_rate()
            self._reset_record_button()
            if not recording_stopped:
                QMessageBox.critical(
                    self,
                    "Recording failed",
                    "The recording could not be finalized:\n"
                    f"{self.video_recorder.last_error}",
                )
                return

            song_title = self.dashboard.title_label.text()
            self._prompt_after_recording(song_title, automatic=False)
        else:
            if not self.audio.file_path:
                QMessageBox.warning(
                    self,
                    "No track loaded",
                    "Please load an audio file before recording a lyrics video.",
                )
                return
            template_id = self._dashboard_template_id or DEFAULT_TEMPLATE_ID
            self.start_video_recording(template_id)

    def choose_dashboard_template(self):
        page = self.dashboard.video_templates_page
        page.set_mode("dashboard")
        if self._dashboard_template_id:
            page.select_template(self._dashboard_template_id)
        page.refresh()
        self.content_stack.setCurrentWidget(page)

    def set_dashboard_template(self, template_id):
        self._dashboard_template_id = template_id
        self.settings.setValue("dashboard/template_id", template_id)
        self.dashboard.set_template(template_id)
        self.content_stack.setCurrentIndex(1 if self._is_video_mode else 0)

    def start_video_recording(self, template_id):
        self.video_recorder.template_id = template_id
        self.audio.stop()
        self.audio.play()
        self.timer.start()
        self.header.set_play_icon(self.header.icon("pause.png"))
        if hasattr(self, "_sync_taskbar_playback_state"):
            self._sync_taskbar_playback_state(True)

        if self.video_recorder.start_recording():
            self.video_recorder.write_frame(
                "", "", "", position_seconds=0.0
            )
            self._update_playback_timer_rate()
            if hasattr(self, "dashboard") and hasattr(self.dashboard, "set_recording_state"):
                self.dashboard.set_recording_state(True)
            rec_btn = getattr(self.header, "record_btn", None)
            if rec_btn is not None:
                rec_btn.setIcon(self.header.icon("record.png"))
                rec_btn.setText("Stop")
                rec_btn.setStyleSheet("QToolButton { color: #a0a0a0; }")
                rec_btn.setToolTip("Stop recording")
            self.show_lyrics_view()
            return

        QMessageBox.warning(
            self,
            "Could not start recording",
            self.video_recorder.last_error
            or "The video recorder could not be started.",
        )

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
        file_path = self._current_media_path
        if not file_path or self._is_video_mode:
            return False
        d = self.dashboard
        for field in (
            d.meta_title, d.meta_artist, d.meta_album, d.meta_track,
        ):
            field.clear()
        d.meta_genre.setCurrentText("")
        self._set_metadata_year("")
        d.set_metadata_artists("secondary", [])
        d.set_metadata_artists("featured", [])
        d.set_metadata_credits("producer", [])
        d.meta_comment.clear()
        self.original_cover = None
        self.new_cover_data = None
        self._show_meta_cover(b"")
        try:
            ext = os.path.splitext(file_path)[1].lower()
            if ext == '.mp3':
                audio = MP3(file_path, ID3=ID3)
                if audio.tags:
                    tags = audio.tags
                    primary_artist, embedded_secondary = (
                        self._id3_primary_and_secondary_artists(tags)
                    )
                    d.meta_title.setText(str(tags.get('TIT2', '')))
                    d.meta_artist.setText(primary_artist)
                    d.meta_album.setText(str(tags.get('TALB', '')))
                    self._set_metadata_year(str(tags.get('TDRC', '')))
                    d.meta_genre.setCurrentText(str(tags.get('TCON', '')))
                    d.meta_track.setText(str(tags.get('TRCK', '')))
                    secondary = self._id3_artist_credit_values(
                        tags, "SECONDARY_ARTISTS"
                    ) or embedded_secondary
                    d.set_metadata_artists("secondary", secondary)
                    d.set_metadata_artists(
                        "featured",
                        self._id3_artist_credit_values(
                            tags, "FEATURED_ARTISTS"
                        ),
                    )
                    d.set_metadata_credits(
                        "producer",
                        self._id3_artist_credit_values(tags, "PRODUCERS"),
                    )
                    comments = tags.getall('COMM')
                    if comments:
                        d.meta_comment.setPlainText(comments[0].text[0])
                    pictures = tags.getall('APIC')
                    if pictures:
                        self.original_cover = pictures[0].data
                        self._show_meta_cover(pictures[0].data)
            elif ext == '.wav':
                audio = WAVE(file_path)
                if audio.tags:
                    tags = audio.tags
                    primary_artist, embedded_secondary = (
                        self._id3_primary_and_secondary_artists(tags)
                    )
                    for frame, field in (
                        ('TIT2', d.meta_title), ('TALB', d.meta_album),
                        ('TRCK', d.meta_track),
                    ):
                        if tags.get(frame):
                            field.setText(str(tags[frame]))
                    d.meta_artist.setText(primary_artist)
                    if tags.get('TDRC'):
                        self._set_metadata_year(str(tags['TDRC']))
                    if tags.get('TCON'):
                        d.meta_genre.setCurrentText(str(tags['TCON']))
                    secondary = self._id3_artist_credit_values(
                        tags, "SECONDARY_ARTISTS"
                    ) or embedded_secondary
                    d.set_metadata_artists("secondary", secondary)
                    d.set_metadata_artists(
                        "featured",
                        self._id3_artist_credit_values(
                            tags, "FEATURED_ARTISTS"
                        ),
                    )
                    d.set_metadata_credits(
                        "producer",
                        self._id3_artist_credit_values(tags, "PRODUCERS"),
                    )
                    comments = tags.getall('COMM')
                    if comments:
                        d.meta_comment.setPlainText(comments[0].text[0])
                    pictures = tags.getall('APIC')
                    if pictures:
                        self.original_cover = pictures[0].data
                        self._show_meta_cover(pictures[0].data)
            elif ext == '.flac':
                audio = FLAC(file_path)
                primary_artist, embedded_secondary = (
                    self._vorbis_primary_and_secondary_artists(audio)
                )
                d.meta_title.setText(audio.get('title', [''])[0])
                d.meta_artist.setText(primary_artist)
                d.meta_album.setText(audio.get('album', [''])[0])
                self._set_metadata_year(audio.get('date', [''])[0])
                d.meta_genre.setCurrentText(audio.get('genre', [''])[0])
                d.meta_track.setText(audio.get('tracknumber', [''])[0])
                d.meta_comment.setPlainText(audio.get('comment', [''])[0])
                secondary = self._vorbis_artist_credit_values(
                    audio, "secondary_artists"
                ) or embedded_secondary
                d.set_metadata_artists("secondary", secondary)
                d.set_metadata_artists(
                    "featured",
                    self._vorbis_artist_credit_values(
                        audio, "featured_artists"
                    ),
                )
                d.set_metadata_credits(
                    "producer",
                    self._vorbis_artist_credit_values(audio, "producers"),
                )
                self.original_cover = None
                if audio.pictures:
                    self.original_cover = audio.pictures[0].data
                    self._show_meta_cover(audio.pictures[0].data)
            elif ext == '.ogg':
                audio = OggVorbis(file_path)
                primary_artist, embedded_secondary = (
                    self._vorbis_primary_and_secondary_artists(audio)
                )
                d.meta_title.setText(audio.get('title', [''])[0])
                d.meta_artist.setText(primary_artist)
                d.meta_album.setText(audio.get('album', [''])[0])
                self._set_metadata_year(audio.get('date', [''])[0])
                d.meta_genre.setCurrentText(audio.get('genre', [''])[0])
                d.meta_track.setText(audio.get('tracknumber', [''])[0])
                d.meta_comment.setPlainText(audio.get('comment', [''])[0])
                secondary = self._vorbis_artist_credit_values(
                    audio, "secondary_artists"
                ) or embedded_secondary
                d.set_metadata_artists("secondary", secondary)
                d.set_metadata_artists(
                    "featured",
                    self._vorbis_artist_credit_values(
                        audio, "featured_artists"
                    ),
                )
                d.set_metadata_credits(
                    "producer",
                    self._vorbis_artist_credit_values(audio, "producers"),
                )
                cover_data = self.playlist_panel._get_cover_from_metadata(file_path)
                if cover_data:
                    self.original_cover = cover_data
                    self._show_meta_cover(cover_data)
            elif ext == '.m4a':
                audio = MP4(file_path)
                if audio.tags:
                    primary_artist, embedded_secondary = (
                        self._mp4_primary_and_secondary_artists(audio.tags)
                    )
                    d.meta_title.setText(audio.tags.get('\xa9nam', [''])[0])
                    d.meta_artist.setText(primary_artist)
                    d.meta_album.setText(audio.tags.get('\xa9alb', [''])[0])
                    self._set_metadata_year(
                        audio.tags.get('\xa9day', [''])[0]
                    )
                    d.meta_genre.setCurrentText(
                        audio.tags.get('\xa9gen', [''])[0]
                    )
                    d.meta_comment.setPlainText(audio.tags.get('\xa9cmt', [''])[0])
                    secondary = self._mp4_artist_credit_values(
                        audio.tags, "SECONDARY_ARTISTS"
                    ) or embedded_secondary
                    d.set_metadata_artists("secondary", secondary)
                    d.set_metadata_artists(
                        "featured",
                        self._mp4_artist_credit_values(
                            audio.tags, "FEATURED_ARTISTS"
                        ),
                    )
                    d.set_metadata_credits(
                        "producer",
                        self._mp4_artist_credit_values(
                            audio.tags, "PRODUCERS"
                        ),
                    )
                    trck = audio.tags.get('trkn', [(0, 0)])[0]
                    d.meta_track.setText(str(trck[0]) if trck[0] else '')
                    self.original_cover = None
                    if 'covr' in audio.tags:
                        self.original_cover = audio.tags['covr'][0]
                        self._show_meta_cover(audio.tags['covr'][0])
        except Exception as e:
            QMessageBox.warning(self, "Could not read metadata", str(e))
            return False
        return True

    def _set_metadata_year(self, value):
        match = re.match(r"\s*(\d{4})", str(value or ""))
        year = int(match.group(1)) if match else None
        upper_year = QDate.currentDate().year() + 5
        if year is None or year < 1900 or year > upper_year:
            self.dashboard.meta_year_unknown.setChecked(True)
            return
        self.dashboard.meta_year.setDate(QDate(year, 1, 1))
        self.dashboard.meta_year_unknown.setChecked(False)

    def _metadata_year_value(self):
        if self.dashboard.meta_year_unknown.isChecked():
            return ""
        return str(self.dashboard.meta_year.date().year())

    @staticmethod
    def _clean_artist_values(values):
        if isinstance(values, str):
            values = [values]
        result = []
        seen = set()
        for value in values or []:
            name = str(value).strip()
            normalized = name.casefold()
            if name and normalized not in seen:
                result.append(name)
                seen.add(normalized)
        return result

    @classmethod
    def _primary_and_secondary_artists(cls, values):
        names = cls._clean_artist_values(values)
        return (names[0], names[1:]) if names else ("", [])

    @classmethod
    def _id3_primary_and_secondary_artists(cls, tags):
        frame = tags.get("TPE1")
        values = frame.text if frame is not None else []
        return cls._primary_and_secondary_artists(values)

    @classmethod
    def _vorbis_primary_and_secondary_artists(cls, tags):
        return cls._primary_and_secondary_artists(tags.get("artist", []))

    @classmethod
    def _mp4_primary_and_secondary_artists(cls, tags):
        return cls._primary_and_secondary_artists(tags.get("\xa9ART", []))

    @classmethod
    def _id3_artist_credit_values(cls, tags, description):
        values = []
        for frame in tags.getall("TXXX"):
            if frame.desc.casefold() == description.casefold():
                values.extend(frame.text)
        return cls._clean_artist_values(values)

    @classmethod
    def _vorbis_artist_credit_values(cls, tags, key):
        return cls._clean_artist_values(tags.get(key, []))

    @classmethod
    def _mp4_artist_credit_values(cls, tags, label):
        key = f"----:com.apple.iTunes:{label}"
        values = []
        for value in tags.get(key, []):
            if isinstance(value, bytes):
                values.append(value.decode("utf-8", errors="replace"))
            else:
                values.append(str(value))
        return cls._clean_artist_values(values)

    @staticmethod
    def _format_artist_display(primary, secondary=(), featured=()):
        artists = MainWindow._clean_artist_values(
            [primary, *(secondary or [])]
        )
        display = " & ".join(artists)
        featured = MainWindow._clean_artist_values(featured)
        if featured:
            display += (" feat. " if display else "") + " & ".join(featured)
        return display

    @staticmethod
    def _replace_id3_artist_credits(tags, secondary, featured, producers=()):
        for description, artists in (
            ("SECONDARY_ARTISTS", secondary),
            ("FEATURED_ARTISTS", featured),
            ("PRODUCERS", producers),
        ):
            key = f"TXXX:{description}"
            tags.delall(key)
            if artists:
                tags.add(TXXX(encoding=3, desc=description, text=artists))

    @staticmethod
    def _replace_vorbis_artist_credits(tags, secondary, featured, producers=()):
        for key, artists in (
            ("secondary_artists", secondary),
            ("featured_artists", featured),
            ("producers", producers),
        ):
            if artists:
                tags[key] = artists
            else:
                tags.pop(key, None)

    @staticmethod
    def _replace_mp4_artist_credits(tags, secondary, featured, producers=()):
        for label, artists in (
            ("SECONDARY_ARTISTS", secondary),
            ("FEATURED_ARTISTS", featured),
            ("PRODUCERS", producers),
        ):
            key = f"----:com.apple.iTunes:{label}"
            tags.pop(key, None)
            if artists:
                tags[key] = [
                    MP4FreeForm(
                        artist.encode("utf-8"),
                        dataformat=MP4FreeForm.FORMAT_TEXT,
                    )
                    for artist in artists
                ]

    @staticmethod
    def _cover_mime_type(data):
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if data.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if data.startswith((b"GIF87a", b"GIF89a")):
            return "image/gif"
        if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            return "image/webp"
        return "image/jpeg"
    
    def _show_meta_cover(self, data):
        dpr = self.dashboard.meta_cover.devicePixelRatioF()
        pixmap = high_quality_cover_pixmap(data, 120, 120, dpr=dpr)
        if pixmap.isNull():
            pixmap = high_quality_cover_pixmap(
                resource_path("assets/icons/song.png"), 120, 120, dpr=dpr
            )
        self.dashboard.meta_cover.setPixmap(pixmap)
    
    def metadata_load_cover(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Image", "", "Images (*.png *.jpg *.jpeg)")
        if path:
            with open(path, 'rb') as f:
                self.new_cover_data = f.read()
            dpr = self.dashboard.meta_cover.devicePixelRatioF()
            pixmap = high_quality_cover_pixmap(self.new_cover_data, 120, 120, dpr=dpr)
            if pixmap.isNull():
                pixmap = high_quality_cover_pixmap(path, 120, 120, dpr=dpr)
            self.dashboard.meta_cover.setPixmap(pixmap)
    
    def metadata_remove_cover(self):
        self.new_cover_data = None
        self.original_cover = None
        dpr = self.dashboard.meta_cover.devicePixelRatioF()
        self.dashboard.meta_cover.setPixmap(
            high_quality_cover_pixmap(
                resource_path("assets/icons/song.png"), 120, 120, dpr=dpr
            )
        )
    
    @staticmethod
    def _parse_track_numbers(raw_track: str):
        match = re.match(r"^\s*(\d+)(?:\s*/\s*(\d+))?", str(raw_track or ""))
        if not match:
            return None
        track_num = int(match.group(1))
        total_num = int(match.group(2)) if match.group(2) else 0
        return track_num, total_num

    @staticmethod
    def _verify_audio_file_integrity(file_path: str, ext: str):
        """Verify that a written audio file still has valid container & audio stream."""
        if not os.path.isfile(file_path) or os.path.getsize(file_path) <= 0:
            raise IOError("Written audio file is empty.")
        parsed = MutagenFile(file_path)
        if parsed is None or parsed.info is None:
            raise IOError("Written audio file could not be parsed by mutagen.")
        if getattr(parsed.info, "length", 0) <= 0:
            raise IOError("Written audio file has zero duration.")
        if ext in {".mp3", ".wav", ".flac", ".ogg"}:
            info = miniaudio.get_file_info(file_path)
            if not info or int(info.sample_rate or 0) <= 0 or int(info.num_frames or 0) <= 0:
                raise IOError("Written audio stream failed decoder verification.")
        elif ext == ".m4a":
            mp4 = MP4(file_path)
            if not mp4.info or getattr(mp4.info, "sample_rate", 0) <= 0:
                raise IOError("Written M4A stream failed verification.")

    def _write_metadata_atomically(
        self,
        file_path: str,
        *,
        title: str,
        artist: str,
        album: str,
        year: str,
        genre: str,
        track: str,
        comment: str,
        secondary_artists,
        featured_artists,
        producers,
        cover,
    ):
        """Safely write metadata to a temporary copy, verify audio integrity,
        then atomically replace file_path so the song can never be corrupted."""
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in {".mp3", ".wav", ".flac", ".ogg", ".m4a"}:
            raise ValueError(
                f"Metadata editing is not supported for {ext or 'this file type'}."
            )

        directory = os.path.dirname(os.path.abspath(file_path)) or "."
        fd, temp_path = tempfile.mkstemp(
            prefix=".nyimbo_meta_",
            suffix=ext,
            dir=directory,
        )
        os.close(fd)
        try:
            shutil.copy2(file_path, temp_path)

            if ext in {".mp3", ".wav"}:
                audio = MP3(temp_path, ID3=ID3) if ext == ".mp3" else WAVE(temp_path)
                if audio.tags is None:
                    audio.add_tags()
                tags = audio.tags
                old_primary, _ = self._id3_primary_and_secondary_artists(tags)
                old_album_artist = str(tags.get("TPE2", "")).strip()

                for tag_name, frame_type, value in (
                    ("TIT2", TIT2, title),
                    ("TPE1", TPE1, artist),
                    ("TALB", TALB, album),
                    ("TDRC", TDRC, year),
                    ("TCON", TCON, genre),
                    ("TRCK", TRCK, track),
                ):
                    tags.delall(tag_name)
                    if value.strip():
                        tags.add(frame_type(encoding=3, text=value.strip()))

                if artist.strip() and (
                    not old_album_artist
                    or old_album_artist.casefold() == old_primary.casefold()
                ):
                    tags.delall("TPE2")
                    tags.add(TPE2(encoding=3, text=artist.strip()))

                self._replace_id3_artist_credits(
                    tags, secondary_artists, featured_artists, producers
                )
                tags.delall("COMM")
                if comment.strip():
                    tags.add(COMM(encoding=3, lang="eng", desc="", text=comment.strip()))
                tags.delall("APIC")
                if cover:
                    tags.add(
                        APIC(
                            encoding=3,
                            mime=self._cover_mime_type(cover),
                            type=3,
                            desc="Cover",
                            data=bytes(cover),
                        )
                    )
                audio.save(v2_version=3)
            elif ext == ".flac":
                audio = FLAC(temp_path)
                old_primary, _ = self._vorbis_primary_and_secondary_artists(audio)
                old_album_artist = (audio.get("albumartist", [""])[0] or "").strip()
                for key, value in (
                    ("title", title),
                    ("artist", artist),
                    ("album", album),
                    ("date", year),
                    ("genre", genre),
                    ("tracknumber", track),
                    ("comment", comment),
                ):
                    if value.strip():
                        audio[key] = value.strip()
                    else:
                        audio.pop(key, None)
                if artist.strip() and (
                    not old_album_artist
                    or old_album_artist.casefold() == old_primary.casefold()
                ):
                    audio["albumartist"] = artist.strip()
                self._replace_vorbis_artist_credits(
                    audio, secondary_artists, featured_artists, producers
                )
                audio.clear_pictures()
                if cover:
                    pic = Picture()
                    pic.type = 3
                    pic.mime = self._cover_mime_type(cover)
                    pic.data = bytes(cover)
                    audio.add_picture(pic)
                audio.save()
            elif ext == ".ogg":
                audio = OggVorbis(temp_path)
                old_primary, _ = self._vorbis_primary_and_secondary_artists(audio)
                old_album_artist = (audio.get("albumartist", [""])[0] or "").strip()
                for key, value in (
                    ("title", title),
                    ("artist", artist),
                    ("album", album),
                    ("date", year),
                    ("genre", genre),
                    ("tracknumber", track),
                    ("comment", comment),
                ):
                    if value.strip():
                        audio[key] = value.strip()
                    else:
                        audio.pop(key, None)
                if artist.strip() and (
                    not old_album_artist
                    or old_album_artist.casefold() == old_primary.casefold()
                ):
                    audio["albumartist"] = artist.strip()
                self._replace_vorbis_artist_credits(
                    audio, secondary_artists, featured_artists, producers
                )
                if cover:
                    picture = Picture()
                    picture.type = 3
                    picture.mime = self._cover_mime_type(cover)
                    picture.data = bytes(cover)
                    audio["metadata_block_picture"] = [
                        base64.b64encode(picture.write()).decode("ascii")
                    ]
                else:
                    audio.pop("metadata_block_picture", None)
                audio.save()
            elif ext == ".m4a":
                audio = MP4(temp_path)
                if audio.tags is None:
                    audio.add_tags()
                old_primary, _ = self._mp4_primary_and_secondary_artists(audio.tags)
                old_album_artist = (audio.tags.get("aART", [""])[0] or "").strip()
                for key, value in (
                    ("\xa9nam", title),
                    ("\xa9ART", artist),
                    ("\xa9alb", album),
                    ("\xa9day", year),
                    ("\xa9gen", genre),
                    ("\xa9cmt", comment),
                ):
                    if value.strip():
                        audio.tags[key] = [value.strip()]
                    else:
                        audio.tags.pop(key, None)
                if artist.strip() and (
                    not old_album_artist
                    or old_album_artist.casefold() == old_primary.casefold()
                ):
                    audio.tags["aART"] = [artist.strip()]
                self._replace_mp4_artist_credits(
                    audio.tags, secondary_artists, featured_artists, producers
                )
                parsed_track = self._parse_track_numbers(track)
                if parsed_track is not None:
                    audio.tags["trkn"] = [parsed_track]
                else:
                    audio.tags.pop("trkn", None)
                if cover:
                    raw_cover = bytes(cover)
                    image_format = (
                        MP4Cover.FORMAT_PNG
                        if self._cover_mime_type(raw_cover) == "image/png"
                        else MP4Cover.FORMAT_JPEG
                    )
                    audio.tags["covr"] = [
                        MP4Cover(raw_cover, imageformat=image_format)
                    ]
                else:
                    audio.tags.pop("covr", None)
                audio.save()

            # Verify the written file is intact and still decodable before touching the original
            self._verify_audio_file_integrity(temp_path, ext)

            # Release any open background progressive decoder handle on the target file
            if hasattr(self, "audio") and hasattr(self.audio, "release_file_handle"):
                self.audio.release_file_handle(file_path)

            last_err = None
            for attempt in range(6):
                try:
                    os.replace(temp_path, file_path)
                    last_err = None
                    break
                except PermissionError as exc:
                    last_err = exc
                    time.sleep(0.1)
            if last_err is not None:
                raise last_err
        finally:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

    def save_metadata(self):
        file_path = self._current_media_path
        if self._is_video_mode or not file_path:
            QMessageBox.warning(self, "Warning", "Load an audio file before saving metadata.")
            return
        try:
            d = self.dashboard
            secondary_artists = d.get_metadata_artists("secondary")
            featured_artists = d.get_metadata_artists("featured")
            producers = d.get_metadata_credits("producer")
            year = self._metadata_year_value()
            genre = d.meta_genre.currentText().strip()
            cover = self.new_cover_data if self.new_cover_data else self.original_cover

            self._write_metadata_atomically(
                file_path,
                title=d.meta_title.text(),
                artist=d.meta_artist.text(),
                album=d.meta_album.text(),
                year=year,
                genre=genre,
                track=d.meta_track.text(),
                comment=d.meta_comment.toPlainText(),
                secondary_artists=secondary_artists,
                featured_artists=featured_artists,
                producers=producers,
                cover=cover,
            )

            if self.new_cover_data:
                self.original_cover = self.new_cover_data
                self.new_cover_data = None

            # Refresh in-app state, artwork, template stage, and sidebar seamlessly
            # without interrupting or restarting playback.
            (
                tagged_artist,
                tagged_title,
                saved_secondary,
                saved_featured,
            ) = self._read_tagged_title_artist(file_path)
            guessed_artist, guessed_title = self.lyrics_engine.guess_artist_title(file_path)
            primary_artist = tagged_artist or guessed_artist or ""
            display_title = tagged_title or guessed_title or os.path.basename(file_path)
            self._current_primary_artist = primary_artist
            self._current_secondary_artists = saved_secondary
            self._current_featured_artists = saved_featured
            self._current_artist = primary_artist
            self._current_title = display_title
            self.dashboard.title_label.setText(display_title)
            self.dashboard.artist_label.setText(
                self._format_artist_display(
                    primary_artist, saved_secondary, saved_featured
                )
            )
            self._load_cover_art(file_path)
            self.setWindowTitle(f"Nyimbo - {display_title}")
            self.dashboard.template_stage._shown = None
            if self.dashboard.template_stage.isVisible():
                self.dashboard.template_stage._refresh()
            self.playlist_panel.refresh_item_metadata(file_path)

            QMessageBox.information(self, "Success", "Metadata saved!")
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
        if file_paths:
            self.load_audio(file_paths[0])
    
    def open_video_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open Video File", "",
            "Video Files (*.mp4 *.avi *.mkv *.mov *.webm *.flv *.wmv);;All Files (*)"
        )
        if file_path:
            self.playlist_panel.add_item(file_path)
            self.load_audio(file_path)
    
    def open_external_paths(self, paths):
        first_media = None
        for raw_path in paths or ():
            if not raw_path:
                continue
            path = os.path.abspath(raw_path)
            if os.path.isdir(path):
                self.playlist_panel.add_album(
                    path, select_tab=False, load_first_audio=False
                )
            elif os.path.isfile(path) and (
                path.lower().endswith(MEDIA_EXTENSIONS)
                or VideoEngine.is_video_file(path)
            ):
                self.playlist_panel.add_item(path, select_tab=False)
                if first_media is None:
                    first_media = path

        if first_media:
            self.load_audio(first_media, autoplay=True)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder", "", QFileDialog.Option.ShowDirsOnly)
        if folder:
            self.playlist_panel.add_album(folder)
    
    def open_lrc_file(self):
        media_path = self._current_media_path
        if not media_path:
            QMessageBox.warning(self, "Warning", "Please load an audio file first.")
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open Lyrics File", os.path.dirname(media_path),
            "Lyrics Files (*.lrc *.txt);;All Files (*)"
        )
        if file_path:
            with open(file_path, 'r', encoding='utf-8-sig') as f:
                lrc_content = f.read()
            if self.lyrics_engine.load_from_string(lrc_content):
                if not self._save_lyrics_to_media(media_path, lrc_content):
                    QMessageBox.critical(
                        self,
                        "Could not save lyrics",
                        self.lyrics_engine.last_persistence_error or "Lyrics could not be saved.",
                    )
                    return
                self.dashboard.set_timing_edit_available(True)
                self.dashboard.set_current_lyric("")
                self.dashboard.set_prev_lyric("")
                self.dashboard.set_next_lyric("")
                self.statusbar.showMessage("Lyrics imported and saved with the media.")
                self._start_word_alignment(media_path, lrc_content)
                self._refresh_video_caption()
            else:
                QMessageBox.warning(self, "Error", "Could not parse lyrics file.")

    def _save_lyrics_to_media(self, media_path, lyrics_content):
        reload_video = (
            self._is_video_mode
            and media_path == self._current_media_path
            and VideoEngine.is_video_file(media_path)
        )
        if not reload_video:
            return self.lyrics_engine.save_lyrics(media_path, lyrics_content)

        position = self.video_engine.get_position()
        was_playing = self.video_engine.is_playing
        self.video_engine.unload()
        saved = self.lyrics_engine.save_lyrics(media_path, lyrics_content)

        if not self.video_engine.load(media_path):
            QMessageBox.warning(
                self,
                "Video could not be reloaded",
                "Lyrics were saved, but the video could not be reopened. Reload it to continue playback.",
            )
            return saved
        self.video_engine.restore_playback(position, was_playing)
        QTimer.singleShot(0, self.video_widget._sync_video_overlays)
        return saved

    def _start_word_alignment(self, file_path, lyrics_content):
        if (
            file_path != self._current_media_path
            or not lyrics_content
            or self.lyrics_engine.has_word_timing()
        ):
            return

        supported_audio = {".mp3", ".wav", ".flac", ".m4a", ".ogg"}
        extension = os.path.splitext(file_path)[1].lower()
        if extension not in supported_audio and not VideoEngine.is_video_file(
            file_path
        ):
            return

        worker = self._word_alignment_worker
        if worker is not None:
            if (
                worker.audio_path != file_path
                or worker.source_content != lyrics_content
                or worker.result_sent
            ):
                self._pending_word_alignment = (file_path, lyrics_content)
            return

        self._pending_word_alignment = None
        worker = WordAlignmentWorker(file_path, lyrics_content)
        worker.signals.status.connect(self._on_word_alignment_status)
        worker.signals.completed.connect(self._on_word_alignment_completed)
        worker.signals.finished.connect(self._on_word_alignment_worker_finished)
        self._word_alignment_worker = worker
        self._word_alignment_pool.start(worker)

    @pyqtSlot(str, str)
    def _on_word_alignment_status(self, file_path, message):
        if file_path == self._current_media_path:
            self.statusbar.showMessage(message)

    @pyqtSlot(str, str, str)
    def _on_word_alignment_completed(self, file_path, aligned_content, error):
        if file_path != self._current_media_path:
            return

        worker = self._word_alignment_worker
        source_content = (
            worker.source_content
            if worker is not None and worker.audio_path == file_path
            else None
        )
        pending = self._pending_word_alignment
        if pending and pending[0] == file_path and pending[1] != source_content:
            return
        if self._lyrics_sync_active:
            if source_content:
                self._pending_word_alignment = (file_path, source_content)
            return
        if error:
            if error != "Word alignment cancelled.":
                self.statusbar.showMessage(f"Word alignment failed: {error}")
            return
        if not aligned_content:
            self.statusbar.showMessage(
                "No matching spoken words were found in the lyrics."
            )
            return
        if not self.lyrics_engine.load_from_string(aligned_content):
            self.statusbar.showMessage("Aligned word timings could not be loaded.")
            return
        if not self._save_lyrics_to_media(file_path, aligned_content):
            if source_content:
                self.lyrics_engine.load_from_string(source_content)
            self.statusbar.showMessage(
                self.lyrics_engine.last_persistence_error
                or "Word timings could not be embedded in the media."
            )
            return
        self.statusbar.showMessage(
            "Lyrics aligned to speech and embedded in the media."
        )
        self._refresh_video_caption()

    @pyqtSlot(str)
    def _on_word_alignment_worker_finished(self, file_path):
        worker = self._word_alignment_worker
        if worker is not None and worker.audio_path == file_path:
            self._word_alignment_worker = None
        if self._lyrics_sync_active:
            return
        self._start_pending_word_alignment()

    def _start_pending_word_alignment(self):
        if self._lyrics_sync_active:
            return
        pending = self._pending_word_alignment
        self._pending_word_alignment = None
        if pending and pending[0] == self._current_media_path:
            self._start_word_alignment(*pending)

    def upload_and_sync_lyrics(self, initial_content=None):
        if not self._current_media_path or not os.path.isfile(self._current_media_path):
            QMessageBox.warning(self, "No track selected", "Load a track before syncing lyrics.")
            return

        if initial_content is None:
            if self.lyrics_engine.has_lyrics():
                initial_content = self._current_lyrics_as_lrc()
            else:
                initial_content = self.lyrics_engine.find_or_extract_lyrics(
                    self._current_media_path,
                    allow_subprocess=False,
                )

        self._cancel_lyrics_fetch()
        self._lyrics_pending_fetch = None
        self._lyrics_sync_active = True
        self._lyrics_sync_song_finished = False
        self.video_widget.controls_overlay.hide()
        self.video_widget.lyrics_overlay.hide()
        dialog_parent = (
            self._floating_video_window
            if self._floating_video_window is not None
            and self._floating_video_window.isVisible()
            else self
        )
        dialog = LyricsSyncDialog(
            dialog_parent,
            self._current_media_path,
            self._get_lyrics_sync_position,
            initial_content,
            start_playback=self._start_lyrics_sync_playback,
            pause_playback=self._pause_lyrics_sync_playback,
            is_song_done=self._is_lyrics_sync_song_done,
            title=self.dashboard.title_label.text(),
            artist=self.dashboard.artist_label.text(),
            cover_data=self.current_cover_data,
            get_duration=self._get_lyrics_sync_duration,
            seek_to=self._seek_lyrics_sync_position,
            resume_playback=self._resume_lyrics_sync_playback,
            is_playing=self._is_media_playing,
            get_visualizer=self._get_lyrics_sync_visualizer,
        )
        dialog.check_online_requested.connect(
            lambda: self.check_online_lyrics(dialog)
        )
        try:
            result = dialog.exec()
        finally:
            self._lyrics_sync_active = False
            if (
                self._lyrics_worker is not None
                and self._lyrics_worker.sync_dialog is dialog
            ):
                self._cancel_lyrics_fetch()
            self.video_widget._sync_video_overlays()

        song_finished = self._lyrics_sync_song_finished
        self._lyrics_sync_song_finished = False
        if result != LyricsSyncDialog.DialogCode.Accepted:
            if dialog._sync_started:
                self._pause_lyrics_sync_playback()
            if song_finished:
                self._on_song_finished()
            self._start_pending_word_alignment()
            return

        media_path = self._current_media_path
        if not self.lyrics_engine.load_from_string(dialog.synced_lyrics):
            QMessageBox.warning(self, "Invalid lyrics", "The synced lyrics could not be loaded.")
            if song_finished:
                self._on_song_finished()
            return
        if not self._save_lyrics_to_media(media_path, dialog.synced_lyrics):
            QMessageBox.critical(
                self,
                "Could not save lyrics",
                self.lyrics_engine.last_persistence_error or "Lyrics could not be saved.",
            )
            if song_finished:
                self._on_song_finished()
            return

        self.lyrics_engine.timing_offset = 0
        self.settings.setValue(self._lyrics_timing_setting_key(media_path), 0.0)

        self.dashboard.set_timing_edit_available(True)
        self.dashboard.set_current_lyric("")
        self.dashboard.set_prev_lyric("")
        self.dashboard.set_next_lyric("")
        status = "Lyrics saved with the media."
        if self.lyrics_engine.last_persistence_error:
            status += " " + self.lyrics_engine.last_persistence_error
        self.statusbar.showMessage(status)
        self._refresh_video_caption()
        if song_finished:
            self._on_song_finished()
        else:
            self._start_word_alignment(media_path, dialog.synced_lyrics)

    def _get_lyrics_sync_position(self):
        if self._is_video_mode:
            return max(0.0, float(self.video_engine.get_position()))
        if self._audio_loaded:
            return max(0.0, float(self.audio.get_position()))
        return 0.0

    def _get_lyrics_sync_duration(self):
        if self._is_video_mode:
            return max(0.0, float(self.video_engine.duration or 0.0))
        if self._audio_loaded:
            return max(0.0, float(self.audio.duration or 0.0))
        return 0.0

    def _seek_lyrics_sync_position(self, target_seconds: float):
        target = max(0.0, float(target_seconds))
        self.seek_pending = None
        if self._is_video_mode:
            self.video_engine.seek(target)
            if self._audio_loaded:
                self.audio.seek(target)
        elif self._audio_loaded:
            self.audio.seek(target)

    def _resume_lyrics_sync_playback(self):
        if not self._is_media_playing():
            self.toggle_playback()

    def _get_lyrics_sync_visualizer(self):
        if self._audio_loaded and self.audio.is_playing:
            return self.audio.get_visualizer_data()
        return None, 0.0

    def _is_media_playing(self):
        return (
            self.video_engine.is_playing
            if self._is_video_mode
            else self.audio.is_playing
        )

    def _start_lyrics_sync_playback(self):
        self.seek_pending = None
        if self._is_video_mode:
            self.video_engine.seek(0)
            if self._audio_loaded:
                self.audio.seek(0)
            if not self.video_engine.is_playing:
                self.toggle_playback()
        elif self._audio_loaded:
            if not self.audio.is_playing:
                self.toggle_playback()
            self.audio.seek(0)

    def _pause_lyrics_sync_playback(self):
        if self._is_media_playing():
            self.toggle_playback()

    def _is_lyrics_sync_song_done(self):
        if self._lyrics_sync_song_finished:
            return True
        duration = (
            self.video_engine.duration
            if self._is_video_mode
            else self.audio.duration
        )
        if duration > 0 and self._get_lyrics_sync_position() >= duration - 0.1:
            self._lyrics_sync_song_finished = True
            return True
        return False

    @staticmethod
    def _lyrics_timing_setting_key(file_path):
        path_key = hashlib.sha256(
            os.path.normcase(os.path.abspath(file_path)).encode("utf-8")
        ).hexdigest()
        return f"lyrics/timing_offsets/{path_key}"

    def _current_lyrics_as_lrc(self):
        lines = []
        for time_ms, text in self.lyrics_engine.lyrics:
            time_cs = max(0, round(time_ms / 10))
            minutes, remainder = divmod(time_cs, 6000)
            seconds, centiseconds = divmod(remainder, 100)
            lines.append(f"[{minutes:02d}:{seconds:02d}.{centiseconds:02d}]{text}")
        return "\n".join(lines)

    def edit_lyrics_timing(self):
        if not self.lyrics_engine.has_lyrics():
            return

        original_offset = self.lyrics_engine.timing_offset
        dialog = LyricsTimingDialog(
            self,
            original_offset,
            lambda value: setattr(self.lyrics_engine, "timing_offset", value),
        )
        if dialog.exec() != LyricsTimingDialog.DialogCode.Accepted:
            return

        if dialog.resync_requested:
            self.lyrics_engine.timing_offset = original_offset
            self.upload_and_sync_lyrics(self._current_lyrics_as_lrc())
            return

        self.lyrics_engine.timing_offset = dialog.timing_offset
        self.settings.setValue(
            self._lyrics_timing_setting_key(self._current_media_path),
            dialog.timing_offset,
        )
    
    def playlist_item_clicked(self, item):
        item_type = item.data(self.playlist_panel.TYPE_ROLE)
        if item_type in ('song', 'single'):
            file_path = item.data(self.playlist_panel.PATH_ROLE)
            if file_path and os.path.exists(file_path):
                self.load_audio(file_path)
    
    def _on_video_duration_changed(self, duration):
        minutes, seconds = divmod(int(duration), 60)
        self.dashboard.total_time.setText(f"{minutes:02d}:{seconds:02d}")
        self._update_loop_section_ui()

    def _on_video_error(self, message):
        self.statusbar.showMessage(f"Video playback error: {message}")
        QMessageBox.warning(self, "Video playback error", message)

    def load_audio(self, file_path, autoplay=True):
        if file_path:
            file_path = os.path.abspath(file_path)
        keep_video_popout = (
            self._floating_video_window is not None
            and self._floating_video_window.isVisible()
            and VideoEngine.is_video_file(file_path)
        )
        popout_position = (
            self._floating_video_window.pos()
            if keep_video_popout
            else None
        )
        if self._floating_video_window is not None:
            self._return_video_to_main(show_main=not keep_video_popout)

        self._audio_load_generation += 1
        request_id = self._audio_load_generation
        for pending_worker in list(self._audio_load_workers.values()):
            if hasattr(pending_worker, "cancel"):
                pending_worker.cancel()
        self._audio_load_pool.clear()
        self._audio_load_workers.clear()
        self._video_lyrics_workers.clear()
        self._last_video_caption = None
        self.timer.stop()
        self.audio.stop()
        self.video_engine.stop()
        self._is_video_mode = VideoEngine.is_video_file(file_path)
        self._audio_loaded = False
        self._audio_loading = False
        self._video_started = False
        self._audio_started = False
        self._cancel_lyrics_fetch()
        self._lyrics_pending_fetch = None
        self._current_media_path = file_path
        self.settings.setValue("playlist/current_path", file_path or "")
        if not (
            self._pending_restore_position is not None
            and self._pending_restore_position[0] == file_path
        ):
            self._pending_restore_position = None
            self.settings.setValue("playback/position", 0.0)
        self._pending_audio_autoplay = autoplay
        self._sync_offset = 0.0
        self._song_finish_guard = False
        self.seek_pending = None
        self.clear_loop_section(silent=True)
        self.new_cover_data = None
        self.lyrics_engine.lyrics = []
        self.lyrics_engine.word_timings = []
        self.lyrics_engine.current_index = -1
        self.lyrics_engine.timing_offset = self.settings.value(
            self._lyrics_timing_setting_key(file_path),
            0.0,
            type=float,
        )
        self.dashboard.set_timing_edit_available(self._is_video_mode)
        self.dashboard.set_loading_state(True)
        self.dashboard.set_current_lyric("")
        self.dashboard.set_prev_lyric("")
        self.dashboard.set_next_lyric("")
        self.floating_lyrics.clear_lyrics()
        self.video_widget.clear()
        self.dashboard.total_time.setText("00:00")
        self.dashboard.current_time.setText("00:00")
        self.dashboard.progress_slider.setValue(0)
        self._last_total_time_text = "00:00"
        self._last_current_time_text = "00:00"
        self._last_slider_value = 0
        self.dashboard.progress_slider.clear_spectrum()
        self.dashboard.progress_slider.clear_waveform()
        self.dashboard.template_stage.clear_audio_levels()
        self.header.set_play_icon(self.header.icon("play.png"))
        self._sync_taskbar_playback_state(False)
        self.setWindowTitle(f"Nyimbo - Loading {os.path.basename(file_path)}")
        self.statusbar.showMessage(f"Loading {os.path.basename(file_path)}...")

        if VideoEngine.is_video_file(file_path):
            if not self.video_engine.load(file_path):
                self.dashboard.set_loading_state(False)
                if keep_video_popout:
                    self.showNormal()
                    self.raise_()
                    self.activateWindow()
                QMessageBox.critical(self, "Error", "Could not load video file.")
                return
            self._finish_media_load(file_path, autoplay)
            if keep_video_popout:
                self.toggle_video_popout(position=popout_position)
            return

        self._sync_media_mode_ui(False)
        self.content_stack.setCurrentIndex(0)
        self.dashboard.set_song_info_visible(True)
        self.dashboard.title_label.setText(os.path.basename(file_path))
        self.dashboard.artist_label.clear()
        self.playlist_panel.set_playing_path(file_path)
        dpr = self.dashboard.cover_label.devicePixelRatioF()
        self.dashboard.cover_label.setPixmap(
            high_quality_cover_pixmap(
                resource_path("assets/icons/song.png"), 44, 44, dpr=dpr
            )
        )
        worker = AudioDecodeWorker(request_id, file_path, progressive=True)
        self._audio_loading = True
        worker.signals.completed.connect(self._on_audio_decoded)
        self._audio_load_workers[request_id] = worker
        self._audio_load_pool.start(worker)

    @pyqtSlot(object, float)
    def _on_video_spectrum_changed(self, levels, beat_level):
        self.dashboard.progress_slider.set_spectrum(levels)
        self.dashboard.progress_slider.set_beat_level(beat_level)
        self.dashboard.template_stage.set_audio_levels(levels, beat_level)

    @pyqtSlot(int, str, object, str)
    def _on_audio_decoded(self, request_id, file_path, decoded, error):
        self._audio_load_workers.pop(request_id, None)
        if (
            request_id != self._audio_load_generation
            or file_path != self._current_media_path
        ):
            return
        self._audio_loading = False
        if error:
            self.dashboard.set_loading_state(False)
            self.dashboard.set_current_lyric("Could not load audio file")
            self.statusbar.showMessage(f"Could not load audio: {error}")
            QMessageBox.critical(self, "Error", "Could not load audio file.")
            return

        self._audio_loaded = self.audio.load_decoded(file_path, decoded)
        if not self._audio_loaded:
            self.dashboard.set_loading_state(False)
            self.dashboard.set_current_lyric("Could not load audio file")
            self.statusbar.showMessage("Could not initialize audio playback.")
            QMessageBox.critical(self, "Error", "Could not load audio file.")
            return
        self._finish_media_load(file_path, self._pending_audio_autoplay)

    def _sync_media_mode_ui(self, is_video: bool):
        is_video = bool(is_video)
        self.header.set_video_mode(is_video)
        self.dashboard.cover_label.setVisible(not is_video)

    def _finish_media_load(self, file_path, autoplay):
        display_name = os.path.basename(file_path)
        if self._is_video_mode:
            display_name = os.path.basename(self.video_engine.video_path)
        self._sync_media_mode_ui(self._is_video_mode)
        self.content_stack.setCurrentIndex(1 if self._is_video_mode else 0)
        self.playlist_panel.set_playing_path(file_path)

        # Get artist/title for lyrics
        (
            tagged_artist,
            tagged_title,
            secondary_artists,
            featured_artists,
        ) = self._read_tagged_title_artist(
            self.video_engine.video_path if self._is_video_mode and self.video_engine.video_path else file_path
        )
        guessed_artist, guessed_title = self.lyrics_engine.guess_artist_title(file_path)
        primary_artist = tagged_artist or guessed_artist or ""
        title = tagged_title or guessed_title
        self._current_primary_artist = primary_artist
        self._current_secondary_artists = secondary_artists
        self._current_featured_artists = featured_artists
        self._current_artist = primary_artist
        self._current_title = title or ""
        if self._is_video_mode:
            self.current_cover_data = None
            self.dashboard.song_info.hide()
            self.dashboard.cover_label.clear()
            self.dashboard.title_label.setText(title or display_name)
            self.dashboard.artist_label.setText(
                self._format_artist_display(
                    primary_artist, secondary_artists, featured_artists
                ) or "Video"
            )
        else:
            self.dashboard.set_song_info_visible(True)
            self.dashboard.title_label.setText(title or display_name)
            self.dashboard.artist_label.setText(
                self._format_artist_display(
                    primary_artist, secondary_artists, featured_artists
                )
            )
            self._load_cover_art(file_path)

        # Update duration
        duration = self.audio.duration if self._audio_loaded else self.video_engine.duration
        dm, ds = divmod(int(duration), 60)
        self.dashboard.total_time.setText(f"{dm:02d}:{ds:02d}")
        self._last_total_time_text = f"{dm:02d}:{ds:02d}"
        self.dashboard.progress_slider.set_duration(duration)
        self._refresh_timeline_waveform(self._audio_load_generation)

        # Restore saved playback position if this load came from session restore.
        restore_pos = 0.0
        if (
            self._pending_restore_position is not None
            and self._pending_restore_position[0] == file_path
        ):
            _, raw_pos = self._pending_restore_position
            self._pending_restore_position = None
            if raw_pos and raw_pos > 0:
                if duration > 0 and raw_pos >= max(0.0, duration - 1.0):
                    restore_pos = 0.0
                else:
                    restore_pos = float(raw_pos)

        if restore_pos > 0:
            self.seek_pending = restore_pos
            rm, rs = divmod(int(restore_pos), 60)
            time_text = f"{rm:02d}:{rs:02d}"
            self.dashboard.current_time.setText(time_text)
            self._last_current_time_text = time_text
            if duration > 0:
                slider_val = int((restore_pos / duration) * 1000)
                self._last_slider_value = slider_val
                self.dashboard.progress_slider.blockSignals(True)
                self.dashboard.progress_slider.setValue(slider_val)
                self.dashboard.progress_slider.blockSignals(False)
            if self._is_video_mode:
                self.video_engine.restore_playback(restore_pos, autoplay)
            elif self._audio_loaded and self.audio._samplerate:
                with self.audio._lock:
                    self.audio._frame_pos = int(restore_pos * self.audio._samplerate)
                    self.audio._busy = True
                    self.audio._measured_latency = 0.0

        self.setWindowTitle(f"Nyimbo - {display_name}")
        self.new_cover_data = None
        self.dashboard.set_loading_state(False)
        
        if autoplay:
            if restore_pos > 0 and not self._is_video_mode and self._audio_loaded:
                self.audio.seek(restore_pos)
                self.seek_pending = None
            self._start_playback()
        else:
            self.header.set_play_icon(self.header.icon("play.png"))

        # First play with no chosen template: let the user pick one.
        # This must come after _start_playback(), which resets the stack.
        if (
            autoplay
            and not self._is_video_mode
            and not self._dashboard_template_id
        ):
            self.choose_dashboard_template()

        # Look for lyrics quickly on the UI thread (tags/sidecars only);
        # offload slow ffmpeg metadata probing for videos so playback starts right away.
        lrc_content = self.lyrics_engine.find_or_extract_lyrics(
            file_path, allow_subprocess=False
        )
        if lrc_content and lrc_content.strip():
            self.lyrics_engine.load_from_string(lrc_content)
            self.dashboard.set_timing_edit_available(self.lyrics_engine.has_lyrics())
            self.statusbar.showMessage("Loaded lyrics")
            if restore_pos > 0:
                current, idx = self.lyrics_engine.get_current_lyric(restore_pos * 1000)
                if current and idx >= 0:
                    prev_t = self.lyrics_engine.get_previous(idx) or ""
                    next_t = self.lyrics_engine.get_next(idx) or ""
                    word_idx = self.lyrics_engine.get_current_word_index(restore_pos * 1000, idx)
                    self.dashboard.animate_lyrics(current, prev_t, next_t, word_idx)
            self._start_word_alignment(file_path, lrc_content)
            self._refresh_video_caption()
            return

        if self._is_video_mode:
            request_id = self._audio_load_generation
            extractor = _VideoLyricsExtractWorker(request_id, file_path)
            self._video_lyrics_workers[request_id] = extractor
            extractor.signals.completed.connect(
                lambda rid, path, content, a=primary_artist, t=title, ap=autoplay, dn=display_name:
                    self._on_video_lyrics_extracted(rid, path, content, a, t, ap, dn)
            )
            self._audio_load_pool.start(extractor)
            return

        if autoplay and not self._is_video_mode:
            self.dashboard.set_current_lyric("Searching lyrics online...")
            self._start_lyrics_autofetch(file_path, primary_artist, title)
        else:
            self._lyrics_pending_fetch = (file_path, primary_artist, title)
            self.dashboard.set_current_lyric("Lyrics Not Found")

    def _on_video_lyrics_extracted(
        self, request_id, file_path, content, primary_artist, title, autoplay, display_name
    ):
        self._video_lyrics_workers.pop(request_id, None)
        if (
            request_id != self._audio_load_generation
            or file_path != self._current_media_path
            or self.lyrics_engine.has_lyrics()
        ):
            return
        if content and content.strip():
            self.lyrics_engine.load_from_string(content)
            self.dashboard.set_timing_edit_available(self.lyrics_engine.has_lyrics())
            self.statusbar.showMessage("Loaded lyrics")
            self._start_word_alignment(file_path, content)
            self._refresh_video_caption()
            return
        if autoplay:
            self.dashboard.set_current_lyric("Searching lyrics online...")
            self.statusbar.showMessage(
                f"Searching lyrics for: {primary_artist or '?'} - {title or display_name}..."
            )
            self._start_lyrics_autofetch(file_path, primary_artist, title)
        else:
            self._lyrics_pending_fetch = (file_path, primary_artist, title)
            self.dashboard.set_current_lyric("Lyrics Not Found")

    def _start_playback(self):
        """Start both audio and video with proper synchronization."""
        if self._is_video_mode:
            self.content_stack.setCurrentIndex(1)
            self.video_widget.show()
            self.video_engine.play()

            # Start audio immediately if loaded, otherwise wait
            if self._audio_loaded and self.audio.is_playing == False:
                self.audio.play()
                self._audio_started = True
            
            self.timer.start()
            self.header.set_play_icon(self.header.icon("pause.png"))
            self._sync_taskbar_playback_state(True)
            self._video_started = True
        else:
            # Audio only
            if self._audio_loaded:
                self.audio.play()
                self.content_stack.setCurrentIndex(0)
                self.timer.start()
                self.header.set_play_icon(self.header.icon("pause.png"))
                self._sync_taskbar_playback_state(True)
                self._audio_started = True

    def show_lyrics_view(self):
        if self._is_video_mode:
            self.content_stack.setCurrentIndex(1)
            return
        self.content_stack.setCurrentIndex(0)

    def _start_lyrics_autofetch(self, file_path, artist, title):
        self._start_lyrics_worker(file_path, artist, title)

    def check_online_lyrics(self, dialog):
        file_path = self._current_media_path
        if not file_path:
            dialog.set_online_lookup_result(error="No track is selected.")
            return
        artist, title = self._current_artist, self._current_title
        if not artist or not title:
            guessed_artist, guessed_title = self.lyrics_engine.guess_artist_title(
                file_path
            )
            artist = artist or guessed_artist
            title = title or guessed_title
        artist = artist or ""
        title = title or ""
        prompt = MetadataPrompt(
            self,
            file_path,
            artist,
            title,
            search_mode=True,
        )
        if (
            prompt.exec() != MetadataPrompt.DialogCode.Accepted
            or not prompt.accepted
        ):
            dialog.set_online_lookup_result(error="Lyrics search cancelled.")
            return
        artist, title = prompt.get_artist_title()
        dialog.online_status_label.setText("Searching online...")
        self._start_lyrics_worker(
            file_path,
            artist,
            title,
            force=True,
            persist=False,
            sync_dialog=dialog,
        )

    def _start_lyrics_worker(
        self,
        file_path,
        artist,
        title,
        manual=False,
        force=False,
        persist=False,
        sync_dialog=None,
    ):
        self._cancel_lyrics_fetch()
        worker = LyricsFetchWorker(
            self.lyrics_engine,
            file_path,
            artist,
            title,
            manual=manual,
            force=force,
            persist=persist,
            sync_dialog=sync_dialog,
        )
        self._lyrics_worker = worker
        self._lyrics_workers.add(worker)
        worker.finished.connect(self._on_lyrics_worker_finished)
        worker.start()

    def _cancel_lyrics_fetch(self):
        worker = self._lyrics_worker
        if worker is not None:
            worker.requestInterruption()
        self._lyrics_worker = None

    def _on_lyrics_worker_finished(self):
        worker = self.sender()
        if not isinstance(worker, LyricsFetchWorker):
            return
        self._lyrics_workers.discard(worker)
        if worker is not self._lyrics_worker:
            worker.deleteLater()
            return
        self._lyrics_worker = None
        if worker.file_path != self._current_media_path:
            worker.deleteLater()
            return
        if worker.sync_dialog is not None:
            error = None
            if not worker.content:
                error = (
                    "Online search failed. Please try again."
                    if worker.error is not None
                    else "No lyrics found. Check the artist and title, then search again."
                )
            worker.sync_dialog.set_online_lookup_result(worker.content, error)
            worker.deleteLater()
            return
        if worker.error is not None:
            error = f"Lyrics search failed: {worker.error}"
            self.statusbar.showMessage(error)
            self.dashboard.set_lyrics_not_found()
        elif worker.manual:
            self._on_manual_lyrics_fetch_finished(
                worker.file_path, worker.content, worker.artist, worker.title
            )
        else:
            self._on_lyrics_autofetch_finished(
                worker.file_path, worker.content, worker.artist, worker.title
            )
        worker.deleteLater()

    def _on_lyrics_autofetch_finished(self, file_path, content, artist, title):
        if file_path != self._current_media_path:
            return
        if content and content.strip():
            self.lyrics_engine.load_from_string(content)
            saved = self._save_lyrics_to_media(file_path, content)
            self.dashboard.set_timing_edit_available(self.lyrics_engine.has_lyrics())
            self.dashboard.set_current_lyric("")
            status = (
                "Lyrics found and saved."
                if saved
                else "Lyrics found, but could not be embedded in the media."
            )
            if self.lyrics_engine.last_persistence_error:
                status += " " + self.lyrics_engine.last_persistence_error
            self.statusbar.showMessage(status)
            if saved:
                self._start_word_alignment(file_path, content)
            self._refresh_video_caption()
        else:
            reason = self.lyrics_engine.last_error
            if reason:
                self.statusbar.showMessage(reason)
            if self._lyrics_sync_active:
                self.dashboard.set_lyrics_not_found()
                return
            self._prompt_manual_lyrics(file_path, artist, title)

    def _prompt_manual_lyrics(self, file_path, artist, title):
        if file_path != self._current_media_path:
            return
        self.statusbar.showMessage("No lyrics found automatically")
        self.dashboard.set_lyrics_not_found()
        prompt = MetadataPrompt(self, file_path, artist, title)
        if prompt.exec() == MetadataPrompt.DialogCode.Accepted:
            if prompt.sync_requested:
                self.upload_and_sync_lyrics()
            elif prompt.imported_lyrics is not None:
                if not self.lyrics_engine.load_from_string(prompt.imported_lyrics):
                    QMessageBox.warning(self, "Invalid lyrics", "The lyrics file could not be parsed.")
                elif not self._save_lyrics_to_media(file_path, prompt.imported_lyrics):
                    QMessageBox.critical(
                        self,
                        "Could not save lyrics",
                        self.lyrics_engine.last_persistence_error or "Lyrics could not be embedded in the media file.",
                    )
                else:
                    self.dashboard.set_timing_edit_available(True)
                    self.dashboard.set_current_lyric("")
                    self.statusbar.showMessage("Lyrics imported and embedded in the media.")
                    self._start_word_alignment(
                        file_path, prompt.imported_lyrics
                    )
                    self._refresh_video_caption()
            elif prompt.accepted:
                artist, title = prompt.get_artist_title()
                self.statusbar.showMessage(f"Searching lyrics for: {artist} - {title}")
                self.dashboard.set_current_lyric("Searching lyrics online...")
                self._start_manual_lyrics_fetch(file_path, artist, title)
            else:
                lrc_content = self.lyrics_engine.find_or_extract_lyrics(file_path)
                if lrc_content:
                    self.lyrics_engine.load_from_string(lrc_content)
                    self.dashboard.set_timing_edit_available(self.lyrics_engine.has_lyrics())
                    self.dashboard.set_current_lyric("")
                    self.statusbar.showMessage("Imported lyrics loaded.")
                    self._start_word_alignment(file_path, lrc_content)
                    self._refresh_video_caption()
                else:
                    self.dashboard.set_lyrics_not_found()
        else:
            self.dashboard.set_lyrics_not_found()

    def _start_manual_lyrics_fetch(self, file_path, artist, title):
        self._start_lyrics_worker(file_path, artist, title, manual=True, force=True)

    def _on_manual_lyrics_fetch_finished(self, file_path, content, artist, title):
        if file_path != self._current_media_path:
            return
        if content and content.strip():
            self.lyrics_engine.load_from_string(content)
            saved = self._save_lyrics_to_media(file_path, content)
            self.dashboard.set_timing_edit_available(self.lyrics_engine.has_lyrics())
            self.dashboard.set_current_lyric("")
            status = (
                "Lyrics downloaded and saved."
                if saved
                else "Lyrics downloaded, but could not be embedded in the media."
            )
            if self.lyrics_engine.last_persistence_error:
                status += " " + self.lyrics_engine.last_persistence_error
            self.statusbar.showMessage(status)
            if saved:
                self._start_word_alignment(file_path, content)
            self._refresh_video_caption()
        else:
            reason = self.lyrics_engine.last_error or "No lyrics found online"
            self.statusbar.showMessage(reason)
            self.dashboard.set_lyrics_not_found()
    
    def _read_tagged_title_artist(self, file_path):
        secondary = []
        featured = []
        try:
            ext = os.path.splitext(file_path)[1].lower()
            if ext == '.mp3':
                audio = MP3(file_path, ID3=ID3)
                if audio.tags:
                    title = str(audio.tags.get('TIT2', '')).strip()
                    artist, embedded_secondary = (
                        self._id3_primary_and_secondary_artists(audio.tags)
                    )
                    secondary = self._id3_artist_credit_values(
                        audio.tags, "SECONDARY_ARTISTS"
                    ) or embedded_secondary
                    featured = self._id3_artist_credit_values(
                        audio.tags, "FEATURED_ARTISTS"
                    )
                    return artist, title, secondary, featured
            elif ext == '.wav':
                audio = WAVE(file_path)
                if audio.tags:
                    title = str(audio.tags.get('TIT2', '')).strip()
                    artist, embedded_secondary = (
                        self._id3_primary_and_secondary_artists(audio.tags)
                    )
                    secondary = self._id3_artist_credit_values(
                        audio.tags, "SECONDARY_ARTISTS"
                    ) or embedded_secondary
                    featured = self._id3_artist_credit_values(
                        audio.tags, "FEATURED_ARTISTS"
                    )
                    return artist, title, secondary, featured
            elif ext == '.flac':
                audio = FLAC(file_path)
                title = (audio.get('title', [''])[0] or '').strip()
                artist, embedded_secondary = (
                    self._vorbis_primary_and_secondary_artists(audio)
                )
                secondary = self._vorbis_artist_credit_values(
                    audio, "secondary_artists"
                ) or embedded_secondary
                featured = self._vorbis_artist_credit_values(
                    audio, "featured_artists"
                )
                return artist, title, secondary, featured
            elif ext == '.ogg':
                audio = OggVorbis(file_path)
                title = (audio.get('title', [''])[0] or '').strip()
                artist, embedded_secondary = (
                    self._vorbis_primary_and_secondary_artists(audio)
                )
                secondary = self._vorbis_artist_credit_values(
                    audio, "secondary_artists"
                ) or embedded_secondary
                featured = self._vorbis_artist_credit_values(
                    audio, "featured_artists"
                )
                return artist, title, secondary, featured
            elif ext == '.m4a':
                audio = MP4(file_path)
                if audio.tags:
                    title = str(audio.tags.get('\xa9nam', [''])[0]).strip()
                    artist, embedded_secondary = (
                        self._mp4_primary_and_secondary_artists(audio.tags)
                    )
                    secondary = self._mp4_artist_credit_values(
                        audio.tags, "SECONDARY_ARTISTS"
                    ) or embedded_secondary
                    featured = self._mp4_artist_credit_values(
                        audio.tags, "FEATURED_ARTISTS"
                    )
                    return artist, title, secondary, featured
            elif ext in ('.mp4', '.avi', '.mkv', '.mov', '.webm'):
                name = os.path.splitext(os.path.basename(file_path))[0]
                return '', name, [], []
        except Exception as e:
            print(f"Could not read tagged title/artist for '{file_path}': {e}")
        return '', '', [], []

    @staticmethod
    def _extract_cover_art_bytes(file_path):
        """Return the highest-quality cover image bytes embedded or beside file_path."""
        ext = os.path.splitext(file_path)[1].lower()
        try:
            if ext == '.mp3':
                audio = MP3(file_path, ID3=ID3)
                if audio.tags:
                    apics = [
                        tag for tag in audio.tags.values()
                        if getattr(tag, 'FrameID', None) == 'APIC' and getattr(tag, 'data', None)
                    ]
                    if apics:
                        apics.sort(
                            key=lambda tag: (getattr(tag, 'type', 0) == 3, len(tag.data)),
                            reverse=True,
                        )
                        return bytes(apics[0].data)
            elif ext == '.flac':
                audio = FLAC(file_path)
                if audio.pictures:
                    pics = sorted(
                        audio.pictures,
                        key=lambda pic: (getattr(pic, 'type', 0) == 3, len(pic.data)),
                        reverse=True,
                    )
                    return bytes(pics[0].data)
            elif ext in ('.m4a', '.mp4'):
                audio = MP4(file_path)
                if audio.tags and 'covr' in audio.tags and audio.tags['covr']:
                    best = max(audio.tags['covr'], key=lambda item: len(bytes(item)))
                    return bytes(best)
            elif ext == '.ogg':
                audio = OggVorbis(file_path)
                if audio.tags and audio.tags.get('metadata_block_picture'):
                    best_data = None
                    best_score = (-1, -1)
                    for encoded in audio.tags.get('metadata_block_picture'):
                        raw = base64.b64decode(encoded)
                        if len(raw) < 32:
                            continue
                        pic_type = int.from_bytes(raw[0:4], 'big')
                        mime_len = int.from_bytes(raw[4:8], 'big')
                        pos = 8 + mime_len
                        if pos + 4 > len(raw):
                            continue
                        desc_len = int.from_bytes(raw[pos:pos + 4], 'big')
                        pos += 4 + desc_len + 16
                        if pos + 4 > len(raw):
                            continue
                        pic_len = int.from_bytes(raw[pos:pos + 4], 'big')
                        pos += 4
                        pic_bytes = raw[pos:pos + pic_len]
                        score = (1 if pic_type == 3 else 0, len(pic_bytes))
                        if pic_bytes and score > best_score:
                            best_score = score
                            best_data = pic_bytes
                    if best_data:
                        return best_data
        except Exception as e:
            print(f"Could not load cover art for '{file_path}': {e}")

        folder = os.path.dirname(os.path.abspath(file_path))
        try:
            entries = os.listdir(folder)
        except OSError:
            entries = []
        image_exts = ('.png', '.jpg', '.jpeg', '.webp', '.bmp')
        candidates = [e for e in entries if e.lower().endswith(image_exts)]
        for preferred in ('cover', 'folder', 'album', 'front'):
            for candidate in candidates:
                if os.path.splitext(candidate)[0].lower() == preferred:
                    try:
                        with open(os.path.join(folder, candidate), 'rb') as handle:
                            return handle.read()
                    except OSError:
                        pass
        return None

    def _load_cover_art(self, file_path):
        dpr = self.dashboard.cover_label.devicePixelRatioF()
        cover_data = self._extract_cover_art_bytes(file_path)
        if cover_data:
            pixmap = high_quality_cover_pixmap(
                cover_data, 44, 44, dpr=dpr, crop_square=True
            )
            if not pixmap.isNull():
                self.dashboard.cover_label.setPixmap(pixmap)
                self.current_cover_data = cover_data
                return
        self.current_cover_data = None
        self.dashboard.cover_label.setPixmap(
            high_quality_cover_pixmap(
                resource_path("assets/icons/song.png"), 44, 44, dpr=dpr
            )
        )
    
    def toggle_playback(self):
        if self._audio_loading:
            self._pending_audio_autoplay = not self._pending_audio_autoplay
            icon_name = (
                "pause.png" if self._pending_audio_autoplay else "play.png"
            )
            self.header.set_play_icon(
                QIcon(resource_path(f"assets/icons/{icon_name}"))
            )
            self._sync_taskbar_playback_state(self._pending_audio_autoplay)
            return

        if self._is_video_mode:
            if self.video_engine.is_playing:
                # Pause
                self.video_engine.pause()
                if self._audio_loaded:
                    self.audio.pause()
                self.settings.setValue(
                    "playback/position", self._get_savable_playback_position()
                )
                self.timer.stop()
                self.dashboard.progress_slider.clear_spectrum()
                self.dashboard.template_stage.clear_audio_levels()
                self.header.set_play_icon(self.header.icon("play.png"))
                self._sync_taskbar_playback_state(False)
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
                self.header.set_play_icon(self.header.icon("pause.png"))
                self._sync_taskbar_playback_state(True)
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
            self.settings.setValue(
                "playback/position", self._get_savable_playback_position()
            )
            self.timer.stop()
            self.dashboard.progress_slider.clear_spectrum()
            self.dashboard.template_stage.clear_audio_levels()
            self.header.set_play_icon(self.header.icon("play.png"))
            self._sync_taskbar_playback_state(False)
            self._audio_started = False
        else:
            first_play = not self.audio.started
            if self.seek_pending is not None:
                self.audio.seek(self.seek_pending)
                self.seek_pending = None
            elif first_play:
                self.audio.play()
            else:
                self.audio.resume()
            self.timer.start()
            self.header.set_play_icon(self.header.icon("pause.png"))
            self._sync_taskbar_playback_state(True)
            self.show_lyrics_view()
            if not self._dashboard_template_id:
                self.choose_dashboard_template()
            self._audio_started = True
            
            if first_play and self._lyrics_pending_fetch:
                file_path, artist, title = self._lyrics_pending_fetch
                self._lyrics_pending_fetch = None
                if file_path == self._current_media_path:
                    self.dashboard.set_current_lyric("Searching lyrics online...")
                    self.statusbar.showMessage(f"Searching lyrics for: {artist or '?'} - {title or ''}...")
                    self._start_lyrics_autofetch(file_path, artist, title)
    
    def stop_playback(self):
        if self._floating_video_window is not None:
            self._return_video_to_main(show_main=True)
        self._audio_load_generation += 1
        self._audio_loading = False
        self._audio_load_pool.clear()
        self._audio_load_workers.clear()
        self.timer.stop()
        self.audio.stop()
        self.video_engine.stop()
        self._is_video_mode = False
        self._sync_media_mode_ui(False)
        self._audio_loaded = False
        self._video_started = False
        self._audio_started = False
        self.header.set_play_icon(self.header.icon("play.png"))
        self._sync_taskbar_playback_state(False)
        self.floating_lyrics.clear_lyrics()
        self.floating_lyrics.hide()
        self.dashboard.progress_slider.setValue(0)
        self.dashboard.progress_slider.clear_spectrum()
        self.dashboard.progress_slider.clear_waveform()
        self.dashboard.template_stage.clear_audio_levels()
        self.dashboard.current_time.setText("00:00")
        self._last_current_time_text = "00:00"
        self._last_slider_value = 0
        self.dashboard.set_prev_lyric("")
        self.dashboard.set_next_lyric("")
        self.seek_pending = None
        self._pending_restore_position = None
        self.clear_loop_section(silent=True)
        self.settings.setValue("playback/position", 0.0)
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
            self.header.set_play_icon(self.header.icon("pause.png"))
            self._sync_taskbar_playback_state(True)
    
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
            is_playing = self._is_media_playing()
            if is_playing:
                # Seek both audio and video to the same position while playing
                if self._is_video_mode:
                    self.video_engine.seek(self.seek_pending)
                    if self._audio_loaded:
                        self.audio.seek(self.seek_pending)
                elif self._audio_loaded:
                    self.audio.seek(self.seek_pending)
                self.seek_pending = None
                if not self.timer.isActive():
                    self.timer.start()
                self.header.set_play_icon(self.header.icon("pause.png"))
                self._sync_taskbar_playback_state(True)
            elif self._is_video_mode:
                # Preview video frame while paused, keeping seek_pending for resume
                self.video_engine.seek(self.seek_pending)
    
    def change_volume(self, value):
        self.audio.set_volume(value / 100)
        self.video_engine.set_volume(value / 100)
        icons = {0: "muted", 30: "low", 70: "medium"}
        icon = "high"
        for t, n in icons.items():
            if value <= t: icon = n; break
        self.header.set_volume_icon(
            self.header.icon(f"audio-volume-{icon}.png")
        )
    
    def change_font_size(self, size):
        size = max(12, min(48, int(size)))
        self.dashboard.set_lyric_font_size(size)
        self.settings.setValue("lyrics/font_size", size)
    
    def _refresh_timeline_waveform(self, expected_generation=None, attempt=0):
        if (
            expected_generation is not None
            and expected_generation != self._audio_load_generation
        ):
            return
        if not self._audio_loaded:
            return
        envelope = self.audio.get_waveform_envelope(bins=144)
        if envelope:
            self.dashboard.progress_slider.set_waveform(envelope)
        prog = getattr(self.audio, "_progressive", None)
        if prog is not None and not prog.done and attempt < 12:
            gen = self._audio_load_generation
            QTimer.singleShot(
                300,
                lambda g=gen, a=attempt + 1: self._refresh_timeline_waveform(g, a),
            )

    def _on_video_finished(self):
        self._on_song_finished()

    def _on_video_position_changed(self, position):
        """Drive video captions from each rendered frame's timestamp."""
        if (
            self._lyrics_sync_active
            or not self.video_widget.is_captions_enabled()
            or not self.lyrics_engine.has_lyrics()
        ):
            return
        current, idx = self.lyrics_engine.get_current_lyric(position * 1000)
        active_word = self.lyrics_engine.get_current_word_index(
            position * 1000, idx
        )
        caption_text = current if (current and idx >= 0) else ""
        caption_key = (caption_text, active_word)
        if caption_key == self._last_video_caption:
            return
        self._last_video_caption = caption_key
        self.video_widget.update_lyrics(
            caption_text,
            active_word_index=active_word,
        )
    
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

        # Enforce active A-B section loop (paused while user is actively dragging A/B handles)
        loop_start = getattr(self, "_loop_start", None)
        loop_end = getattr(self, "_loop_end", None)
        if (
            not getattr(self, "_loop_adjusting", False)
            and loop_start is not None
            and loop_end is not None
            and loop_end > loop_start
            and pos >= loop_end - 0.04
        ):
            if self._is_video_mode:
                self.video_engine.seek(loop_start)
                if self._audio_loaded:
                    self.audio.seek(loop_start)
            elif self._audio_loaded:
                self.audio.seek(loop_start)
            pos = loop_start

        # Check if song finished
        if self._audio_loaded and not self.audio.is_busy() and pos > 0.2:
            self._on_song_finished()
            return
        
        if not self._audio_loaded and self._is_video_mode:
            if self.video_engine.duration > 0 and pos >= self.video_engine.duration:
                self._on_song_finished()
                return

        recording = bool(
            getattr(self, "video_recorder", None) and self.video_recorder.is_recording
        )
        ui_active = self._is_ui_actively_visible()

        current_levels = None
        current_beat = 0.0
        if self._audio_loaded and self.audio.is_playing and (ui_active or recording):
            current_levels, current_beat = self.audio.get_visualizer_data()
            self.dashboard.progress_slider.set_spectrum(current_levels)
            self.dashboard.progress_slider.set_beat_level(current_beat)
            self.dashboard.template_stage.set_audio_levels(current_levels, current_beat)
            header = getattr(self, "header", None)
            if header is not None and hasattr(header, "set_play_beat_level"):
                header.set_play_beat_level(current_beat)

        if self._is_video_mode:
            self._on_video_position_changed(pos)

        if (
            self._is_video_mode
            and self._floating_video_window is not None
            and self._floating_video_window.isVisible()
            and not recording
        ):
            return

        # Update position display only when visible/active
        pos_ms = pos * 1000
        if ui_active or recording:
            m, s = divmod(int(pos), 60)
            duration = self.audio.duration if self._audio_loaded else (self.video_engine.duration if self._is_video_mode else 0)
            
            if duration > 0:
                dm, ds = divmod(int(duration), 60)
                total_text = f"{dm:02d}:{ds:02d}"
                if total_text != self._last_total_time_text:
                    self._last_total_time_text = total_text
                    self.dashboard.total_time.setText(total_text)
                current_text = f"{m:02d}:{s:02d}"
                if current_text != self._last_current_time_text:
                    self._last_current_time_text = current_text
                    self.dashboard.current_time.setText(current_text)
                slider_value = int((pos / duration) * 1000)
                if slider_value != self._last_slider_value:
                    self._last_slider_value = slider_value
                    self.dashboard.progress_slider.blockSignals(True)
                    self.dashboard.progress_slider.setValue(slider_value)
                    self.dashboard.progress_slider.blockSignals(False)

        # Update lyrics
        current_text, prev_text, nxt_text = "", "", ""

        if self.lyrics_engine.has_lyrics():
            current, idx = self.lyrics_engine.get_current_lyric(pos_ms)
            if current and idx >= 0:
                current_text = current
                prev_text = self.lyrics_engine.get_previous(idx) or ""
                nxt_text = self.lyrics_engine.get_next(idx) or ""

                if ui_active or recording:
                    active_word = self.lyrics_engine.get_current_word_index(
                        pos_ms, idx
                    )
                    self.dashboard.animate_lyrics(
                        current_text, prev_text, nxt_text, active_word
                    )
                    
                if hasattr(self, 'floating_lyrics') and self.floating_lyrics.isVisible():
                    self.floating_lyrics.update_lyrics(current_text, prev_text, nxt_text)

        if recording:
            self.video_recorder.write_frame(
                current_text,
                prev_text,
                nxt_text,
                position_seconds=pos,
                spectrum=current_levels,
                beat_level=current_beat,
            )

    def _on_song_finished(self):
        if self._lyrics_sync_active:
            self._lyrics_sync_song_finished = True
            return
        if getattr(self, "_loop_adjusting", False):
            return
        if self._song_finish_guard:
            return
        self._song_finish_guard = True
        self.timer.stop()
        self.floating_lyrics.clear_lyrics()

        if self.video_recorder.is_recording:
            song_title = self.dashboard.title_label.text()
            if hasattr(self.video_recorder, "stop_recording"):
                self.video_recorder.stop_recording()
            if hasattr(self, "_update_playback_timer_rate"):
                self._update_playback_timer_rate()
            if hasattr(self, "_reset_record_button"):
                self._reset_record_button()
            if (
                getattr(self, "_youtube_token_path", "")
                and os.path.isfile(self._youtube_token_path)
            ):
                self._prompt_after_recording(song_title, automatic=True)
            else:
                default_path = self._default_video_export_path(song_title)
                output_path, _ = QFileDialog.getSaveFileName(
                    self,
                    "Export Lyrics Video",
                    default_path,
                    "MP4 Video (*.mp4);;All Files (*)",
                )
                if output_path:
                    if not os.path.splitext(output_path)[1]:
                        output_path += ".mp4"
                    self._begin_video_export(output_path, song_title, automatic=True)
                else:
                    if hasattr(self.video_recorder, "cleanup"):
                        self.video_recorder.cleanup()
                    if hasattr(self, "statusBar"):
                        self.statusBar().showMessage("Recording export canceled.", 10000)

        loop_start = getattr(self, "_loop_start", None)
        loop_end = getattr(self, "_loop_end", None)
        if (
            loop_start is not None
            and loop_end is not None
            and loop_end > loop_start
        ):
            self._song_finish_guard = False
            if self._is_video_mode:
                self.video_engine.seek(loop_start)
                if self._audio_loaded:
                    self.audio.seek(loop_start)
                self.video_engine.play()
            elif self._audio_loaded:
                self.audio.seek(loop_start)
            self.timer.start()
            return

        if self.repeat_mode == 1:
            self._song_finish_guard = False
            if self._is_video_mode:
                self.video_engine.seek(0)
                self.video_engine.play()
            elif self._audio_loaded:
                self.audio.seek(0)
            self.timer.start()
            return

        self.audio.stop()
        self.video_engine.stop()
        if hasattr(self, "_sync_taskbar_playback_state"):
            self._sync_taskbar_playback_state(False)
        self._advance_to_next(auto=True)

    def _default_video_export_path(self, song_title):
        output_dir = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.MoviesLocation
        )
        if not output_dir:
            output_dir = os.path.join(os.path.expanduser("~"), "Videos")
        os.makedirs(output_dir, exist_ok=True)

        primary = self._current_primary_artist or self._current_artist
        artists = self._clean_artist_values(
            [primary, *(self._current_secondary_artists or [])]
        )
        featured = self._clean_artist_values(self._current_featured_artists)
        title = (song_title or self._current_title or "").strip()
        if not title or title == "No track selected":
            title = "nyimbo_lyrics"
        if featured:
            title += " feat. " + " & ".join(featured)
        stem = " - ".join(
            part for part in (" & ".join(artists), title) if part
        )
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", stem).strip(" .")
        if not stem:
            stem = "nyimbo_lyrics"
        stem = f"{stem} (Official Nyimbo Lyric Video)"
        output_path = os.path.join(output_dir, f"{stem}.mp4")
        suffix = 2
        while os.path.exists(output_path):
            output_path = os.path.join(output_dir, f"{stem} ({suffix}).mp4")
            suffix += 1
        return output_path

    def _reset_record_button(self):
        if hasattr(self, "dashboard") and hasattr(self.dashboard, "set_recording_state"):
            self.dashboard.set_recording_state(False)
        rec_btn = getattr(self.header, "record_btn", None)
        if rec_btn is not None:
            rec_btn.setIcon(self.header.icon("record.png"))
            rec_btn.setText("Record")
            rec_btn.setStyleSheet("")
            rec_btn.setToolTip("Record lyrics video")

    def _prompt_after_recording(self, song_title, automatic=False):
        self._reset_record_button()
        default_path = self._default_video_export_path(song_title)
        youtube_connected = bool(
            getattr(self, "_youtube_token_path", "")
            and os.path.isfile(self._youtube_token_path)
        )

        if not youtube_connected:
            file_path, _ = QFileDialog.getSaveFileName(
                self,
                "Export Lyrics Video",
                default_path,
                "MP4 Video (*.mp4);;All Files (*)",
            )
            if file_path:
                self._begin_video_export(file_path, song_title, automatic=automatic)
            else:
                self.video_recorder.cleanup()
                self.statusBar().showMessage("Recording export canceled.", 10000)
            return

        choice_dialog = QMessageBox(self)
        choice_dialog.setWindowTitle("Recording complete")
        choice_dialog.setText(
            f'Recording finished for "{song_title}".\n\n'
            "Would you like to export the video or upload it directly to YouTube?"
        )
        export_button = choice_dialog.addButton(
            "Export Video",
            QMessageBox.ButtonRole.AcceptRole,
        )
        upload_button = choice_dialog.addButton(
            "Upload to YouTube",
            QMessageBox.ButtonRole.ActionRole,
        )
        choice_dialog.addButton(
            "Cancel",
            QMessageBox.ButtonRole.RejectRole,
        )
        choice_dialog.exec()
        clicked = choice_dialog.clickedButton()

        if clicked == export_button:
            file_path, _ = QFileDialog.getSaveFileName(
                self,
                "Export Lyrics Video",
                default_path,
                "MP4 Video (*.mp4);;All Files (*)",
            )
            if file_path:
                self._begin_video_export(file_path, song_title, automatic=automatic)
            else:
                self.video_recorder.cleanup()
                self.statusBar().showMessage("Recording export canceled.", 10000)
            return

        if clicked == upload_button:
            upload_dialog = YouTubeUploadDialog(default_path, self)
            if upload_dialog.exec() != QDialog.DialogCode.Accepted:
                self.video_recorder.cleanup()
                self.statusBar().showMessage("YouTube upload canceled.", 10000)
                return
            client_secrets_path, client_config = self._resolve_youtube_auth()
            if not client_secrets_path and not client_config:
                self.video_recorder.cleanup()
                return
            title, description, visibility = upload_dialog.upload_details()
            fd, temp_upload_path = tempfile.mkstemp(
                prefix="nyimbo_youtube_",
                suffix=".mp4",
            )
            os.close(fd)
            self._pending_youtube_upload = {
                "title": title,
                "description": description,
                "visibility": visibility,
                "client_secrets_path": client_secrets_path,
                "client_config": client_config,
                "temp_video_path": temp_upload_path,
            }
            if not self._begin_video_export(
                temp_upload_path,
                song_title,
                automatic=automatic,
            ):
                self._pending_youtube_upload = None
                if os.path.exists(temp_upload_path):
                    os.remove(temp_upload_path)
            return

        self.video_recorder.cleanup()
        self.statusBar().showMessage("Recording discarded.", 10000)

    def _begin_video_export(self, output_path, song_title, automatic=False, fps=None):
        if (
            self._video_export_worker is not None
            and self._video_export_worker.isRunning()
        ):
            return False
        if not os.path.splitext(output_path)[1]:
            output_path += ".mp4"

        self._reset_record_button()

        # OBS-style instant save when audio was already muxed live during recording
        if getattr(self.video_recorder, "_audio_muxed_live", False):
            self._video_export_title = song_title
            self._video_export_automatic = automatic
            try:
                final_path = self.video_recorder.save_recording(output_path)
            except Exception as error:
                self._on_video_export_completed(False, str(error))
                return False
            self._on_video_export_completed(True, final_path)
            return True

        rec_btn = getattr(self.header, "record_btn", None)
        if rec_btn is not None:
            rec_btn.setEnabled(False)

        self._video_export_title = song_title
        self._video_export_automatic = automatic
        self._video_export_worker = VideoExportWorker(
            self.video_recorder,
            output_path,
            self.audio.file_path,
            fps,
            parent=self,
        )
        self._show_status_message(
            f'Saving "{song_title}" to {output_path}...'
        )
        self._video_export_progress_dialog = None
        self._video_export_worker.export_completed.connect(
            self._on_video_export_completed
        )
        self._video_export_worker.start()
        return True

    @pyqtSlot(int)
    def _on_video_export_progress(self, progress):
        dialog = self._video_export_progress_dialog
        if dialog is not None:
            dialog.setValue(progress)
            dialog.setLabelText(
                f'Exporting "{self._video_export_title}"...'
            )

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
        paths = self.playlist_panel.get_playable_paths()
        if not paths:
            return
        try:
            current_index = paths.index(self._current_media_path)
        except ValueError:
            return
        for previous_index in range(current_index - 1, -1, -1):
            file_path = paths[previous_index]
            if os.path.exists(file_path):
                self.load_audio(file_path)
                return

    def next_song(self):
        self._advance_to_next(auto=False)

    def _advance_to_next(self, auto: bool):
        paths = self.playlist_panel.get_playable_paths()
        count = len(paths)
        if not count:
            if auto:
                self.stop_playback()
            return

        try:
            current_index = paths.index(self._current_media_path)
        except ValueError:
            current_index = -1

        if self.shuffle_mode and count > 1:
            for _ in range(count):
                next_index = self._next_shuffle_row(current_index, count)
                if next_index is None:
                    break
                file_path = paths[next_index]
                if os.path.exists(file_path):
                    self.load_audio(file_path)
                    return
        else:
            start_index = current_index + 1
            indices = list(range(start_index, count))
            if self.repeat_mode == 2:
                indices.extend(range(0, start_index))
            for next_index in indices:
                file_path = paths[next_index]
                if os.path.exists(file_path):
                    self.load_audio(file_path)
                    return
        if auto:
            if self.repeat_mode != 2:
                self.stop_playback()

    def _next_shuffle_row(self, current_row: int, count: int):
        if not self._shuffle_bag:
            import random
            self._shuffle_bag = [i for i in range(count) if i != current_row]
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
        if (
            self._floating_video_window is not None
            and self._floating_video_window.isVisible()
        ):
            self._save_session()
            self._main_hidden_for_video_popout = True
            self.hide()
            QTimer.singleShot(
                0, self._floating_video_window._force_show_unminimized
            )
            self._sync_floating_lyrics_visibility()
            event.ignore()
            return

        if (
            self._video_export_worker is not None
            and self._video_export_worker.isRunning()
        ):
            self.statusBar().showMessage(
                "Wait for the video export to finish before closing Nyimbo."
            )
            event.ignore()
            return

        if self._youtube_worker is not None:
            self.statusBar().showMessage(
                "Wait for the YouTube connection or upload to finish before closing Nyimbo."
            )
            event.ignore()
            return

        self._save_session()
        self.playlist_panel.cancel_library_scan()
        if self._update_check_timer.isActive():
            self._update_check_timer.stop()
        if self._update_check_worker is not None and self._update_check_worker.isRunning():
            self._update_check_worker.wait(500)
        if self._update_download_worker is not None and self._update_download_worker.isRunning():
            self._update_download_worker.cancel()
            self._update_download_worker.wait(500)
        self.floating_lyrics.close()
        self.timer.stop()
        self._audio_load_generation += 1
        self._audio_load_pool.clear()
        self._audio_load_workers.clear()
        self.video_engine.cleanup()
        self._cancel_lyrics_fetch()
        if self._word_alignment_worker is not None:
            self._word_alignment_worker.cancel()
        self._pending_word_alignment = None
        for worker in tuple(self._lyrics_workers):
            worker.requestInterruption()
            worker.wait()
        if not self.video_recorder.finish_recording():
            QMessageBox.warning(
                self,
                "Recording issue",
                "The recording could not be finalized. "
                f"{self.video_recorder.last_error or ''}",
            )
        self.audio.cleanup()
        self._taskbar_toolbar.cleanup()
        event.accept()

    @pyqtSlot(bool, str)
    def _on_video_export_completed(self, succeeded, result):
        worker = self._video_export_worker
        self._video_export_worker = None
        song_title = self._video_export_title
        automatic = self._video_export_automatic
        pending_upload = self._pending_youtube_upload
        self._video_export_title = ""
        self._video_export_automatic = False
        self._pending_youtube_upload = None
        progress_dialog = self._video_export_progress_dialog
        self._video_export_progress_dialog = None
        if progress_dialog is not None:
            progress_dialog.close()
            progress_dialog.deleteLater()
        if worker is not None:
            worker.wait()
            worker.deleteLater()
        self.video_recorder.cleanup()
        rec_btn = getattr(self.header, "record_btn", None)
        if rec_btn is not None:
            rec_btn.setEnabled(True)

        if succeeded:
            if pending_upload is not None:
                self._start_youtube_worker(
                    pending_upload["client_secrets_path"],
                    action="upload",
                    video_path=result,
                    title=pending_upload["title"],
                    description=pending_upload["description"],
                    visibility=pending_upload["visibility"],
                    client_config=pending_upload["client_config"],
                    cleanup_video_path=pending_upload["temp_video_path"],
                )
                return

            status = (
                f'Saved "{song_title}" to {result}'
            )
            self._show_status_message(status, 15000)
            self.playlist_panel.add_item(result)
        else:
            if pending_upload is not None:
                temp_path = pending_upload.get("temp_video_path")
                if temp_path and os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass
            self._show_status_message(
                f'Export failed for "{song_title}".',
                15000,
            )
            QMessageBox.critical(
                self,
                "Export failed",
                f'Could not export "{song_title}":\n{result}',
            )

    def _get_savable_playback_position(self):
        if not self._current_media_path:
            return 0.0
        if (
            self._pending_restore_position is not None
            and self._pending_restore_position[0] == self._current_media_path
        ):
            return max(0.0, float(self._pending_restore_position[1]))
        if self.seek_pending is not None:
            return max(0.0, float(self.seek_pending))
        if self._is_video_mode:
            return max(0.0, float(self.video_engine.get_position()))
        if self._audio_loaded:
            return max(0.0, float(self.audio.get_position()))
        return 0.0

    def _save_session(self):
        self.settings.setValue(
            "playlist/paths", self.playlist_panel.get_session_paths()
        )
        self.settings.setValue(
            "playlist/current_path", self._current_media_path or ""
        )
        self.settings.setValue(
            "playback/position", self._get_savable_playback_position()
        )
        self.settings.setValue("playback/volume", self.header.volume_slider.value())
        self.settings.setValue("playback/repeat_mode", self.repeat_mode)
        self.settings.setValue("playback/shuffle_mode", self.shuffle_mode)
        self.settings.setValue("ui/dark_mode", self.dark_mode)
        self.settings.setValue("video/captions_enabled", self._video_captions_enabled)
        self.settings.setValue("ui/geometry", self.saveGeometry())

    def _restore_session(self):
        paths = self.settings.value("playlist/paths", [])
        if isinstance(paths, str):
            paths = [paths] if paths else []
        for p in paths or []:
            if p and os.path.exists(p):
                if os.path.isdir(p):
                    self.playlist_panel.add_album(
                        p, select_tab=False, load_first_audio=False
                    )
                elif os.path.isfile(p):
                    self.playlist_panel.add_item(p, select_tab=False)
        self.header.volume_slider.setValue(self.settings.value("playback/volume", 80, type=int))
        self.repeat_mode = self.settings.value("playback/repeat_mode", 0, type=int)
        if self.repeat_mode not in (0, 1, 2):
            self.repeat_mode = 0
        self._update_repeat_button()
        self.shuffle_mode = self.settings.value("playback/shuffle_mode", False, type=bool)
        self.header.shuffle_btn.setToolTip(f"Shuffle: {'On' if self.shuffle_mode else 'Off'}")
        self.dark_mode = self.settings.value("ui/dark_mode", False, type=bool)
        self._on_video_captions_toggled(
            self.settings.value("video/captions_enabled", True, type=bool)
        )
        geometry = self.settings.value("ui/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        current_path = self.settings.value("playlist/current_path", "", type=str)
        saved_position = self.settings.value("playback/position", 0.0, type=float)
        if current_path and os.path.isfile(current_path):
            if saved_position and saved_position > 0:
                self._pending_restore_position = (
                    os.path.abspath(current_path),
                    float(saved_position),
                )
            self.load_audio(current_path, autoplay=False)
        elif self.playlist_panel.list_widget.count() > 0:
            self.playlist_panel._set_current_tab(0)
        elif self.playlist_panel.singles_list.count() > 0:
            self.playlist_panel._set_current_tab(2)
        elif self.playlist_panel.videos_list.count() > 0:
            self.playlist_panel._set_current_tab(1)
        else:
            self.playlist_panel._set_current_tab(0)

import os

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer


class VideoEngine(QObject):
    """Video playback through Qt Multimedia's asynchronous media backend."""

    video_finished = pyqtSignal()
    position_changed = pyqtSignal(float)
    duration_changed = pyqtSignal(float)
    error_occurred = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.video_path = None
        self.duration = 0.0
        self.is_playing = False
        self._pending_playback_restore = None

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.8)
        self.player.setAudioOutput(self.audio_output)

        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.errorOccurred.connect(self._on_error)

    def load(self, file_path):
        if not os.path.isfile(file_path):
            return False

        self.unload()
        self.video_path = file_path
        self.duration = 0.0
        self.is_playing = False
        self.player.setSource(QUrl.fromLocalFile(os.path.abspath(file_path)))
        return True

    def unload(self):
        self._pending_playback_restore = None
        self.player.stop()
        self.player.setSource(QUrl())
        self.video_path = None
        self.duration = 0.0
        self.is_playing = False

    def set_video_output(self, widget):
        self.player.setVideoOutput(widget)

    def play(self, start_position=0):
        if not self.video_path:
            return
        if start_position > 0:
            self.seek(start_position)
        self.player.play()

    def pause(self):
        self.player.pause()

    def resume(self):
        self.player.play()

    def stop(self):
        self.unload()

    def seek(self, position_seconds):
        self.player.setPosition(max(0, round(position_seconds * 1000)))

    def restore_playback(self, position_seconds, was_playing):
        self._pending_playback_restore = (
            max(0, round(position_seconds * 1000)),
            bool(was_playing),
        )
        self._restore_playback_if_ready()

    def get_position(self):
        return self.player.position() / 1000.0

    def set_volume(self, volume):
        self.audio_output.setVolume(max(0.0, min(1.0, float(volume))))

    def _on_position_changed(self, position_ms):
        self.position_changed.emit(position_ms / 1000.0)

    def _on_duration_changed(self, duration_ms):
        self.duration = duration_ms / 1000.0
        self.duration_changed.emit(self.duration)

    def _on_playback_state_changed(self, state):
        self.is_playing = state == QMediaPlayer.PlaybackState.PlayingState

    def _on_media_status_changed(self, status):
        if status in (
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        ):
            self._restore_playback_if_ready()
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.is_playing = False
            self.video_finished.emit()

    def _restore_playback_if_ready(self):
        if self._pending_playback_restore is None:
            return
        if self.player.mediaStatus() not in (
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        ):
            return

        position_ms, was_playing = self._pending_playback_restore
        self._pending_playback_restore = None
        self.player.setPosition(position_ms)
        if was_playing:
            self.player.play()

    def _on_error(self, error, error_string):
        if error != QMediaPlayer.Error.NoError:
            self.error_occurred.emit(error_string or "Video playback failed.")

    def cleanup(self):
        self.stop()

    @staticmethod
    def is_video_file(file_path):
        video_extensions = ('.mp4', '.avi', '.mkv', '.mov', '.webm', '.flv', '.wmv')
        return file_path.lower().endswith(video_extensions)

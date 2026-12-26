import os
import threading
import time

import numpy as np
from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QAudioFormat, QAudioOutput, QMediaPlayer

from core.audio_visualizer import analyze_audio_chunk, SPECTRUM_BAR_COUNT

try:
    from PyQt6.QtMultimedia import QAudioBufferOutput
except ImportError:
    QAudioBufferOutput = None


class VideoEngine(QObject):
    """Video playback through Qt Multimedia's asynchronous media backend."""

    video_finished = pyqtSignal()
    position_changed = pyqtSignal(float)
    duration_changed = pyqtSignal(float)
    error_occurred = pyqtSignal(str)
    spectrum_changed = pyqtSignal(object, float)

    def __init__(self):
        super().__init__()
        self.video_path = None
        self.duration = 0.0
        self.is_playing = False
        self._pending_playback_restore = None
        self._audio_envelope = 0.0
        self._audio_envelope_lock = threading.Lock()
        self._last_spectrum_ts = 0.0
        self._spectrum_enabled = True

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.8)
        self.player.setAudioOutput(self.audio_output)
        self.audio_buffer_output = (
            QAudioBufferOutput(self)
            if QAudioBufferOutput is not None
            and hasattr(self.player, "setAudioBufferOutput")
            else None
        )
        if self.audio_buffer_output is not None:
            self.player.setAudioBufferOutput(self.audio_buffer_output)
            self.audio_buffer_output.audioBufferReceived.connect(
                self._on_audio_buffer_received
            )

        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.errorOccurred.connect(self._on_error)

    def load(self, file_path):
        if not os.path.isfile(file_path):
            return False

        if self.video_path is not None:
            self.unload()
        else:
            self._pending_playback_restore = None
            self._reset_audio_envelope()
        self.video_path = file_path
        self.duration = 0.0
        self.is_playing = False
        self.player.setSource(QUrl.fromLocalFile(os.path.abspath(file_path)))
        return True

    def set_spectrum_enabled(self, enabled: bool):
        self._spectrum_enabled = bool(enabled)

    def unload(self):
        self._pending_playback_restore = None
        self.player.stop()
        self.player.setSource(QUrl())
        self.video_path = None
        self.duration = 0.0
        self.is_playing = False
        self._reset_audio_envelope()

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
        self._reset_audio_envelope()

    def resume(self):
        self.player.play()

    def stop(self):
        self.unload()

    def seek(self, position_seconds):
        self.player.setPosition(max(0, round(position_seconds * 1000)))
        self._reset_audio_envelope()

    def _reset_audio_envelope(self):
        with self._audio_envelope_lock:
            self._audio_envelope = 0.0
        self.spectrum_changed.emit(
            np.zeros(SPECTRUM_BAR_COUNT, dtype=np.float32),
            0.0,
        )

    def _on_audio_buffer_received(self, buffer):
        if not self.is_playing or not self._spectrum_enabled:
            return
        now = time.monotonic()
        if now - self._last_spectrum_ts < 0.032:
            return
        self._last_spectrum_ts = now
        audio_format = buffer.format()
        sample_format = audio_format.sampleFormat()
        sample_types = {
            QAudioFormat.SampleFormat.UInt8: (np.uint8, 128.0),
            QAudioFormat.SampleFormat.Int16: (np.int16, 32768.0),
            QAudioFormat.SampleFormat.Int32: (np.int32, 2147483648.0),
            QAudioFormat.SampleFormat.Float: (np.float32, 1.0),
        }
        sample_type = sample_types.get(sample_format)
        if sample_type is None or buffer.byteCount() <= 0:
            return

        data_type, scale = sample_type
        raw_data = buffer.constData().asstring(buffer.byteCount())
        samples = np.frombuffer(raw_data, dtype=data_type).astype(np.float32)
        if data_type is np.uint8:
            samples = (samples - scale) / scale
        elif scale != 1.0:
            samples /= scale

        channels = max(1, audio_format.channelCount())
        samples = samples[:len(samples) - len(samples) % channels]
        if not len(samples):
            return
        mono = samples.reshape(-1, channels).mean(axis=1)
        if len(mono) < 32 or audio_format.sampleRate() <= 0:
            return

        with self._audio_envelope_lock:
            previous = self._audio_envelope
        levels, beat_level, envelope = analyze_audio_chunk(
            mono,
            audio_format.sampleRate(),
            previous,
        )
        with self._audio_envelope_lock:
            self._audio_envelope = envelope
        self.spectrum_changed.emit(levels, beat_level)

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

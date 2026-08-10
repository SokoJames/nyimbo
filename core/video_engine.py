import cv2
import os
import time
import tempfile
import subprocess
import numpy as np
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap


class VideoEngine(QObject):
    """Handles video playback synchronized with audio."""
    
    frame_ready = pyqtSignal(object)  # QPixmap
    video_finished = pyqtSignal()
    position_changed = pyqtSignal(float)  # seconds
    audio_extracted = pyqtSignal(str)  # path to extracted audio file
    
    def __init__(self):
        super().__init__()
        self.cap = None
        self.timer = QTimer()
        self.timer.timeout.connect(self._update_frame)
        self.video_path = None
        self.is_playing = False
        self.fps = 30
        self.duration = 0
        self._start_time = 0
        self._paused_position = 0
        self._audio_temp_file = None
        self._frame_interval = 33
        # Optional callable (e.g. AudioEngine.get_position) that becomes the
        # authoritative playback clock. An audio device's clock is driven by
        # the sound hardware itself and barely drifts; a wall-clock timer in
        # Python drifts against it over time (GC pauses, OS scheduling,
        # slow frame decode/convert), which is why video would gradually
        # end up "behind" the audio. Syncing to the audio clock instead of
        # our own wall-clock timer keeps video locked to what's actually
        # coming out of the speakers.
        self._external_clock = None

    def set_external_clock(self, clock_fn):
        """Set (or clear with None) the authoritative position source to sync
        video playback against, e.g. `audio_engine.get_position`."""
        self._external_clock = clock_fn
        
    def load(self, file_path):
        """Load a video file and extract audio."""
        if self.cap:
            self.cap.release()
        self._cleanup_temp_audio()
            
        if not os.path.exists(file_path):
            return False
            
        self.cap = cv2.VideoCapture(file_path)
        if not self.cap.isOpened():
            return False
            
        self.video_path = file_path
        self.fps = self.cap.get(cv2.CAP_PROP_FPS)
        if self.fps <= 0 or self.fps > 120:
            self.fps = 30
        frame_count = self.cap.get(cv2.CAP_PROP_FRAME_COUNT)
        self.duration = frame_count / self.fps if self.fps > 0 else 0
        self._frame_interval = max(1, int(1000 / self.fps))
        self._paused_position = 0
        
        # Extract audio from video
        self._extract_audio(file_path)
        
        return True
    
    def _extract_audio(self, file_path):
        """Extract the real audio track from the video file via ffmpeg.

        soundfile/libsndfile (the previous approach) can't decode audio out
        of video containers (mp4/mkv/etc - it only understands plain audio
        formats), so it silently failed on essentially every real video and
        fell back to a silent track, which is why playback had no sound.
        ffmpeg (already a dependency of sync_engine) can actually demux and
        decode the audio stream, so we shell out to it here instead.
        """
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.wav')
        temp_file.close()
        out_path = temp_file.name

        try:
            result = subprocess.run(
                [
                    'ffmpeg', '-y', '-i', file_path,
                    '-vn',                      # no video
                    '-acodec', 'pcm_s16le',     # decode to plain PCM WAV
                    '-ar', '44100', '-ac', '2',
                    out_path,
                ],
                capture_output=True,
                timeout=120,
            )

            if result.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 44:
                self._audio_temp_file = out_path
                self.audio_extracted.emit(self._audio_temp_file)
                return True

            stderr = result.stderr.decode(errors='ignore') if result.stderr else ""
            print(f"ffmpeg could not extract audio from video (may have no audio track): {stderr[-300:]}")

        except FileNotFoundError:
            print("ffmpeg not found on PATH - install ffmpeg to get sound from video files.")
        except subprocess.TimeoutExpired:
            print("Timed out extracting audio from video.")
        except Exception as e:
            print(f"Could not extract audio from video: {e}")

        try:
            os.unlink(out_path)
        except OSError:
            pass

        # Fallback: create silent WAV matching video duration, so playback
        # timing/UI still works even when there's genuinely no audio track
        # or ffmpeg is unavailable.
        self._create_silent_audio()
        return False
    
    def _create_silent_audio(self):
        """Create a silent WAV file matching video duration."""
        try:
            import scipy.io.wavfile as wavfile
            
            sample_rate = 44100
            duration_seconds = max(int(self.duration), 1)
            silence = np.zeros((duration_seconds * sample_rate, 2), dtype=np.int16)
            
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.wav')
            temp_file.close()
            self._audio_temp_file = temp_file.name
            
            wavfile.write(self._audio_temp_file, sample_rate, silence)
            
        except Exception as e:
            print(f"Could not create silent audio: {e}")
    
    def get_audio_path(self):
        """Get the path to the extracted audio file."""
        return self._audio_temp_file
    
    def _cleanup_temp_audio(self):
        """Remove temporary audio file."""
        if self._audio_temp_file and os.path.exists(self._audio_temp_file):
            try:
                os.unlink(self._audio_temp_file)
            except OSError:
                pass
            self._audio_temp_file = None
    
    def play(self, start_position=0):
        """Start video playback."""
        if not self.cap:
            return

        if start_position > 0:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, round(start_position * self.fps))

        self._start_time = time.time() - start_position
        self.is_playing = True
        self.timer.start(self._frame_interval)
    
    def pause(self):
        """Pause video playback."""
        if self.cap:
            # Capture position BEFORE flipping is_playing - get_position()
            # returns the stale _paused_position once is_playing is False,
            # so computing it first is required to actually capture "now".
            self._paused_position = self.get_position()
        self.is_playing = False
        self.timer.stop()
    
    def resume(self):
        """Resume video playback."""
        if self.cap:
            self.play(self._paused_position)
    
    def stop(self):
        """Stop video playback."""
        self.is_playing = False
        self.timer.stop()
        if self.cap:
            self.cap.release()
            self.cap = None
        self.video_path = None
    
    def seek(self, position_seconds):
        """Seek to a specific position."""
        if self.cap:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, position_seconds * self.fps)
            self._start_time = time.time() - position_seconds
            self._paused_position = position_seconds
    
    def get_position(self):
        """Get current playback position in seconds.

        Prefers the external (audio) clock while playing, since that's the
        real-world source of truth for what the person is hearing; the
        wall-clock timer is only a fallback for when there's no audio (e.g.
        extraction failed) or during a seek/pause.
        """
        if not self.is_playing:
            return self._paused_position
        if self._external_clock is not None:
            try:
                return self._external_clock()
            except Exception:
                pass
        return time.time() - self._start_time
    
    def _update_frame(self):
        """Read and emit the next frame.

        Previously this seeked (CAP_PROP_POS_FRAMES) on every single tick to
        find "the" frame for the current wall-clock time. Seeking is a heavy
        operation for compressed video (it has to decode forward from the
        nearest keyframe), so doing it ~30 times a second is what caused the
        stutter/lag. A normal player just reads frames sequentially - which
        is cheap - and only drops frames (reads-and-discards, without
        seeking) if decoding has genuinely fallen behind real time.
        """
        if not self.cap or not self.is_playing:
            return

        target_position = self.get_position()

        if self.duration > 0 and target_position >= self.duration:
            self.is_playing = False
            self.timer.stop()
            self.video_finished.emit()
            return

        ret, frame = self.cap.read()
        if not ret:
            self.is_playing = False
            self.timer.stop()
            self.video_finished.emit()
            return

        # Catch up if we've fallen behind the clock, by reading (not
        # seeking) through any extra frames and only displaying the latest -
        # this is what lets video stay locked to the audio clock without
        # needing an expensive seek. Bounded by a small time budget (rather
        # than a fixed frame count) so a big jump can still fully catch up,
        # while a genuinely slow machine degrades to slow motion instead of
        # blocking the UI thread indefinitely.
        catchup_deadline = time.time() + 0.08
        while time.time() < catchup_deadline:
            current_pos = self.cap.get(cv2.CAP_PROP_POS_FRAMES) / self.fps
            if current_pos >= self.get_position():
                break
            ret2, next_frame = self.cap.read()
            if not ret2:
                break
            frame = next_frame

        position = self.cap.get(cv2.CAP_PROP_POS_FRAMES) / self.fps

        # Only constrain truly oversized sources (4K+) to avoid pathological
        # per-frame decode/convert cost; anything up to ~1440p is shown at
        # full native resolution so quality isn't lost. The video widget's
        # own scaled() call handles fitting the frame to the display size -
        # it doesn't touch the decoded pixel data, so this only affects
        # extreme resolutions, not everyday HD/QHD video.
        h, w = frame.shape[:2]
        max_width = 2560
        if w > max_width:
            scale = max_width / w
            new_w = max_width
            new_h = int(h * scale)
            frame = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)
        
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = frame_rgb.shape
        bytes_per_line = ch * w
        qimage = QImage(frame_rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(qimage)
        
        self.frame_ready.emit(pixmap)
        self.position_changed.emit(position)
    
    def cleanup(self):
        """Release resources."""
        self.stop()
        self._cleanup_temp_audio()
    
    @staticmethod
    def is_video_file(file_path):
        """Check if a file is a supported video file."""
        video_extensions = ('.mp4', '.avi', '.mkv', '.mov', '.webm', '.flv', '.wmv')
        return file_path.lower().endswith(video_extensions)
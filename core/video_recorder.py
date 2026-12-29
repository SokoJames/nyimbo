import os
import queue
import re
import subprocess
import tempfile
import threading

import imageio_ffmpeg
import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal

from core.video_templates import (
    DEFAULT_TEMPLATE_ID, VIDEO_TEMPLATES, render_frame,
)


class _FFmpegFrameWriter:
    def __init__(self, path, width, height, fps):
        self._frames = imageio_ffmpeg.write_frames(
            path,
            (width, height),
            pix_fmt_in="bgr24",
            pix_fmt_out="yuv420p",
            fps=fps,
            quality=8,
            codec="libx264",
            macro_block_size=1,
            ffmpeg_log_level="error",
            output_params=["-preset", "veryfast", "-movflags", "+faststart"],
        )
        self._frames.send(None)
        self._closed = False

    def write(self, frame):
        if self._closed:
            raise RuntimeError("The video frame writer is closed.")
        self._frames.send(np.ascontiguousarray(frame))

    def release(self):
        if not self._closed:
            self._closed = True
            self._frames.close()


class VideoRecorder:
    """Records lyric video frames in the background and adds the song's audio."""

    def __init__(self, parent=None, output_path: str = None, fps: int = 30,
                 width: int = 1920, height: int = 1080):
        self.parent = parent
        if isinstance(parent, str):
            output_path, self.parent = parent, None
        self._uses_temp_output = not (output_path and isinstance(output_path, str))
        self.output_path = (
            os.path.join(tempfile.gettempdir(), "nyimbo_recording.mp4")
            if self._uses_temp_output else os.path.abspath(output_path)
        )
        self.fps = int(fps)
        self.width = int(width)
        self.height = int(height)
        self.is_recording = False
        self.writer = None
        self._frame_queue = queue.Queue()
        self._frame_stop = threading.Event()
        self._frame_thread = None
        self._recording_error = None
        self.last_error = None
        self._last_frame_state = None
        self._template_id = DEFAULT_TEMPLATE_ID
        self.title = "Unknown Title"
        self.artist = "Unknown Artist"
        self.cover_data = None
        self.audio_file_path = None
        self._frames_written = 0

    @property
    def template_id(self) -> str:
        return self._template_id

    @template_id.setter
    def template_id(self, value: str):
        if value not in {template["id"] for template in VIDEO_TEMPLATES}:
            raise ValueError(f"Unknown video template: {value}")
        self._template_id = value

    @property
    def recording(self) -> bool:
        return self.is_recording

    @recording.setter
    def recording(self, value: bool):
        self.is_recording = value

    def _resolve_current_metadata(self):
        """Pull title, artist, cover art and audio path from MainWindow."""
        if not self.parent:
            return
        try:
            dashboard = getattr(self.parent, "dashboard", None)
            title = dashboard.title_label.text().strip() if dashboard else ""
            artist = dashboard.artist_label.text().strip() if dashboard else ""
            self.title = title or "Unknown Title"
            self.artist = artist or "Unknown Artist"

            audio = getattr(self.parent, "audio", None)
            path = getattr(audio, "file_path", None)
            self.audio_file_path = (
                str(path) if path and os.path.exists(str(path)) else None
            )
            self.cover_data = getattr(self.parent, "current_cover_data", None)
            if self.audio_file_path and not (title and artist):
                self._parse_filename_fallback(self.audio_file_path)
        except Exception as e:
            print(f"[VideoRecorder] metadata resolve error: {e}")

    def _parse_filename_fallback(self, file_path: str):
        """Fill in a missing title or artist from the file and folder names."""
        name = os.path.splitext(os.path.basename(file_path))[0]
        name = re.sub(r"[\(\[\{].*?[\)\]\}]", "", name).strip()
        name = re.sub(r"^\d+[\.\s\-]+", "", name).strip()
        artist, separator, title = name.partition("-")
        if not separator:
            artist, title = "", name
        if self.title == "Unknown Title" and title.strip():
            self.title = title.strip()
        if self.artist == "Unknown Artist":
            folder = os.path.basename(os.path.dirname(file_path))
            if artist.strip():
                self.artist = artist.strip()
            elif folder.upper() not in ("", "MUSIC", "DOWNLOADS", "DESKTOP"):
                self.artist = folder

    def start(self, output_path: str = None) -> bool:
        """Start the background FFmpeg frame encoder."""
        if self._frame_thread is not None and self._frame_thread.is_alive():
            self.last_error = "The previous recording is still being finalized."
            return False
        if output_path and isinstance(output_path, str):
            self.output_path = os.path.abspath(output_path)
        self._resolve_current_metadata()
        os.makedirs(os.path.dirname(self.output_path) or ".", exist_ok=True)
        try:
            self.writer = _FFmpegFrameWriter(
                self.output_path, self.width, self.height, float(self.fps))
            self._frames_written = 0
            self._recording_error = None
            self.last_error = None
            self._last_frame_state = None
            self._frame_queue = queue.Queue()
            self._frame_stop.clear()
            self.is_recording = True
            self._frame_thread = threading.Thread(
                target=self._frame_writer_loop,
                name="NyimboVideoFrameWriter",
                daemon=True,
            )
            self._frame_thread.start()
            return True
        except Exception as e:
            print(f"[VideoRecorder] ERROR starting recorder: {e}")
            self.is_recording = False
            self.last_error = str(e)
            if self.writer is not None:
                self.writer.release()
                self.writer = None
            return False

    def start_recording(self, output_path: str = None, *args, **kwargs) -> bool:
        return self.start(output_path=output_path)

    def stop(self) -> bool:
        """Stop frame submission without blocking the UI while frames flush."""
        self.is_recording = False
        self._frame_stop.set()
        if self._recording_error is not None:
            self.last_error = str(self._recording_error)
            return False
        return True

    def stop_recording(self, *args, **kwargs) -> bool:
        return self.stop()

    def _wait_for_frames(self) -> bool:
        thread = self._frame_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join()
        self._frame_thread = None
        if self._recording_error is not None:
            self.last_error = str(self._recording_error)
            self._recording_error = None
            return False
        return True

    def finish_recording(self) -> bool:
        self.stop()
        return self._wait_for_frames()

    def export_video(self, output_path: str = None, audio_file_path: str = None,
                     fps: int = None, progress_callback=None) -> str:
        """Add the song's audio to the recorded frames without re-encoding them."""
        if not self.finish_recording():
            raise RuntimeError(
                f"The recording could not be finalized: {self.last_error}")
        source = self.output_path
        final_path = os.path.abspath(output_path) if output_path else source
        audio_path = audio_file_path or self.audio_file_path
        if not os.path.isfile(source):
            raise FileNotFoundError(f"Recorded video was not found: {source}")
        if not audio_path or not os.path.isfile(audio_path):
            raise FileNotFoundError("The source audio file was not found.")

        root, extension = os.path.splitext(final_path)
        extension = extension or ".mp4"
        final_path = root + extension
        if os.path.normcase(final_path) == os.path.normcase(source):
            root += "_final"
            final_path = root + extension
        os.makedirs(os.path.dirname(final_path) or ".", exist_ok=True)
        staging = f"{root}.partial{extension}"

        if progress_callback is not None:
            progress_callback(10)
        result = subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(), "-y",
                "-i", source, "-i", audio_path,
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart", staging,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode or not os.path.isfile(staging):
            if os.path.exists(staging):
                os.remove(staging)
            raise RuntimeError(
                result.stderr.strip() or "FFmpeg could not add the audio.")
        os.replace(staging, final_path)
        if os.path.exists(source):
            os.remove(source)
        if progress_callback is not None:
            progress_callback(100)
        return final_path

    def cleanup(self, *args, **kwargs):
        self.stop()
        self._wait_for_frames()
        if self._uses_temp_output and os.path.exists(self.output_path):
            try:
                os.remove(self.output_path)
            except OSError:
                pass
        self._frames_written = 0

    def write_frame(self, current_lyric: str = "", prev_lyric: str = "",
                    next_lyric: str = "", position_seconds: float = None,
                    spectrum=None, beat_level: float = 0.0):
        """Queue playback state for rendering away from the UI thread."""
        if not self.is_recording or self.writer is None:
            return
        spec_tuple = (
            tuple(float(v) for v in spectrum) if spectrum is not None else None
        )
        self._frame_queue.put_nowait((
            current_lyric, prev_lyric, next_lyric, position_seconds,
            self.title, self.artist, self.cover_data, self.template_id,
            spec_tuple, float(beat_level),
        ))

    def _frame_writer_loop(self):
        try:
            while not self._frame_stop.is_set() or not self._frame_queue.empty():
                try:
                    state = self._frame_queue.get(timeout=0.05)
                except queue.Empty:
                    continue
                self._write_frame_state(state)
        except Exception as error:
            self._recording_error = error
            self._frame_stop.set()
            print(f"[VideoRecorder] ERROR rendering recording frame: {error}")
        finally:
            writer, self.writer = self.writer, None
            if writer is not None:
                try:
                    writer.release()
                except Exception as error:
                    self._recording_error = self._recording_error or error

    def _write_frame_state(self, state):
        position = state[3]
        if position is None:
            self._write_frame_at_state(state)
            return
        position = max(0.0, position)
        previous = self._last_frame_state
        if previous is not None and previous[3] is not None:
            while self._frames_written / self.fps < position - 1e-9:
                self._write_frame_at_state(previous)
        self._last_frame_state = state
        target = int(position * self.fps) + 1
        while self._frames_written < target:
            self._write_frame_at_state(state)

    def _write_frame_at_state(self, state):
        current, previous, following, _, title, artist, cover, template = state[:8]
        spectrum = state[8] if len(state) > 8 else None
        beat_level = state[9] if len(state) > 9 else 0.0
        self.writer.write(render_frame(
            template, title=title, artist=artist, current=current,
            previous=previous, following=following, cover_data=cover,
            width=self.width, height=self.height,
            position_seconds=self._frames_written / self.fps,
            spectrum=spectrum, beat_level=beat_level,
        ))
        self._frames_written += 1


class VideoExportWorker(QThread):
    export_completed = pyqtSignal(bool, str)
    export_progress = pyqtSignal(int)

    def __init__(self, recorder: VideoRecorder, output_path: str,
                 audio_file_path: str, fps: int = None, parent=None):
        super().__init__(parent)
        self.recorder = recorder
        self.output_path = output_path
        self.audio_file_path = audio_file_path
        self.fps = fps

    def run(self):
        try:
            path = self.recorder.export_video(
                self.output_path, self.audio_file_path, self.fps,
                self.export_progress.emit)
            self.export_completed.emit(True, path)
        except Exception as error:
            print(f"[VideoRecorder] Export failed: {error}")
            self.export_completed.emit(False, str(error))

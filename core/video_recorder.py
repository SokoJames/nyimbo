import os
import re
import io
import queue
import threading
import cv2
import imageio_ffmpeg
import textwrap
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from PyQt6.QtCore import QThread, pyqtSignal

from core.utils import resource_path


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
    """
    1k Video Recorder featuring:
    - Real-time metadata resolution for title, artist, cover art, and audio path.
    - MoviePy audio multiplexing for output MP4 sound.
    - Dynamic floating lyrics rendering with text wrapping.
    """
    def __init__(self, parent=None, output_path: str = None, fps: int = 30, width: int = 1920, height: int = 1080):
        self.parent = parent
        
        desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")
        default_file = os.path.join(desktop_dir, "nyimbo_recording.mp4")

        if isinstance(parent, str):
            self.output_path = os.path.abspath(parent)
            self.parent = None
        elif output_path and isinstance(output_path, str):
            self.output_path = os.path.abspath(output_path)
        else:
            self.output_path = default_file

        self.fps = int(fps)
        self.width = int(width)      # 1k (1920x1080)
        self.height = int(height)
        self.is_recording = False
        self.writer = None
        self._frame_queue = queue.Queue(maxsize=2)
        self._frame_stop = threading.Event()
        self._frame_thread = None
        self._recording_error = None
        self.last_error = None
        self._last_frame_state = None

        # Metadata & Assets
        self.title = "Unknown Title"
        self.artist = "Unknown Artist"
        self.app_name = "NYIMBO"
        self.cover_image = None
        self.bg_template = None
        self._disk_template = None
        self._disk_template_cover = None
        self.app_logo = self._load_app_logo()
        self._logo_overlay = None
        self._font_cache = {}
        self.audio_file_path = None
        self._last_cover_data = None  # detects real cover-art changes so we
                                       # only re-decode/re-blur on song change

        self._frames_written = 0

        # Animation state.
        # The disk's rotation speed (degrees of real time per second of
        # audio playback). Fixed regardless of fps/frame duplication so the
        # disk always completes one turn in (360 / ROTATION_DEG_PER_SEC)
        # seconds of real audio - i.e. always spins at a consistent 1x
        # speed, whatever the recording's length or the UI timer's jitter.
        self.ROTATION_DEG_PER_SEC = 75.0
        self.frame_angle = 0.0

    @property
    def recording(self) -> bool:
        return self.is_recording

    @recording.setter
    def recording(self, value: bool):
        self.is_recording = value

    @staticmethod
    def _load_app_logo():
        """Load the original Nyimbo logo for on-video branding."""
        try:
            logo_path = resource_path(os.path.join("assets", "icons", "logo.png"))
            if os.path.exists(logo_path):
                with Image.open(logo_path) as logo:
                    return logo.convert("RGBA")
        except Exception as e:
            print(f"[VideoRecorder] Could not load app logo: {e}")
        return None

    def _resolve_current_metadata(self):
        """Pull current title, artist, cover art, and audio path from MainWindow."""
        if not self.parent:
            return

        try:
            dashboard = getattr(self.parent, 'dashboard', None)
            if dashboard is not None:
                t = getattr(dashboard, 'title_label', None)
                a = getattr(dashboard, 'artist_label', None)
                t = t.text() if t is not None else None
                a = a.text() if a is not None else None

                if t and t.strip():
                    self.title = t.strip()
                if a and a.strip():
                    self.artist = a.strip()

            audio_engine = getattr(self.parent, 'audio', None)
            engine_path = getattr(audio_engine, 'file_path', None) if audio_engine else None
            if engine_path and os.path.exists(str(engine_path)):
                self.audio_file_path = str(engine_path)

            # Raw embedded cover-art bytes, kept in sync by MainWindow whenever
            # a track loads. Only re-decode/re-blur the background when the
            # bytes actually change (new song), not on every single frame.
            cover_data = getattr(self.parent, 'current_cover_data', None)
            if cover_data and cover_data != self._last_cover_data:
                self._last_cover_data = cover_data
                self.cover_image = Image.open(io.BytesIO(cover_data)).convert("RGBA")
                self._generate_background()
            elif not cover_data and self._last_cover_data is not None:
                self._last_cover_data = None
                self.cover_image = None
                self.bg_template = None

            if self.audio_file_path and (self.artist == "Unknown Artist" or self.title == "Unknown Title"):
                self._parse_filename_fallback(self.audio_file_path)

        except Exception as e:
            print(f"[VideoRecorder] metadata resolve error: {e}")

    def _parse_filename_fallback(self, file_path: str):
        """Extracts title and artist from file/folder names if metadata attributes are missing."""
        if not file_path:
            return
        
        base_name = os.path.splitext(os.path.basename(file_path))[0]
        cleaned = re.sub(r'[\(\[\{].*?[\)\]\}]', '', base_name).strip()
        cleaned = re.sub(r'^\d+[\.\s\-]+', '', cleaned).strip()

        if '-' in cleaned:
            parts = cleaned.split('-', 1)
            parsed_artist = parts[0].strip()
            parsed_title = parts[1].strip()
            if parsed_artist: self.artist = parsed_artist
            if parsed_title: self.title = parsed_title
        elif cleaned:
            self.title = cleaned

        if self.artist == "Unknown Artist":
            parent_folder = os.path.basename(os.path.dirname(file_path))
            if parent_folder and parent_folder.upper() not in ["MUSIC", "DOWNLOADS", "DESKTOP"]:
                self.artist = parent_folder

    def _generate_background(self):
        """Creates a blurred, darkened background from cover art."""
        if self.cover_image:
            bg = self.cover_image.resize((self.width, self.height), Image.Resampling.LANCZOS)
            bg = bg.filter(ImageFilter.GaussianBlur(radius=40))
            overlay = Image.new("RGBA", (self.width, self.height), (10, 10, 18, 190))
            self.bg_template = Image.alpha_composite(bg, overlay)

    def start(self, output_path: str = None) -> bool:
        """Start the background FFmpeg frame encoder."""
        if self._frame_thread is not None and self._frame_thread.is_alive():
            self.last_error = "The previous recording is still being finalized."
            return False

        if output_path and isinstance(output_path, str):
            self.output_path = os.path.abspath(output_path)

        self._resolve_current_metadata()
        self._frames_written = 0

        out_dir = os.path.dirname(self.output_path)
        if out_dir and not os.path.exists(out_dir):
            os.makedirs(out_dir, exist_ok=True)

        try:
            self.writer = _FFmpegFrameWriter(
                self.output_path,
                int(self.width),
                int(self.height),
                float(self.fps),
            )

            self.is_recording = True
            self.frame_angle = 0.0
            self._frames_written = 0
            self._recording_error = None
            self.last_error = None
            self._last_frame_state = None
            self._frame_queue = queue.Queue()
            self._frame_stop.clear()
            self._frame_thread = threading.Thread(
                target=self._frame_writer_loop,
                name="NyimboVideoFrameWriter",
                daemon=True,
            )
            self._frame_thread.start()
            print(f"[VideoRecorder] RECORDING STARTED -> {self.output_path}")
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

    def _wait_for_frames(self) -> bool:
        frame_thread = self._frame_thread
        if frame_thread is not None and frame_thread is not threading.current_thread():
            frame_thread.join()
        self._frame_thread = None

        if self._recording_error is not None:
            self.last_error = str(self._recording_error)
            self._recording_error = None
            return False
        return True

    def stop_recording(self, *args, **kwargs) -> bool:
        return self.stop()

    def finish_recording(self) -> bool:
        self.stop()
        return self._wait_for_frames()

    def export_video(
        self,
        output_path: str = None,
        audio_file_path: str = None,
        fps: int = None,
        progress_callback=None,
    ) -> str:
        """Encode the recorded frames as an HD H.264 video with its audio."""
        if not self.finish_recording():
            raise RuntimeError(
                f"The recording could not be finalized: {self.last_error}"
            )
        final_path = os.path.abspath(output_path) if output_path else self.output_path
        audio_path = audio_file_path or self.audio_file_path
        source_video = self.output_path

        if not os.path.isfile(source_video):
            raise FileNotFoundError(f"Recorded video was not found: {source_video}")
        if not audio_path or not os.path.isfile(audio_path):
            raise FileNotFoundError("The source audio file was not found.")

        if os.path.normcase(final_path) == os.path.normcase(source_video):
            root, extension = os.path.splitext(final_path)
            final_path = f"{root}_final{extension or '.mp4'}"
        elif not os.path.splitext(final_path)[1]:
            final_path += ".mp4"

        output_dir = os.path.dirname(final_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        root, extension = os.path.splitext(final_path)
        staging_path = f"{root}.partial{extension or '.mp4'}"
        video_clip = None
        audio_clip = None
        source_audio_clip = None
        final_clip = None
        try:
            try:
                from moviepy.editor import VideoFileClip, AudioFileClip
            except ImportError:
                from moviepy import VideoFileClip, AudioFileClip

            video_clip = VideoFileClip(source_video)
            source_audio_clip = AudioFileClip(audio_path)
            audio_clip = source_audio_clip
            if audio_clip.duration > video_clip.duration:
                trim_audio = getattr(audio_clip, "subclipped", None)
                if trim_audio is None:
                    trim_audio = audio_clip.subclip
                audio_clip = trim_audio(0, video_clip.duration)

            with_audio = getattr(video_clip, "with_audio", None)
            if with_audio is None:
                with_audio = video_clip.set_audio
            final_clip = with_audio(audio_clip)
            moviepy_logger = None
            if progress_callback is not None:
                from proglog import ProgressBarLogger

                class ExportProgressLogger(ProgressBarLogger):
                    def bars_callback(self, bar, attr, value, old_value=None):
                        if bar != "frame_index" or attr != "index":
                            return
                        total = self.bars.get(bar, {}).get("total")
                        if total:
                            progress_callback(
                                min(100, max(0, int(value * 100 / total)))
                            )

                moviepy_logger = ExportProgressLogger()

            final_clip.write_videofile(
                staging_path,
                codec="libx264",
                bitrate="12000k",
                audio_codec="aac",
                audio_bitrate="192k",
                fps=fps or video_clip.fps or self.fps,
                preset="medium",
                threads=2,
                ffmpeg_params=[
                    "-minrate", "12000k",
                    "-maxrate", "12000k",
                    "-bufsize", "24000k",
                    "-x264-params", "nal-hrd=cbr:filler=1",
                    "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart",
                ],
                logger=moviepy_logger,
            )
            if progress_callback is not None:
                progress_callback(100)
        except Exception:
            if os.path.exists(staging_path):
                os.remove(staging_path)
            raise
        finally:
            closed_clips = set()
            for clip in (
                final_clip,
                audio_clip,
                source_audio_clip,
                video_clip,
            ):
                if clip is None or id(clip) in closed_clips:
                    continue
                closed_clips.add(id(clip))
                if clip is not None:
                    clip.close()

        if not os.path.isfile(staging_path) or os.path.getsize(staging_path) == 0:
            raise RuntimeError("The video encoder produced no output.")

        os.replace(staging_path, final_path)
        if source_video != final_path and os.path.exists(source_video):
            os.remove(source_video)
        print(f"[VideoRecorder] Export complete -> {final_path}")
        return final_path

    def cleanup(self, *args, **kwargs):
        self.stop()
        self.frame_angle = 0.0
        self._frames_written = 0

    def write_frame(self, current_lyric: str = "", prev_lyric: str = "", next_lyric: str = "", position_seconds: float = None):
        """Queue playback state for frame rendering away from the UI thread."""
        if not self.is_recording or self.writer is None:
            return

        state = (
            current_lyric, prev_lyric, next_lyric, position_seconds,
            self.title, self.artist, self.cover_image, self.bg_template,
        )
        self._frame_queue.put_nowait(state)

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
            writer = self.writer
            self.writer = None
            if writer is not None:
                try:
                    writer.release()
                except Exception as error:
                    if self._recording_error is None:
                        self._recording_error = error
                    print(f"[VideoRecorder] ERROR closing frame encoder: {error}")

    def _write_frame_state(self, state):
        position = state[3]
        if position is None:
            self._write_frame_at_state(state, self._frames_written / self.fps)
            return

        position = max(0.0, position)
        previous_state = self._last_frame_state
        if previous_state is not None and previous_state[3] is not None:
            while self._frames_written / self.fps < position - 1e-9:
                self._write_frame_at_state(
                    previous_state,
                    self._frames_written / self.fps,
                )

        self._last_frame_state = state
        target_frame_count = int(position * self.fps) + 1
        while self._frames_written < target_frame_count:
            self._write_frame_at_state(
                state,
                self._frames_written / self.fps,
            )

    def _write_frame_at_state(self, state, frame_time):
        current, previous, following, _, title, artist, cover, background = state
        self.frame_angle = (
            frame_time * self.ROTATION_DEG_PER_SEC
        ) % 360.0
        frame = self._render_frame(
            current, previous, following, title, artist, cover,
            background, self.frame_angle,
        )
        self.writer.write(frame)
        self._frames_written += 1

    def _render_frame(self, current, previous, following, title, artist, cover, background, angle):
        if background is not None:
            frame = background.copy()
        else:
            frame = Image.new(
                "RGBA", (self.width, self.height), (15, 15, 15, 255)
            )
        self._draw_top_left_spinning_disk(
            frame, (210, 210), 150, angle, cover, title, artist
        )
        self._draw_floating_style_lyrics(frame, current, previous, following)
        self._draw_bottom_left_branding(frame)
        return cv2.cvtColor(
            np.asarray(frame.convert("RGB")), cv2.COLOR_RGB2BGR
        )

    def _draw_top_left_spinning_disk(
        self, base_image: Image.Image, center: tuple, radius: int,
        angle: float, cover_image: Image.Image, title: str, artist: str,
    ):
        cx, cy = center
        disk_size = radius * 2

        if (
            self._disk_template is None
            or cover_image is not self._disk_template_cover
        ):
            disk_layer = Image.new("RGBA", (disk_size, disk_size), (0, 0, 0, 0))
            d_draw = ImageDraw.Draw(disk_layer)
            d_draw.ellipse(
                [0, 0, disk_size, disk_size],
                fill=(18, 18, 18, 255),
                outline=(60, 60, 60, 255),
                width=3,
            )

            art_radius = radius - 6
            art_size = art_radius * 2
            if cover_image:
                mask = Image.new("L", (art_size, art_size), 0)
                ImageDraw.Draw(mask).ellipse([0, 0, art_size, art_size], fill=255)
                resized_cover = cover_image.resize(
                    (art_size, art_size), Image.Resampling.LANCZOS
                )
                disk_layer.paste(
                    resized_cover,
                    (radius - art_radius, radius - art_radius),
                    mask,
                )
            else:
                d_draw.ellipse(
                    [radius - art_radius, radius - art_radius,
                     radius + art_radius, radius + art_radius],
                    fill=(40, 40, 40, 255),
                )

            hole_r = 10
            d_draw.ellipse(
                [radius - hole_r, radius - hole_r,
                 radius + hole_r, radius + hole_r],
                fill=(15, 15, 15, 255),
                outline=(90, 90, 90, 255),
                width=2,
            )
            self._disk_template = disk_layer
            self._disk_template_cover = cover_image

        rotated_disk = self._disk_template.rotate(
            -angle,
            resample=Image.Resampling.BICUBIC,
            center=(radius, radius),
        )
        base_image.alpha_composite(rotated_disk, (cx - radius, cy - radius))

        b_draw = ImageDraw.Draw(base_image)
        try:
            title_font = self._get_font(46, bold=True)
            artist_font = self._get_font(34)
        except OSError:
            title_font = ImageFont.load_default()
            artist_font = ImageFont.load_default()

        text_x = cx + radius + 30
        b_draw.text((text_x, cy - 40), title, fill=(255, 255, 255, 255), font=title_font)
        b_draw.text((text_x, cy + 20), artist, fill=(190, 190, 190, 235), font=artist_font)

    def _draw_floating_style_lyrics(self, frame: Image.Image, current: str, prev: str, nxt: str):
        draw = ImageDraw.Draw(frame)
        center_x = self.width // 2
        center_y = self.height // 2 + 40

        char_count = len(current) if current else 0
        if char_count < 40:
            font_size = 58
            wrap_width = 36
        elif char_count < 90:
            font_size = 46
            wrap_width = 46
        elif char_count < 160:
            font_size = 36
            wrap_width = 58
        else:
            font_size = 28
            wrap_width = 72

        try:
            main_font = self._get_font(font_size, bold=True)
            sub_font = self._get_font(max(font_size - 56, 16))
        except OSError:
            main_font = ImageFont.load_default()
            sub_font = ImageFont.load_default()

        # Previous Line
        if prev:
            prev_wrapped = textwrap.fill(prev, width=wrap_width + 10)
            bbox = draw.multiline_textbbox((0, 0), prev_wrapped, font=sub_font, align="center")
            w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.multiline_text((center_x - w // 2, center_y - h - 70), prev_wrapped, fill=(200, 200, 200, 110), font=sub_font, align="center")

        # Current Active Line
        if current:
            curr_wrapped = textwrap.fill(current, width=wrap_width)
            bbox = draw.multiline_textbbox((0, 0), curr_wrapped, font=main_font, align="center")
            w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.multiline_text((center_x - w // 2, center_y - h // 2), curr_wrapped, fill=(255, 255, 255, 255), font=main_font, align="center")

        # Next Line
        if nxt:
            curr_h = draw.multiline_textbbox((0, 0), textwrap.fill(current, width=wrap_width), font=main_font)[3] if current else 40
            nxt_wrapped = textwrap.fill(nxt, width=wrap_width + 10)
            bbox = draw.multiline_textbbox((0, 0), nxt_wrapped, font=sub_font, align="center")
            w = bbox[2] - bbox[0]
            draw.multiline_text((center_x - w // 2, center_y + (curr_h // 2) + 30), nxt_wrapped, fill=(200, 200, 200, 110), font=sub_font, align="center")

    def _get_font(self, size: int, bold: bool = False):
        key = (size, bold)
        if key in self._font_cache:
            return self._font_cache[key]

        font_files = (
            ("arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf")
            if bold else
            ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf")
        )
        font_dirs = (
            "",
            os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
            "/usr/share/fonts/truetype/dejavu",
            "/usr/share/fonts/truetype/liberation2",
            "/usr/share/fonts/truetype/liberation",
        )
        font = None
        for font_file in font_files:
            for font_dir in font_dirs:
                font_path = os.path.join(font_dir, font_file) if font_dir else font_file
                try:
                    font = ImageFont.truetype(font_path, size)
                    break
                except OSError:
                    continue
            if font is not None:
                break

        if font is None:
            font = ImageFont.load_default()
        self._font_cache[key] = font
        return font

    def _draw_bottom_left_branding(self, frame: Image.Image):
        margin_x = 50
        margin_y = self.height - 80

        if self.app_logo:
            try:
                max_logo_size = 120
                bottom_margin = 36
                if self._logo_overlay is None:
                    scale = min(
                        max_logo_size / self.app_logo.width,
                        max_logo_size / self.app_logo.height,
                    )
                    logo_size = (
                        max(1, round(self.app_logo.width * scale)),
                        max(1, round(self.app_logo.height * scale)),
                    )
                    self._logo_overlay = self.app_logo.resize(
                        logo_size,
                        Image.Resampling.LANCZOS,
                    )
                logo_y = self.height - bottom_margin - self._logo_overlay.height
                frame.alpha_composite(self._logo_overlay, (margin_x, logo_y))
                return
            except Exception as e:
                print(f"[VideoRecorder] Could not draw app logo: {e}")

        # Fallback to the text mark if the logo failed to load for any reason.
        draw = ImageDraw.Draw(frame)
        text_x = margin_x
        try:
            app_font = self._get_font(24)
        except OSError:
            app_font = ImageFont.load_default()

        draw.text((text_x, margin_y), self.app_name, fill=(255, 255, 255, 200), font=app_font)


class VideoExportWorker(QThread):
    export_completed = pyqtSignal(bool, str)
    export_progress = pyqtSignal(int)

    def __init__(
        self,
        recorder: VideoRecorder,
        output_path: str,
        audio_file_path: str,
        fps: int = None,
        parent=None,
    ):
        super().__init__(parent)
        self.recorder = recorder
        self.output_path = output_path
        self.audio_file_path = audio_file_path
        self.fps = fps

    def run(self):
        try:
            output_path = self.recorder.export_video(
                self.output_path,
                self.audio_file_path,
                self.fps,
                self.export_progress.emit,
            )
            self.export_completed.emit(True, output_path)
        except Exception as error:
            print(f"[VideoRecorder] Export failed: {error}")
            self.export_completed.emit(False, str(error))
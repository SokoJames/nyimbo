import os
import re
import io
import cv2
import textwrap
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from core.utils import resource_path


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

        # Metadata & Assets
        self.title = "Unknown Title"
        self.artist = "Unknown Artist"
        self.app_name = "NYIMBO"
        self.cover_image = None
        self.bg_template = None
        self.app_logo = self._load_app_logo()
        self.audio_file_path = None
        self._last_cover_data = None  # detects real cover-art changes so we
                                       # only re-decode/re-blur on song change

        # Frame pacing: rather than trusting "one write_frame() call = one
        # frame's worth of real time" (which breaks down whenever the UI
        # timer is delayed - e.g. by the cost of rendering the previous
        # frame - causing the video to drift out of sync with the audio),
        # we track how many frames *should* exist by now based on the
        # actual audio playback position, and top up with duplicates of the
        # latest frame to catch up. See write_frame().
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
        """Loads the app logo used for on-video branding (replaces the plain
        'NYIMBO' text in the bottom-left corner), recolored to solid white
        so it stays visible against any cover-art background."""
        try:
            logo_path = resource_path(os.path.join("assets", "icons", "logo.png"))
            if os.path.exists(logo_path):
                logo = Image.open(logo_path).convert("RGBA")
                alpha = logo.getchannel("A")
                white_logo = Image.new("RGBA", logo.size, (255, 255, 255, 255))
                white_logo.putalpha(alpha)
                return white_logo
        except Exception as e:
            print(f"[VideoRecorder] Could not load app logo: {e}")
        return None

    def _resolve_current_metadata(self):
        """Pulls title/artist/cover art straight from MainWindow's live
        dashboard on every frame, so the video always matches whatever is
        actually playing. (Previously this looked for a `current_track`/
        `track` attribute on MainWindow that's never set, so it silently
        fell back to filename-guessing and never picked up real cover art.)"""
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
        """Initializes OpenCV VideoWriter."""
        if output_path and isinstance(output_path, str):
            self.output_path = os.path.abspath(output_path)

        self._resolve_current_metadata()
        self._frames_written = 0

        out_dir = os.path.dirname(self.output_path)
        if out_dir and not os.path.exists(out_dir):
            os.makedirs(out_dir, exist_ok=True)

        try:
            fourcc = cv2.VideoWriter_fourcc(*'mp4v')
            frame_size = (int(self.width), int(self.height))
            
            self.writer = cv2.VideoWriter(
                str(self.output_path),
                int(fourcc),
                float(self.fps),
                frame_size,
                True
            )

            if not self.writer.isOpened():
                fourcc_alt = cv2.VideoWriter_fourcc(*'XVID')
                self.output_path = os.path.splitext(self.output_path)[0] + ".avi"
                self.writer = cv2.VideoWriter(
                    str(self.output_path),
                    int(fourcc_alt),
                    float(self.fps),
                    frame_size,
                    True
                )

            self.is_recording = True
            self.frame_angle = 0.0
            print(f"[VideoRecorder] RECORDING STARTED -> {self.output_path}")
            return True
        except Exception as e:
            print(f"[VideoRecorder] ERROR starting recorder: {e}")
            self.is_recording = False
            return False

    def start_recording(self, output_path: str = None, *args, **kwargs) -> bool:
        return self.start(output_path=output_path)

    def stop(self) -> bool:
        """Stops recording and releases OpenCV writer."""
        self.is_recording = False
        if self.writer:
            try:
                self.writer.release()
            except Exception as e:
                print(f"[VideoRecorder] ERROR releasing writer: {e}")
            self.writer = None
        return True

    def stop_recording(self, *args, **kwargs) -> bool:
        return self.stop()

    def export_video(self, output_path: str = None, *args, **kwargs) -> str:
        """Stops recording and merges audio into final MP4 using MoviePy."""
        self.stop()
        final_path = os.path.abspath(output_path) if output_path else self.output_path

        if not self.audio_file_path:
            self._resolve_current_metadata()

        if self.audio_file_path and os.path.exists(self.audio_file_path):
            try:
                try:
                    from moviepy.editor import VideoFileClip, AudioFileClip
                except ImportError:
                    from moviepy import VideoFileClip, AudioFileClip

                temp_video = self.output_path
                if os.path.exists(temp_video):
                    print(f"[VideoRecorder] Merging audio track into video...")
                    video_clip = VideoFileClip(temp_video)
                    audio_clip = AudioFileClip(self.audio_file_path)

                    if audio_clip.duration > video_clip.duration:
                        audio_clip = audio_clip.subclipped(0, video_clip.duration) if hasattr(audio_clip, 'subclipped') else audio_clip.subclip(0, video_clip.duration)

                    final_clip = video_clip.with_audio(audio_clip) if hasattr(video_clip, 'with_audio') else video_clip.set_audio(audio_clip)
                    
                    out_target = final_path if final_path != temp_video else temp_video.replace(".mp4", "_final.mp4")
                    final_clip.write_videofile(out_target, codec="libx264", audio_codec="aac", logger=None)

                    video_clip.close()
                    audio_clip.close()

                    if os.path.exists(out_target) and out_target != temp_video:
                        if os.path.exists(temp_video):
                            os.remove(temp_video)
                        self.output_path = out_target
                    print(f"[VideoRecorder] AUDIO MERGE SUCCESS -> Saved at: {self.output_path}")
            except Exception as e:
                print(f"[VideoRecorder] Audio merge error: {e}")

        return self.output_path

    def cleanup(self, *args, **kwargs):
        self.stop()
        self.frame_angle = 0.0
        self._frames_written = 0

    def write_frame(self, current_lyric: str = "", prev_lyric: str = "", next_lyric: str = "", position_seconds: float = None):
        """Generates frame with top-left vinyl, dynamic background, and centered lyrics.

        `position_seconds` is the audio's real current playback position.
        Rather than writing exactly one frame per call (which drifts out of
        sync with the audio if calls don't land at a perfectly steady
        cadence - e.g. under render load), we compute how many frames
        *should* exist in the output by now for that position at self.fps,
        and pad with duplicates of this frame until the video's frame count
        catches up. This keeps the video's timeline locked to the actual
        audio position regardless of real-world timer jitter.
        """
        if not self.is_recording or self.writer is None:
            return

        # Fetch current dynamic track metadata
        self._resolve_current_metadata()

        # 1. Base Background
        if self.bg_template:
            frame = self.bg_template.copy()
        else:
            frame = Image.new("RGBA", (self.width, self.height), (15, 18, 28, 255))

        # 2. Render Spinning Disk in Top-Left Corner
        # Angle is derived directly from the audio's real playback position
        # (when known) rather than incremented once per write_frame() call.
        # That decouples spin speed from call frequency/frame duplication,
        # so every recording spins the disk at the same real-time (1x)
        # rate instead of drifting faster/slower with timer jitter.
        if position_seconds is not None:
            self.frame_angle = (position_seconds * self.ROTATION_DEG_PER_SEC) % 360.0
        else:
            self.frame_angle = (self.frame_angle + (self.ROTATION_DEG_PER_SEC / self.fps)) % 360.0

        disk_center = (210, 210)
        disk_radius = 150
        self._draw_top_left_spinning_disk(frame, disk_center, disk_radius, self.frame_angle)

        # 3. Render Floating Lyrics Style Text with auto-wrapping
        self._draw_floating_style_lyrics(frame, current_lyric, prev_lyric, next_lyric)

        # 4. Render App Branding
        self._draw_bottom_left_branding(frame)

        # Convert PIL RGBA image to OpenCV BGR frame for writing
        cv_frame = cv2.cvtColor(np.array(frame.convert("RGB")), cv2.COLOR_RGB2BGR)

        if position_seconds is None:
            # No position given - fall back to the old one-call-one-frame
            # behavior (used only if a caller doesn't pass a position).
            self.writer.write(cv_frame)
            self._frames_written += 1
            return

        # How many frames SHOULD exist by this point in the audio, at our
        # target fps? Write duplicates of this frame until we're caught up.
        target_frame_count = max(self._frames_written + 1, int(position_seconds * self.fps) + 1)
        while self._frames_written < target_frame_count:
            self.writer.write(cv_frame)
            self._frames_written += 1

    def _draw_top_left_spinning_disk(self, base_image: Image.Image, center: tuple, radius: int, angle: float):
        cx, cy = center
        disk_size = radius * 2

        disk_layer = Image.new("RGBA", (disk_size, disk_size), (0, 0, 0, 0))
        d_draw = ImageDraw.Draw(disk_layer)

        # Thin outer rim only - the cover art now fills almost the entire
        # disk instead of a small label-sized circle in the middle.
        d_draw.ellipse([0, 0, disk_size, disk_size], fill=(18, 18, 22, 255), outline=(60, 60, 70, 255), width=3)

        art_radius = radius - 6  # small rim left so the outline stays visible
        art_size = art_radius * 2

        if self.cover_image:
            mask = Image.new("L", (art_size, art_size), 0)
            m_draw = ImageDraw.Draw(mask)
            m_draw.ellipse([0, 0, art_size, art_size], fill=255)

            resized_cover = self.cover_image.resize((art_size, art_size), Image.Resampling.LANCZOS)
            disk_layer.paste(resized_cover, (radius - art_radius, radius - art_radius), mask)
        else:
            d_draw.ellipse([radius - art_radius, radius - art_radius, radius + art_radius, radius + art_radius], fill=(40, 40, 50, 255))

        hole_r = 10
        d_draw.ellipse([radius - hole_r, radius - hole_r, radius + hole_r, radius + hole_r], fill=(15, 15, 20, 255), outline=(90, 90, 100, 255), width=2)

        rotated_disk = disk_layer.rotate(-angle, resample=Image.Resampling.BICUBIC, center=(radius, radius))
        base_image.paste(rotated_disk, (cx - radius, cy - radius), rotated_disk)

        # Draw Active Song Title & Artist - sized up so they're actually
        # legible next to the disk instead of near-illegible small text.
        b_draw = ImageDraw.Draw(base_image)
        try:
            title_font = ImageFont.truetype("arial.ttf", 46)
            artist_font = ImageFont.truetype("arial.ttf", 34)
        except IOError:
            title_font = ImageFont.load_default()
            artist_font = ImageFont.load_default()

        text_x = cx + radius + 30
        b_draw.text((text_x, cy - 40), self.title, fill=(255, 255, 255, 255), font=title_font)
        b_draw.text((text_x, cy + 20), self.artist, fill=(190, 200, 220, 235), font=artist_font)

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
            main_font = ImageFont.truetype("arial.ttf", font_size)
            sub_font = ImageFont.truetype("arial.ttf", max(font_size - 56, 16))
        except IOError:
            main_font = ImageFont.load_default()
            sub_font = ImageFont.load_default()

        # Previous Line
        if prev:
            prev_wrapped = textwrap.fill(prev, width=wrap_width + 10)
            bbox = draw.multiline_textbbox((0, 0), prev_wrapped, font=sub_font, align="center")
            w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.multiline_text((center_x - w // 2, center_y - h - 70), prev_wrapped, fill=(200, 200, 210, 110), font=sub_font, align="center")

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
            draw.multiline_text((center_x - w // 2, center_y + (curr_h // 2) + 30), nxt_wrapped, fill=(200, 200, 210, 110), font=sub_font, align="center")

    def _draw_bottom_left_branding(self, frame: Image.Image):
        margin_x = 50
        margin_y = self.height - 80

        if self.app_logo:
            try:
                # Logo alone, no "NYIMBO" text alongside it - sized up
                # further for better visibility on the recorded video.
                logo_size = 100
                bottom_margin = 36
                logo_y = self.height - bottom_margin - logo_size
                logo_resized = self.app_logo.resize((logo_size, logo_size), Image.Resampling.LANCZOS)
                frame.paste(logo_resized, (margin_x, logo_y), logo_resized)
                return
            except Exception as e:
                print(f"[VideoRecorder] Could not draw app logo: {e}")

        # Fallback to the text mark if the logo failed to load for any reason.
        draw = ImageDraw.Draw(frame)
        text_x = margin_x
        try:
            app_font = ImageFont.truetype("arial.ttf", 24)
        except IOError:
            app_font = ImageFont.load_default()

        draw.text((text_x, margin_y), self.app_name, fill=(255, 255, 255, 200), font=app_font)
import os
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw
from PyQt6.QtCore import Qt

from core.video_recorder import VideoExportWorker, VideoRecorder
from core.utils import resource_path
from ui.main_window import MainWindow


class VideoExportWorkerTests(unittest.TestCase):
    def test_export_runs_on_a_background_thread(self):
        started = threading.Event()
        release = threading.Event()
        export_thread = []

        class BlockingRecorder:
            def export_video(
                self, output_path, audio_file_path, fps, progress_callback=None
            ):
                export_thread.append(threading.get_ident())
                started.set()
                if progress_callback is not None:
                    progress_callback(35)
                release.wait(2)
                return output_path

        worker = VideoExportWorker(
            BlockingRecorder(),
            "output.mp4",
            "audio.mp3",
        )
        progress = []
        worker.export_progress.connect(
            progress.append, Qt.ConnectionType.DirectConnection
        )
        main_thread = threading.get_ident()
        try:
            worker.start()
            self.assertTrue(started.wait(1))
            self.assertTrue(worker.isRunning())
            self.assertNotEqual(export_thread[0], main_thread)
        finally:
            release.set()
            self.assertTrue(worker.wait(2000))
        self.assertEqual(progress, [35])

    def test_recording_frames_are_rendered_on_a_background_thread(self):
        rendered_on = []
        angles = []
        lyrics = []
        rendering_started = threading.Event()
        allow_rendering = threading.Event()

        class FakeWriter:
            def write(self, frame):
                pass

            def release(self):
                pass

        recorder = VideoRecorder(
            output_path="recording.mp4",
            fps=20,
            width=8,
            height=8,
        )
        def render_frame(*args):
            rendering_started.set()
            allow_rendering.wait(2)
            rendered_on.append(threading.get_ident())
            angles.append(args[-1])
            lyrics.append(args[0])
            return object()

        recorder._render_frame = render_frame
        main_thread = threading.get_ident()

        with patch(
            "core.video_recorder._FFmpegFrameWriter",
            return_value=FakeWriter(),
        ):
            self.assertTrue(recorder.start())
            recorder.write_frame("First", position_seconds=0)
            self.assertTrue(rendering_started.wait(1))
            recorder.write_frame("Second", position_seconds=0.05)
            recorder.write_frame("Third", position_seconds=0.1)
            self.assertTrue(recorder.stop())
            self.assertTrue(recorder._frame_thread.is_alive())
            allow_rendering.set()
            self.assertTrue(recorder._wait_for_frames())

        self.assertEqual(len(rendered_on), 3)
        self.assertTrue(all(thread_id != main_thread for thread_id in rendered_on))
        self.assertEqual(angles, [0.0, 3.75, 7.5])
        self.assertEqual(lyrics, ["First", "Second", "Third"])

    def test_recorder_defaults_to_full_hd(self):
        recorder = VideoRecorder(output_path="recording.mp4")

        self.assertEqual((recorder.width, recorder.height), (1920, 1080))

    def test_logo_is_antialiased_cached_and_composited(self):
        recorder = VideoRecorder(output_path="recording.mp4")
        recorder.app_logo = Image.new("RGBA", (300, 300), (255, 255, 255, 0))
        ImageDraw.Draw(recorder.app_logo).ellipse(
            (15, 15, 285, 285),
            fill=(255, 255, 255, 255),
        )
        frame = Image.new("RGBA", (1920, 1080), (0, 0, 0, 255))

        recorder._draw_bottom_left_branding(frame)
        cached_logo = recorder._logo_overlay
        recorder._draw_bottom_left_branding(frame)

        alpha_values = set(cached_logo.getchannel("A").getdata())
        self.assertEqual(cached_logo.size, (120, 120))
        self.assertIs(recorder._logo_overlay, cached_logo)
        self.assertTrue(any(0 < alpha < 255 for alpha in alpha_values))
        self.assertEqual(frame.getpixel((110, 984)), (255, 255, 255, 255))

    def test_video_uses_original_app_logo_colors(self):
        recorder = VideoRecorder(output_path="recording.mp4")
        with Image.open(resource_path("assets/icons/logo.png")) as source:
            original = source.convert("RGBA")

        self.assertEqual(
            recorder.app_logo.getpixel((200, 200)),
            original.getpixel((200, 200)),
        )

    def test_song_end_stops_recording_and_starts_named_export(self):
        state = SimpleNamespace(
            _lyrics_sync_active=False,
            _song_finish_guard=False,
            timer=Mock(),
            floating_lyrics=Mock(),
            video_recorder=SimpleNamespace(is_recording=True),
            dashboard=SimpleNamespace(
                title_label=SimpleNamespace(text=lambda: "Test Song")
            ),
            repeat_mode=1,
            _is_video_mode=False,
            _audio_loaded=True,
            audio=Mock(),
        )
        exports = []

        def start_export(path, title, automatic=False):
            exports.append((path, title, automatic))
            state.video_recorder.is_recording = False

        state._default_video_export_path = lambda title: "test-song.mp4"
        state._begin_video_export = start_export

        with patch(
            "ui.main_window.QFileDialog.getSaveFileName",
            return_value=("test-song.mp4", "MP4 Video (*.mp4)"),
        ):
            MainWindow._on_song_finished(state)

        self.assertEqual(exports, [("test-song.mp4", "Test Song", True)])
        state.audio.seek.assert_called_once_with(0)


class MetadataCreditTests(unittest.TestCase):
    def test_artist_credit_tags_round_trip_without_comma_splitting(self):
        from mutagen.id3 import ID3

        tags = ID3()
        secondary = ["Second Artist", "Third, Artist"]
        featured = ["Featured One", "Featured Two"]

        MainWindow._replace_id3_artist_credits(tags, secondary, featured)

        self.assertEqual(
            MainWindow._id3_artist_credit_values(
                tags, "SECONDARY_ARTISTS"
            ),
            secondary,
        )
        self.assertEqual(
            MainWindow._id3_artist_credit_values(
                tags, "FEATURED_ARTISTS"
            ),
            featured,
        )

    def test_producer_credits_round_trip_across_metadata_tag_types(self):
        from mutagen.id3 import ID3

        producers = ["Producer One", "Producer Two"]
        id3_tags = ID3()
        MainWindow._replace_id3_artist_credits(
            id3_tags, [], [], producers
        )
        self.assertEqual(
            MainWindow._id3_artist_credit_values(id3_tags, "PRODUCERS"),
            producers,
        )

        vorbis_tags = {}
        MainWindow._replace_vorbis_artist_credits(
            vorbis_tags, [], [], producers
        )
        self.assertEqual(
            MainWindow._vorbis_artist_credit_values(vorbis_tags, "producers"),
            producers,
        )

        mp4_tags = {}
        MainWindow._replace_mp4_artist_credits(
            mp4_tags, [], [], producers
        )
        self.assertEqual(
            MainWindow._mp4_artist_credit_values(mp4_tags, "PRODUCERS"),
            producers,
        )

    def test_export_filename_uses_structured_credits(self):
        state = SimpleNamespace(
            _current_primary_artist="Primary Artist",
            _current_artist="",
            _current_secondary_artists=[
                "Secondary Artist",
                "Third Artist",
            ],
            _current_featured_artists=[
                "Featured Artist",
                "Second Featured Artist",
            ],
            _current_title="",
            _clean_artist_values=MainWindow._clean_artist_values,
        )
        with tempfile.TemporaryDirectory() as output_dir:
            with patch(
                "ui.main_window.QStandardPaths.writableLocation",
                return_value=output_dir,
            ):
                output_path = MainWindow._default_video_export_path(
                    state, "Song: Title"
                )

        self.assertEqual(
            os.path.basename(output_path),
            "Primary Artist & Secondary Artist & Third Artist - Song Title "
            "feat. Featured Artist & Second Featured Artist "
            "(Official Nyimbo Lyric Video).mp4",
        )


if __name__ == "__main__":
    unittest.main()

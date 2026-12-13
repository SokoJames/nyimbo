import os
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw
from PyQt6.QtCore import Qt

from core.video_recorder import VIDEO_TEMPLATES, VideoExportWorker, VideoRecorder
from core.utils import app_logo_path, resource_path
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
        templates = []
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
        recorder.template_id = "gallery"

        def render_frame(*args):
            rendering_started.set()
            allow_rendering.wait(2)
            rendered_on.append(threading.get_ident())
            angles.append(args[-1])
            templates.append(args[-2])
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
        self.assertEqual(templates, ["gallery"] * 3)
        self.assertEqual(lyrics, ["First", "Second", "Third"])

    def test_video_templates_render_distinct_light_previews(self):
        previews = [
            VideoRecorder.render_template_preview(
                template["id"], width=320, height=180
            )
            for template in VIDEO_TEMPLATES
        ]

        self.assertEqual(
            [preview.shape for preview in previews],
            [(180, 320, 3)] * len(VIDEO_TEMPLATES),
        )
        self.assertTrue(all(preview.mean() > 200 for preview in previews))
        self.assertEqual(
            len({tuple(preview[0, 0]) for preview in previews}),
            len(VIDEO_TEMPLATES),
        )

    def test_start_recording_uses_selected_video_template(self):
        state = SimpleNamespace(
            video_recorder=Mock(start_recording=Mock(return_value=True)),
            audio=Mock(),
            timer=Mock(),
            header=SimpleNamespace(
                set_play_icon=Mock(),
                icon=Mock(),
                record_btn=Mock(),
                templates_btn=Mock(),
            ),
            _update_playback_timer_rate=Mock(),
            show_lyrics_view=Mock(),
        )

        MainWindow.start_video_recording(state, "paper")

        self.assertEqual(state.video_recorder.template_id, "paper")
        state.video_recorder.start_recording.assert_called_once_with()
        state.video_recorder.write_frame.assert_called_once_with(
            "", "", "", position_seconds=0.0
        )
        state.header.templates_btn.setEnabled.assert_called_once_with(False)
        state.show_lyrics_view.assert_called_once_with()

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
        with Image.open(app_logo_path()) as source:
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

    def test_export_video_stream_copies_without_moviepy_reencode(self):
        import subprocess

        with tempfile.TemporaryDirectory() as directory:
            recorded_path = os.path.join(directory, "recorded.mp4")
            audio_path = os.path.join(directory, "song.mp3")
            final_path = os.path.join(directory, "final.mp4")
            with open(recorded_path, "wb") as handle:
                handle.write(b"fake-h264")
            with open(audio_path, "wb") as handle:
                handle.write(b"fake-audio")

            recorder = VideoRecorder(output_path=recorded_path, fps=30)

            def fake_run(cmd, **_kwargs):
                staging_path = cmd[-1]
                with open(staging_path, "wb") as handle:
                    handle.write(b"muxed-mp4")
                return SimpleNamespace(returncode=0, stderr="")

            progress = []
            with (
                patch("core.video_recorder.subprocess.run", side_effect=fake_run) as mock_run,
                patch("core.video_recorder.imageio_ffmpeg.get_ffmpeg_exe", return_value="ffmpeg.exe"),
            ):
                result = recorder.export_video(
                    output_path=final_path,
                    audio_file_path=audio_path,
                    progress_callback=progress.append,
                )

            self.assertEqual(result, final_path)
            self.assertTrue(os.path.isfile(final_path))
            self.assertFalse(os.path.exists(recorded_path))
            self.assertEqual(progress, [10, 100])
            cmd = mock_run.call_args[0][0]
            self.assertIn("-c:v", cmd)
            self.assertEqual(cmd[cmd.index("-c:v") + 1], "copy")
            if hasattr(subprocess, "CREATE_NO_WINDOW"):
                self.assertEqual(
                    mock_run.call_args[1]["creationflags"],
                    subprocess.CREATE_NO_WINDOW,
                )

    def test_begin_video_export_runs_without_progress_dialog(self):
        from unittest.mock import MagicMock

        state = SimpleNamespace(
            _video_export_worker=None,
            _video_export_title="",
            _video_export_automatic=False,
            _video_export_progress_dialog=None,
            header=SimpleNamespace(
                record_btn=MagicMock(),
                icon=MagicMock(),
            ),
            video_recorder=Mock(),
            audio=SimpleNamespace(file_path="song.mp3"),
            statusBar=Mock(return_value=Mock()),
            _show_status_message=Mock(),
            _on_video_export_completed=Mock(),
        )
        fake_worker = MagicMock()
        with patch("ui.main_window.VideoExportWorker", return_value=fake_worker):
            started = MainWindow._begin_video_export(
                state, "out.mp4", "Song", automatic=False
            )

        self.assertTrue(started)
        self.assertIsNone(state._video_export_progress_dialog)
        fake_worker.start.assert_called_once_with()

    def test_completed_export_is_added_to_video_playlist_without_modal(self):
        state = SimpleNamespace(
            _video_export_worker=None,
            _video_export_title="Song",
            _video_export_automatic=False,
            _pending_youtube_upload=None,
            _video_export_progress_dialog=None,
            video_recorder=Mock(),
            header=SimpleNamespace(record_btn=Mock()),
            playlist_panel=SimpleNamespace(add_item=Mock()),
            _show_status_message=Mock(),
        )

        with patch("ui.main_window.QMessageBox") as message_box:
            MainWindow._on_video_export_completed(
                state, True, "saved-song.mp4"
            )

        state.playlist_panel.add_item.assert_called_once_with("saved-song.mp4")
        message_box.assert_not_called()

    def test_status_messages_do_not_reopen_the_hidden_status_bar(self):
        bar = Mock()
        state = SimpleNamespace(statusBar=Mock(return_value=bar))

        MainWindow._show_status_message(state, "Speech recognition failed.")

        bar.show.assert_not_called()
        bar.showMessage.assert_called_once_with(
            "Speech recognition failed.", 0
        )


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

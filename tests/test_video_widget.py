import os
import unittest
from unittest.mock import Mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtMultimedia import QAudioBuffer, QAudioFormat, QMediaPlayer
from PyQt6.QtWidgets import QApplication, QMainWindow, QStackedWidget

from core.video_engine import VideoEngine
from ui.floating_video import FloatingVideoWindow
from ui.video_widget import VideoWidget


class VideoBehaviorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_video_position_is_restored_after_media_load(self):
        engine = VideoEngine()
        player = Mock()
        engine.player = player
        engine._pending_playback_restore = (12500, True)

        player.mediaStatus.return_value = QMediaPlayer.MediaStatus.NoMedia
        engine._restore_playback_if_ready()
        player.setPosition.assert_not_called()
        player.play.assert_not_called()

        player.mediaStatus.return_value = QMediaPlayer.MediaStatus.LoadedMedia
        engine._restore_playback_if_ready()
        player.setPosition.assert_called_once_with(12500)
        player.play.assert_called_once_with()
        self.assertIsNone(engine._pending_playback_restore)

    def test_video_content_rect_preserves_portrait_aspect_ratio(self):
        widget = VideoWidget()
        widget.video_surface.resize(640, 360)
        widget.video_size = QSize(1080, 1920)

        rect = widget._video_content_rect()

        self.assertEqual(rect.height(), 360)
        self.assertLessEqual(abs(rect.width() - 202), 1)
        self.assertLessEqual(abs(rect.center().x() - 320), 1)

    def test_video_size_signal_uses_current_sink_size(self):
        widget = VideoWidget()

        widget.video_surface.videoSink().videoSizeChanged.emit()

        self.assertEqual(widget.video_size, QSize())

    def test_video_audio_buffer_produces_spectrum_bars_and_beat_level(self):
        engine = VideoEngine()
        engine.is_playing = True
        visualizer_data = []
        engine.spectrum_changed.connect(
            lambda levels, beat_level: visualizer_data.append(
                (levels, beat_level)
            )
        )
        audio_format = QAudioFormat()
        audio_format.setSampleRate(48000)
        audio_format.setChannelCount(2)
        audio_format.setSampleFormat(QAudioFormat.SampleFormat.Float)
        times = np.arange(1024, dtype=np.float32) / 48000
        bass = 0.8 * np.sin(2 * np.pi * 60 * times)
        stereo = np.column_stack((bass, bass)).astype(np.float32)

        engine._on_audio_buffer_received(
            QAudioBuffer(stereo.tobytes(), audio_format)
        )

        self.assertEqual(len(visualizer_data), 1)
        self.assertGreater(len(visualizer_data[0][0]), 1)
        self.assertGreater(float(np.max(visualizer_data[0][0])), 0)
        self.assertGreater(visualizer_data[0][1], 0)
        engine.cleanup()

    def test_caption_wraps_for_a_small_popout(self):
        overlay = VideoWidget().lyrics_overlay
        font = QFont("Segoe UI", 12, QFont.Weight.Bold)

        lines, active = overlay._wrap_caption(
            "This subtitle line wraps on a narrow video surface",
            QFontMetrics(font),
            180,
            3,
        )

        self.assertGreater(len(lines), 1)
        self.assertIsNotNone(active)

    def test_caption_remains_attached_when_video_moves_to_popout(self):
        widget = VideoWidget()
        main_window = QMainWindow()
        stack = QStackedWidget()
        main_window.setCentralWidget(stack)
        stack.addWidget(widget)
        widget.resize(640, 360)
        widget.lyrics_overlay.set_caption("Caption stays visible")
        main_window.show()
        self.app.processEvents()
        widget._sync_caption_overlay()
        self.assertTrue(widget.lyrics_overlay.isVisible())

        popout = FloatingVideoWindow(widget, main_window)
        self.assertEqual(stack.indexOf(widget), -1)
        self.assertIs(widget.parentWidget(), popout)
        popout.show()
        widget.show()
        self.app.processEvents()
        widget._sync_caption_overlay()
        self.app.processEvents()

        self.assertTrue(widget.lyrics_overlay.isVisible())
        self.assertEqual(
            widget.lyrics_overlay.geometry().topLeft(),
            widget.video_surface.mapToGlobal(
                widget._caption_content_rect().topLeft()
            ),
        )
        stack.insertWidget(1, widget)
        popout.close()
        self.assertGreaterEqual(stack.indexOf(widget), 0)
        self.assertIs(widget.parentWidget(), stack)
        main_window.close()

    def test_popout_size_fits_video_to_available_screen(self):
        widget = VideoWidget()
        owner = QMainWindow()
        window = FloatingVideoWindow(widget, owner)
        window._fit_to_video_size(QSize(1920, 1080))
        available = self.app.primaryScreen().availableGeometry()

        self.assertLessEqual(window.width(), min(400, int(available.width() * 0.4)) + 1)
        self.assertLessEqual(window.height(), min(225, int(available.height() * 0.4)) + 1)
        self.assertLess(
            abs(window.width() / window.height() - 16 / 9),
            0.02,
        )

        window._fit_to_video_size(QSize(1080, 1920))
        self.assertLess(
            abs(window.width() / window.height() - 9 / 16),
            0.02,
        )

    def test_video_size_change_preserves_moved_popout_position(self):
        widget = VideoWidget()
        owner = QMainWindow()
        window = FloatingVideoWindow(widget, owner)
        window.show()
        self.app.processEvents()

        window.move(80, 100)
        self.app.processEvents()
        position = window.pos()
        window._fit_to_video_size(QSize(1080, 1920))

        self.assertEqual(window.pos(), position)
        window.close()

    def test_caption_follows_a_dragged_popout_window(self):
        widget = VideoWidget()
        owner = QMainWindow()
        window = FloatingVideoWindow(widget, owner)
        widget.set_detached(True)
        window.show()
        widget.show()
        widget.update_lyrics("Caption follows the video")
        self.app.processEvents()
        widget._sync_caption_overlay()

        window.move(window.x() + 50, window.y() + 40)
        self.app.processEvents()
        widget._sync_caption_overlay()

        expected = widget.video_surface.mapToGlobal(
            widget._caption_content_rect().topLeft()
        )
        self.assertEqual(widget.lyrics_overlay.geometry().topLeft(), expected)
        window.close()

    def test_video_popout_is_a_topmost_tool_window_in_the_same_app(self):
        widget = VideoWidget()
        owner = QMainWindow()
        window = FloatingVideoWindow(widget, owner)

        self.assertIs(window.parentWidget(), owner)
        self.assertTrue(window.windowFlags() & Qt.WindowType.Tool)
        self.assertTrue(
            window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
        )

    def test_video_popout_stays_visible_when_main_window_is_hidden(self):
        widget = VideoWidget()
        owner = QMainWindow()
        window = FloatingVideoWindow(widget, owner)
        owner.show()
        window.show()
        self.app.processEvents()

        owner.hide()
        window._force_show_unminimized()
        self.app.processEvents()

        self.assertTrue(window.isVisible())
        window.close()

    def test_fullscreen_can_be_toggled_on_the_popout(self):
        widget = VideoWidget()
        owner = QMainWindow()
        window = FloatingVideoWindow(widget, owner)
        widget.set_detached(True)
        window.show()
        widget.show()
        widget.update_lyrics("Fullscreen captions remain visible")
        self.app.processEvents()

        window.toggle_fullscreen()
        self.app.processEvents()
        widget._sync_caption_overlay()
        self.assertTrue(window.isFullScreen())
        self.assertTrue(widget.lyrics_overlay.isVisible())

        window.toggle_fullscreen()
        self.app.processEvents()
        widget._sync_caption_overlay()
        self.assertFalse(window.isFullScreen())
        self.assertTrue(widget.lyrics_overlay.isVisible())
        window.close()

    def test_fullscreen_only_exposes_edit_and_popout_controls(self):
        widget = VideoWidget()

        widget.set_fullscreen(True)

        self.assertTrue(widget.controls_overlay.fullscreen_button.isHidden())
        self.assertFalse(widget.controls_overlay.captions_button.isHidden())
        self.assertFalse(widget.controls_overlay.edit_lyrics_button.isHidden())
        self.assertFalse(widget.controls_overlay.popout_button.isHidden())

    def test_captions_toggle_hides_and_restores_video_lyrics(self):
        widget = VideoWidget()
        main_window = QMainWindow()
        main_window.setCentralWidget(widget)
        widget.resize(640, 360)
        main_window.show()
        self.app.processEvents()

        toggled = []
        widget.captions_toggled.connect(toggled.append)
        widget.update_lyrics("Visible line")
        widget._sync_caption_overlay()
        self.assertTrue(widget.is_captions_enabled())
        self.assertTrue(widget.lyrics_overlay.isVisible())

        widget.controls_overlay.captions_button.click()
        self.app.processEvents()
        self.assertFalse(widget.is_captions_enabled())
        self.assertFalse(widget.lyrics_overlay.isVisible())
        self.assertEqual(toggled, [False])

        widget.update_lyrics("Updated line while hidden")
        widget._sync_caption_overlay()
        self.assertFalse(widget.lyrics_overlay.isVisible())

        widget.controls_overlay.captions_button.click()
        self.app.processEvents()
        self.assertTrue(widget.is_captions_enabled())
        self.assertTrue(widget.lyrics_overlay.isVisible())
        self.assertEqual(
            widget.lyrics_overlay.current_text, "Updated line while hidden"
        )
        self.assertEqual(toggled, [False, True])
        main_window.close()

    def test_fullscreen_controls_reappear_on_movement_then_auto_hide(self):
        widget = VideoWidget()
        widget.resize(640, 360)
        widget.show()
        self.app.processEvents()
        widget._cursor_over_video_surface = lambda: True
        widget.set_fullscreen(True)

        widget._reveal_fullscreen_controls()
        self.assertTrue(widget.controls_overlay.isVisible())
        widget._hide_controls_if_pointer_outside()
        self.assertFalse(widget.controls_overlay.isVisible())
        widget.hide()

    def test_controls_visibility_tracks_video_hover(self):
        widget = VideoWidget()
        widget.resize(640, 360)
        widget.show()
        self.app.processEvents()

        widget._cursor_over_video_surface = lambda: False
        widget._sync_controls_overlay()
        self.assertFalse(widget.controls_overlay.isVisible())

        widget._cursor_over_video_surface = lambda: True
        widget._sync_controls_overlay()
        self.assertTrue(widget.controls_overlay.isVisible())
        widget.hide()

    def test_video_preserves_native_aspect_ratio_across_resolutions(self):
        widget = VideoWidget()
        widget.video_surface.resize(1366, 600)
        for video_size in (QSize(1920, 1080), QSize(2560, 1080), QSize(1440, 1080), QSize(1080, 1920)):
            widget.video_size = video_size
            widget._update_aspect_ratio_mode()
            self.assertEqual(
                widget.video_surface.aspectRatioMode(),
                Qt.AspectRatioMode.KeepAspectRatio,
            )
            rect = widget._video_content_rect()
            expected_ratio = video_size.width() / video_size.height()
            actual_ratio = rect.width() / max(1, rect.height())
            self.assertLess(abs(actual_ratio - expected_ratio), 0.02)

    def test_video_mode_hides_cover_art_and_audio_only_toolbar_buttons(self):
        from unittest.mock import patch
        from ui.main_window import MainWindow
        from ui.playlist_panel import PlaylistPanel

        with patch.object(PlaylistPanel, "start_library_scan"):
            window = MainWindow()
        try:
            window._sync_media_mode_ui(True)
            self.assertTrue(window.dashboard.cover_label.isHidden())
            self.assertTrue(window.header.view_lyrics_btn.isHidden())
            self.assertTrue(window.header.view_info_btn.isHidden())
            self.assertTrue(window.header.equalizer_btn.isHidden())
            self.assertTrue(window.header.record_btn.isHidden())
            self.assertFalse(window.header.youtube_btn.isHidden())

            window._sync_media_mode_ui(False)
            self.assertFalse(window.dashboard.cover_label.isHidden())
            self.assertFalse(window.header.view_lyrics_btn.isHidden())
            self.assertFalse(window.header.view_info_btn.isHidden())
            self.assertFalse(window.header.equalizer_btn.isHidden())
            self.assertFalse(window.header.record_btn.isHidden())
        finally:
            window.close()

    def test_video_overlays_hide_while_modal_dialog_is_open(self):
        from unittest.mock import patch

        widget = VideoWidget()
        main_window = QMainWindow()
        main_window.setCentralWidget(widget)
        widget.resize(640, 360)
        main_window.show()
        self.app.processEvents()

        widget.update_lyrics("Floating subtitle")
        widget._sync_caption_overlay()
        self.assertTrue(widget.lyrics_overlay.isVisible())

        with patch.object(QApplication, "activeModalWidget", return_value=object()):
            widget._sync_video_overlays()
            self.assertFalse(widget.lyrics_overlay.isVisible())
            self.assertFalse(widget.controls_overlay.isVisible())

        widget._sync_caption_overlay()
        self.assertTrue(widget.lyrics_overlay.isVisible())
        main_window.close()

    def test_video_control_overlay_buttons_emit_signals_and_have_solid_backdrop(self):
        widget = VideoWidget()
        events = []
        widget.popout_requested.connect(lambda: events.append("popout"))
        widget.captions_toggled.connect(lambda on: events.append(("captions", on)))
        widget.edit_lyrics_requested.connect(lambda: events.append("edit"))
        widget.fullscreen_requested.connect(lambda: events.append("fullscreen"))

        widget.controls_overlay.show()
        self.app.processEvents()
        # Center of each button must have non-zero alpha so Windows layered
        # windows do not pass clicks through to the video surface behind it.
        grabbed = widget.controls_overlay.grab().toImage()
        for btn in (
            widget.controls_overlay.popout_button,
            widget.controls_overlay.captions_button,
            widget.controls_overlay.edit_lyrics_button,
            widget.controls_overlay.fullscreen_button,
        ):
            center = btn.mapTo(widget.controls_overlay, btn.rect().center())
            self.assertGreater(grabbed.pixelColor(center).alpha(), 100)

        widget.controls_overlay.popout_button.click()
        widget.controls_overlay.captions_button.click()
        widget.controls_overlay.edit_lyrics_button.click()
        widget.controls_overlay.fullscreen_button.click()
        widget.controls_overlay.hide()

        self.assertEqual(
            events,
            ["popout", ("captions", False), "edit", "fullscreen"],
        )


if __name__ == "__main__":
    unittest.main()

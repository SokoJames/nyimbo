import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, QSize, Qt
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtMultimedia import QMediaPlayer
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
            widget.video_surface.mapToGlobal(QPoint(0, 0)),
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

    def test_video_popout_is_an_owned_tool_window(self):
        widget = VideoWidget()
        owner = QMainWindow()
        window = FloatingVideoWindow(widget, owner)

        self.assertIs(window.parentWidget(), owner)
        self.assertTrue(window.windowFlags() & Qt.WindowType.Tool)

    def test_fullscreen_can_be_toggled_on_the_popout(self):
        widget = VideoWidget()
        owner = QMainWindow()
        window = FloatingVideoWindow(widget, owner)
        window.show()
        self.app.processEvents()

        window.toggle_fullscreen()
        self.app.processEvents()
        self.assertTrue(window.isFullScreen())

        window.toggle_fullscreen()
        self.app.processEvents()
        self.assertFalse(window.isFullScreen())
        window.close()

    def test_fullscreen_only_exposes_edit_and_popout_controls(self):
        widget = VideoWidget()

        widget.set_fullscreen(True)

        self.assertTrue(widget.controls_overlay.fullscreen_button.isHidden())
        self.assertFalse(widget.controls_overlay.edit_lyrics_button.isHidden())
        self.assertFalse(widget.controls_overlay.popout_button.isHidden())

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


if __name__ == "__main__":
    unittest.main()

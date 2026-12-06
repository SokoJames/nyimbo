import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import QApplication

from ui.floating_lyrics import FloatingLyrics, OutlinedLabel


class FloatingLyricsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_wrapping_splits_long_words_without_exceeding_width(self):
        font = QFont("Segoe UI", 16, QFont.Weight.Bold)
        metrics = QFontMetrics(font)
        lines = OutlinedLabel.wrapped_lines(
            "A" * 250 + " lyric continues here",
            metrics,
            180,
        )

        self.assertGreater(len(lines), 1)
        self.assertTrue(
            all(metrics.horizontalAdvance(line) <= 180 for line in lines)
        )

    def test_long_lyrics_fit_inside_the_available_screen(self):
        lyrics = FloatingLyrics()
        text = "Averylongunbrokenlyricword " * 120
        lyrics.update_lyrics(text)
        self.app.processEvents()

        available = self.app.primaryScreen().availableGeometry()
        geometry = lyrics.geometry()
        metrics = QFontMetrics(lyrics.lyrics_label.font())
        lines = OutlinedLabel.wrapped_lines(
            lyrics.lyrics_label.text(),
            metrics,
            lyrics.lyrics_label.contentsRect().width(),
        )

        self.assertGreaterEqual(geometry.left(), available.left())
        self.assertGreaterEqual(geometry.top(), available.top())
        self.assertLessEqual(geometry.right(), available.right())
        self.assertLessEqual(geometry.bottom(), available.bottom())
        self.assertLessEqual(
            len(lines) * metrics.lineSpacing(),
            lyrics.lyrics_label.contentsRect().height(),
        )
        lyrics.close()


if __name__ == "__main__":
    unittest.main()

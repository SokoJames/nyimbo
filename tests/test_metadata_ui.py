import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from mutagen.id3 import TCON

from ui.dashboard_panel import DashboardPanel, METADATA_GENRES, WheelSafeComboBox


class MetadataGenreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_genre_suggestions_include_standard_and_zambian_genres(self):
        self.assertTrue(set(TCON.GENRES).issubset(METADATA_GENRES))
        self.assertIn("Hip-Hop/Rap", METADATA_GENRES)
        self.assertIn("Kalindula", METADATA_GENRES)
        self.assertIn("Zamrock", METADATA_GENRES)

    def test_wheel_does_not_change_closed_genre_combo(self):
        combo = WheelSafeComboBox()
        combo.addItems(["Pop", "Rock"])
        combo.setCurrentIndex(0)
        event = Mock()

        combo.wheelEvent(event)

        event.ignore.assert_called_once_with()
        self.assertEqual(combo.currentIndex(), 0)

    def test_producer_rows_are_separate_and_addable(self):
        callback = lambda *args: None
        parent = type("Parent", (), {
            "on_slider_pressed": callback,
            "on_slider_moved": callback,
            "on_slider_released": callback,
            "upload_and_sync_lyrics": callback,
            "metadata_load_cover": callback,
            "metadata_remove_cover": callback,
            "save_metadata": callback,
            "_current_media_path": "",
        })()
        dashboard = DashboardPanel(parent)

        dashboard.set_metadata_credits("producer", ["Producer One"])
        dashboard._add_metadata_credit_row("producer", "Producer Two")

        self.assertEqual(
            dashboard.get_metadata_credits("producer"),
            ["Producer One", "Producer Two"],
        )
        self.assertTrue(dashboard.meta_genre.isEditable())
        self.assertGreater(
            dashboard.meta_genre.findText("Hip-Hop/Rap"),
            -1,
        )
        self.assertEqual(
            dashboard.meta_year.calendarWidget().objectName(),
            "metaYearCalendar",
        )


if __name__ == "__main__":
    unittest.main()

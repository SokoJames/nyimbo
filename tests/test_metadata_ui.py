import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox

from mutagen.id3 import TCON

from ui.dashboard_panel import DashboardPanel, METADATA_GENRES, WheelSafeComboBox
from ui.lyrics_sync_dialog import LyricsSyncDialog
from ui.metadata_prompt import MetadataPrompt
from ui.video_templates import VideoTemplatesPage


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

    def test_lookup_prompt_shows_only_artist_title_and_buttons(self):
        prompt = MetadataPrompt(
            None,
            "song.mp3",
            "Artist",
            "Possibly wrong title",
            search_mode=True,
        )

        self.assertEqual(prompt.windowTitle(), "Search Online Lyrics")
        self.assertEqual(prompt.artist_edit.text(), "Artist")
        self.assertEqual(prompt.title_edit.text(), "Possibly wrong title")
        self.assertFalse(hasattr(prompt, "info_label"))
        self.assertEqual(prompt.search_btn.text(), "Search")
        self.assertIn("color: #1a1a1a", prompt.styleSheet())
        self.assertNotIn("color: white", prompt.styleSheet())
        self.assertTrue(prompt.import_btn.isHidden())
        self.assertTrue(prompt.sync_btn.isHidden())
        prompt.close()

        prompt_not_found = MetadataPrompt(
            None,
            "song.mp3",
            "Artist",
            "Title",
            search_mode=False,
        )
        from PyQt6.QtWidgets import QLabel

        label_texts = [lbl.text() for lbl in prompt_not_found.findChildren(QLabel)]
        self.assertEqual(label_texts, ["Artist:", "Title:"])
        prompt_not_found.close()

    def test_video_template_gallery_previews_and_starts_selected_style(self):
        start_recording = Mock()
        parent = SimpleNamespace(
            dashboard=SimpleNamespace(
                title_label=Mock(text=Mock(return_value="Song")),
                artist_label=Mock(text=Mock(return_value="Artist")),
                current_lyric=Mock(text=Mock(return_value="Current lyric")),
                prev_lyric=Mock(text=Mock(return_value="Previous lyric")),
                next_lyric=Mock(text=Mock(return_value="Next lyric")),
            ),
            current_cover_data=None,
            audio=SimpleNamespace(file_path="song.mp3"),
            video_recorder=SimpleNamespace(
                template_id="sunrise",
                recording=False,
            ),
            start_video_recording=start_recording,
        )
        page = VideoTemplatesPage(parent)

        page.refresh()
        page.select_template("paper")
        page.start_button.click()

        self.assertEqual(len(page._template_buttons), 3)
        self.assertFalse(page.preview.pixmap().isNull())
        self.assertTrue(page.start_button.isEnabled())
        start_recording.assert_called_once_with("paper")

    def test_found_lyrics_are_accepted_without_manual_sync(self):
        found_lyrics = "[00:02.00]Found line"
        dialog = LyricsSyncDialog(
            None,
            "song.mp3",
            lambda: 0.0,
            initial_content="Old line",
            start_playback=lambda: None,
            pause_playback=lambda: None,
        )

        with patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
        ):
            dialog.set_online_lookup_result(found_lyrics)

        self.assertEqual(dialog.synced_lyrics, found_lyrics)
        self.assertEqual(dialog.result(), LyricsSyncDialog.DialogCode.Accepted)
        dialog.close()


if __name__ == "__main__":
    unittest.main()

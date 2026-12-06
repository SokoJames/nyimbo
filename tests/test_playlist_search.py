import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import QApplication, QMainWindow, QListWidgetItem

from ui.playlist_panel import PlaylistPanel
from ui.video_widget import VideoWidget


class PlaylistSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.owner = QMainWindow()
        self.owner.audio = Mock(file_path=None)
        self.owner.on_playlist_changed = Mock()
        self.panel = PlaylistPanel(self.owner)

    def test_search_filters_videos_singles_and_album_entries(self):
        album = {
            "id": 1,
            "name": "Summer Album",
            "songs": [r"C:\music\Song Title.mp3"],
            "expanded": False,
        }
        album_item = QListWidgetItem("Summer Album")
        album_item.setData(self.panel.TYPE_ROLE, "album")
        album_item.setData(self.panel.ALBUM_ROLE, album)
        self.panel.list_widget.addItem(album_item)

        video = self._add_item(self.panel.videos_list, "Video Song")
        other_video = self._add_item(self.panel.videos_list, "Other Video")
        single = self._add_item(self.panel.singles_list, "Song Single")
        other_single = self._add_item(self.panel.singles_list, "Other Single")

        self.panel.search_input.setText("song")

        self.assertFalse(video.isHidden())
        self.assertTrue(other_video.isHidden())
        self.assertFalse(single.isHidden())
        self.assertTrue(other_single.isHidden())
        self.assertFalse(album_item.isHidden())

        self.panel.search_input.clear()

        self.assertFalse(video.isHidden())
        self.assertFalse(other_video.isHidden())
        self.assertFalse(single.isHidden())
        self.assertFalse(other_single.isHidden())
        self.assertFalse(album_item.isHidden())

    @staticmethod
    def _add_item(widget, title):
        item = QListWidgetItem(title)
        item.setData(PlaylistPanel.TITLE_ROLE, title)
        widget.addItem(item)
        return item


class VideoOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_caption_excludes_the_video_controls_area(self):
        widget = VideoWidget()
        widget.video_surface.resize(640, 360)
        widget.video_size = QSize(640, 360)

        caption_rect = widget._caption_content_rect()
        controls_bottom = widget.controls_overlay.height() + 12

        self.assertGreater(caption_rect.top(), controls_bottom)


if __name__ == "__main__":
    unittest.main()

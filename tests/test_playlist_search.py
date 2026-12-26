import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPalette
from PyQt6.QtWidgets import (
    QApplication,
    QListWidgetItem,
    QMainWindow,
    QStyle,
    QStyleOptionViewItem,
)

from config.themes import get_theme
from core.media_library import MediaLibraryScanWorker
from ui.playlist_panel import AlbumDelegate, PlaylistPanel
from ui.main_window import MainWindow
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

    def test_library_records_group_by_album_metadata(self):
        records = [
            {
                "path": r"C:\music\album\track-2.mp3",
                "title": "Second Track",
                "artist": "Artist",
                "album": "Album",
                "album_artist": "Artist",
                "track_number": 2,
                "disc_number": 1,
                "is_video": False,
            },
            {
                "path": r"D:\archive\track-1.mp3",
                "title": "First Track",
                "artist": "Artist",
                "album": "Album",
                "album_artist": "Artist",
                "track_number": 1,
                "disc_number": 1,
                "is_video": False,
            },
            {
                "path": r"C:\music\single.mp3",
                "title": "Single",
                "artist": "Artist",
                "album": "",
                "album_artist": "",
                "track_number": 0,
                "disc_number": 0,
                "is_video": False,
            },
            {
                "path": r"C:\music\video.mp4",
                "title": "Video",
                "artist": "",
                "album": "",
                "album_artist": "",
                "track_number": 0,
                "disc_number": 0,
                "is_video": True,
            },
        ]

        self.panel.add_library_records(records)

        self.assertEqual(self.panel.list_widget.count(), 1)
        album = self.panel.list_widget.item(0).data(
            self.panel.ALBUM_ROLE
        )
        self.assertEqual(album["name"], "Album")
        self.assertEqual(
            [os.path.basename(path) for path in album["songs"]],
            ["track-1.mp3", "track-2.mp3"],
        )
        self.assertEqual(self.panel.singles_list.count(), 1)
        self.assertEqual(self.panel.videos_list.count(), 1)
        self.assertEqual(len(self.panel.get_playable_paths()), 4)

    def test_removing_album_forgets_its_saved_tracks(self):
        records = [
            {
                "path": r"C:\music\album\track-1.mp3",
                "title": "First Track",
                "album": "Album",
                "album_artist": "Artist",
            },
            {
                "path": r"C:\music\album\track-2.mp3",
                "title": "Second Track",
                "album": "Album",
                "album_artist": "Artist",
            },
        ]
        self.panel.add_library_records(
            records,
            session_paths=[record["path"] for record in records],
        )

        self.panel._remove_album(self.panel.list_widget.item(0))

        self.assertEqual(self.panel.get_session_paths(), [])
        self.assertEqual(self.panel.get_playable_paths(), [])

    def test_removing_album_track_forgets_its_saved_path(self):
        path = r"C:\music\album\track-1.mp3"
        self.panel.add_library_records(
            [
                {
                    "path": path,
                    "title": "Track",
                    "album": "Album",
                    "album_artist": "Artist",
                }
            ],
            session_paths=[path],
        )
        album_item = self.panel.list_widget.item(0)
        self.panel._expand_album(album_item)
        song_item = self.panel.list_widget.item(1)

        self.panel._remove_song_from_album(song_item)

        self.assertEqual(self.panel.get_session_paths(), [])

    def test_library_scan_progress_connects_to_qobject_receiver(self):
        worker = MediaLibraryScanWorker(roots=[])

        worker.signals.progress.connect(
            self.panel._library_scan_receiver.progress
        )
        worker.signals.progress.emit(12)

        self.assertEqual(
            self.owner.statusBar().currentMessage(),
            "Scanning local drives... found 12 media files",
        )

    def test_multidisc_album_formats_middle_dots_and_collapsible_disks(self):
        records = [
            {
                "path": r"C:\music\jcole\d2_t1.mp3",
                "title": "Second Disc Song",
                "artist": "J. Cole",
                "album": "2014 FHD",
                "album_artist": "J. Cole",
                "track_number": 1,
                "disc_number": 2,
                "is_video": False,
            },
            {
                "path": r"C:\music\jcole\d1_t1.mp3",
                "title": "First Disc Song",
                "artist": "J. Cole",
                "album": "2014 FHD",
                "album_artist": "J. Cole",
                "track_number": 1,
                "disc_number": 1,
                "is_video": False,
            },
            {
                "path": r"C:\music\jcole\d1_t2.mp3",
                "title": "First Disc Second Song",
                "artist": "J. Cole",
                "album": "2014 FHD",
                "album_artist": "J. Cole",
                "track_number": 2,
                "disc_number": 1,
                "is_video": False,
            },
        ]
        self.panel.add_library_records(records)

        album_item = self.panel.list_widget.item(0)
        album = album_item.data(self.panel.ALBUM_ROLE)
        self.assertEqual(
            AlbumDelegate.format_album_details(album),
            "J. Cole · 3 songs · 2 discs",
        )

        # Playback order treats all disks as a single continuous album
        self.assertEqual(
            [os.path.basename(p) for p in self.panel.get_playable_paths()],
            ["d1_t1.mp3", "d1_t2.mp3", "d2_t1.mp3"],
        )

        self.panel._expand_album(album_item)
        rows = [
            (
                self.panel.list_widget.item(i).data(self.panel.TYPE_ROLE),
                self.panel.list_widget.item(i).text(),
                self.panel.list_widget.item(i).isHidden(),
            )
            for i in range(1, self.panel.list_widget.count())
        ]
        self.assertEqual(
            rows,
            [
                ("disc", "Disk 1", False),
                ("song", "01  First Disc Song", False),
                ("song", "02  First Disc Second Song", False),
                ("disc", "Disk 2", False),
                ("song", "01  Second Disc Song", False),
            ],
        )

        # Minimize Disk 1 -> hides Disk 1 songs, keeps Disk 1 header & Disk 2 visible
        disk1_item = self.panel.list_widget.item(1)
        self.panel._toggle_disc(disk1_item)
        self.assertFalse(self.panel.list_widget.item(1).isHidden())
        self.assertTrue(self.panel.list_widget.item(2).isHidden())
        self.assertTrue(self.panel.list_widget.item(3).isHidden())
        self.assertFalse(self.panel.list_widget.item(4).isHidden())
        self.assertFalse(self.panel.list_widget.item(5).isHidden())

        # Playback order still considers all disks as one album even when minimized
        self.assertEqual(
            [os.path.basename(p) for p in self.panel.get_playable_paths()],
            ["d1_t1.mp3", "d1_t2.mp3", "d2_t1.mp3"],
        )

        # Playing a song on a minimized disk automatically reveals it
        self.panel.set_playing_path(r"C:\music\jcole\d1_t2.mp3")
        self.assertFalse(self.panel.list_widget.item(2).isHidden())
        self.assertFalse(self.panel.list_widget.item(3).isHidden())

    def test_finish_media_load_for_scanned_track_without_lyrics_does_not_crash(self):
        import struct
        import tempfile
        import wave
        from unittest.mock import patch

        with patch.object(PlaylistPanel, "start_library_scan"):
            window = MainWindow()
        try:
            with tempfile.TemporaryDirectory() as directory:
                path = os.path.join(directory, "scanned_song.wav")
                with wave.open(path, "wb") as wf:
                    wf.setnchannels(2)
                    wf.setsampwidth(2)
                    wf.setframerate(44100)
                    wf.writeframes(struct.pack("<hh", 0, 0) * 1024)

                window.playlist_panel.add_library_records(
                    [
                        {
                            "path": path,
                            "title": "Scanned Song",
                            "artist": "Test Artist",
                            "album": "Test Album",
                            "album_artist": "Test Artist",
                            "track_number": 1,
                            "disc_number": 1,
                            "is_video": False,
                        }
                    ],
                    notify=False,
                )
                window._current_media_path = path
                window._audio_loaded = True
                window.audio.duration = 1.0
                with patch.object(window, "_start_lyrics_autofetch") as autofetch:
                    window._finish_media_load(path, autoplay=True)
                autofetch.assert_called_once_with(path, "", "scanned_song")
        finally:
            window.close()

    def test_repeat_one_mode_uses_the_repeat_one_icon(self):
        class FakeButton:
            def setIcon(self, icon):
                self.icon = icon

            def setToolTip(self, text):
                self.tooltip = text

        fake = SimpleNamespace(
            repeat_mode=0,
            header=SimpleNamespace(repeat_btn=FakeButton()),
        )
        fake._update_repeat_button = (
            lambda: MainWindow._update_repeat_button(fake)
        )
        fake._update_repeat_style = lambda: None

        MainWindow.toggle_repeat(fake)
        repeat_one_icon = fake.header.repeat_btn.icon
        self.assertEqual(fake.repeat_mode, 1)
        self.assertEqual(fake.header.repeat_btn.tooltip, "Repeat: One")
        self.assertFalse(repeat_one_icon.isNull())

        MainWindow.toggle_repeat(fake)
        repeat_all_icon = fake.header.repeat_btn.icon
        self.assertEqual(fake.repeat_mode, 2)
        self.assertNotEqual(
            repeat_one_icon.cacheKey(),
            repeat_all_icon.cacheKey(),
        )

    def test_pending_playing_path_reveals_song_tab_after_library_scan(self):
        self.panel.add_library_records(
            [{"path": r"C:\videos\clip.mp4", "title": "Clip", "is_video": True}],
            select_tab=True,
        )
        self.assertEqual(self.panel.tabs.currentIndex(), 1)  # Videos

        target_song = r"C:\music\Album\01_track.mp3"
        found = self.panel.set_playing_path(target_song)
        self.assertFalse(found)

        self.panel._on_library_scan_completed(
            [
                {
                    "path": target_song,
                    "title": "Track One",
                    "artist": "Artist",
                    "album": "Album",
                    "album_artist": "Artist",
                    "track_number": 1,
                    "disc_number": 1,
                    "is_video": False,
                }
            ],
            0,
        )

        self.assertEqual(self.panel.tabs.currentIndex(), 0)  # Albums
        current = self.panel.list_widget.currentItem()
        self.assertIsNotNone(current)
        self.assertEqual(current.data(self.panel.PATH_ROLE), target_song)

    def test_restore_session_opens_last_playing_song_not_videos(self):
        import struct
        import tempfile
        import wave
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            video_path = os.path.join(directory, "sample.mp4")
            song_path = os.path.join(directory, "last_song.wav")
            with open(video_path, "wb") as handle:
                handle.write(b"")
            with wave.open(song_path, "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(struct.pack("<hh", 0, 0) * 512)

            fake_settings = {
                "playlist/paths": [video_path],
                "playlist/current_path": song_path,
                "ui/dark_mode": False,
            }

            class FakeSettings:
                def contains(self, key):
                    return key in fake_settings

                def value(self, key, default=None, type=None):
                    val = fake_settings.get(key, default)
                    if type is not None and val is not None:
                        return type(val)
                    return val

                def setValue(self, key, val):
                    fake_settings[key] = val

            with (
                patch.object(PlaylistPanel, "start_library_scan"),
                patch("ui.main_window.QSettings", return_value=FakeSettings()),
                patch.object(MainWindow, "load_audio") as mock_load,
            ):
                window = MainWindow()
                try:
                    self.assertNotEqual(
                        window.playlist_panel.tabs.currentIndex(), 1
                    )
                    mock_load.assert_called_once_with(song_path, autoplay=False)
                finally:
                    window.close()

    def test_restore_session_resumes_exact_saved_position(self):
        import struct
        import tempfile
        import wave
        from unittest.mock import patch

        import numpy as np

        with tempfile.TemporaryDirectory() as directory:
            song_path = os.path.join(directory, "resume_song.wav")
            # 10-second stereo WAV at 44100 Hz
            with wave.open(song_path, "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(struct.pack("<hh", 0, 0) * (44100 * 1))

            saved_pos = 4.25
            fake_settings = {
                "playlist/paths": [song_path],
                "playlist/current_path": song_path,
                "playback/position": saved_pos,
                "ui/dark_mode": False,
            }

            class FakeSettings:
                def contains(self, key):
                    return key in fake_settings

                def value(self, key, default=None, type=None):
                    val = fake_settings.get(key, default)
                    if type is not None and val is not None:
                        return type(val)
                    return val

                def setValue(self, key, val):
                    fake_settings[key] = val

            decoded = (np.zeros((44100 * 10, 2), dtype=np.float32), 44100, 2)

            def fake_load_decoded(path, data):
                window.audio.file_path = path
                window.audio.duration = 10.0
                window.audio._samples = data[0]
                window.audio._samplerate = 44100
                window.audio._channels = 2
                window.audio._frame_pos = 0
                window.audio.started = False
                window.audio.is_playing = False
                return True

            with (
                patch.object(PlaylistPanel, "start_library_scan"),
                patch("ui.main_window.QSettings", return_value=FakeSettings()),
                patch.object(MainWindow, "_start_lyrics_autofetch"),
                patch("ui.main_window.AudioDecodeWorker"),
            ):
                window = MainWindow()
                try:
                    # Pending restore position must survive load_audio()
                    self.assertEqual(
                        window._pending_restore_position,
                        (os.path.abspath(song_path), saved_pos),
                    )
                    # Closing before decode finishes must not overwrite position with 0.0
                    self.assertAlmostEqual(
                        window._get_savable_playback_position(), saved_pos
                    )

                    # Simulate worker completing decode
                    with patch.object(
                        window.audio, "load_decoded", side_effect=fake_load_decoded
                    ):
                        window._on_audio_decoded(
                            window._audio_load_generation,
                            os.path.abspath(song_path),
                            decoded,
                            "",
                        )

                    self.assertIsNone(window._pending_restore_position)
                    self.assertAlmostEqual(window.seek_pending, saved_pos)
                    self.assertEqual(window.dashboard.current_time.text(), "00:04")
                    self.assertEqual(window.dashboard.progress_slider.value(), 425)
                    self.assertEqual(
                        window.audio._frame_pos, int(saved_pos * 44100)
                    )

                    # Pressing play must seek to the exact saved position
                    with patch.object(window.audio, "seek") as mock_seek:
                        window.toggle_playback()
                        mock_seek.assert_called_once_with(saved_pos)
                    self.assertIsNone(window.seek_pending)
                finally:
                    window.close()

    def test_light_mode_playing_song_is_black_and_bold(self):
        from unittest.mock import patch

        light_theme = get_theme("Light")
        self.owner.dark_mode = False
        self.panel.apply_theme(light_theme)

        song_path = r"C:\music\single_track.mp3"
        self.panel.add_library_records(
            [
                {
                    "path": song_path,
                    "title": "Single Track",
                    "artist": "Artist",
                    "album": "",
                    "album_artist": "",
                    "track_number": 0,
                    "disc_number": 0,
                    "is_video": False,
                }
            ],
            notify=False,
        )
        self.panel.set_playing_path(song_path)

        item = self.panel.singles_list.item(0)
        index = self.panel.singles_list.indexFromItem(item)
        option = QStyleOptionViewItem()
        option.rect = self.panel.singles_list.visualItemRect(item)
        option.state |= QStyle.StateFlag.State_Selected
        option.palette.setColor(
            QPalette.ColorRole.HighlightedText, QColor("#ffffff")
        )

        image = QImage(300, 80, QImage.Format.Format_ARGB32)
        painter = QPainter(image)
        captured_pens = []
        captured_fonts = []
        orig_set_pen = painter.setPen
        orig_set_font = painter.setFont

        def spy_set_pen(pen):
            captured_pens.append(
                pen.color().name() if hasattr(pen, "color") else QColor(pen).name()
            )
            return orig_set_pen(pen)

        def spy_set_font(font):
            captured_fonts.append(font.bold())
            return orig_set_font(font)

        try:
            with (
                patch.object(painter, "setPen", side_effect=spy_set_pen),
                patch.object(painter, "setFont", side_effect=spy_set_font),
            ):
                delegate = self.panel.singles_list.itemDelegate()
                delegate.paint(painter, option, index)
        finally:
            painter.end()

        self.assertIn("#000000", captured_pens)
        self.assertNotIn("#ffffff", captured_pens)
        self.assertIn(True, captured_fonts)

        album_song = r"C:\music\album\01.mp3"
        self.panel.add_library_records(
            [
                {
                    "path": album_song,
                    "title": "Album Song",
                    "artist": "Artist",
                    "album": "Album",
                    "album_artist": "Artist",
                    "track_number": 1,
                    "disc_number": 1,
                    "is_video": False,
                }
            ],
            notify=False,
        )
        self.panel.set_playing_path(album_song)
        album_song_item = self.panel.list_widget.item(1)
        album_index = self.panel.list_widget.indexFromItem(album_song_item)
        album_opt = QStyleOptionViewItem()
        album_opt.rect = self.panel.list_widget.visualItemRect(album_song_item)
        album_opt.state |= QStyle.StateFlag.State_Selected
        album_opt.palette.setColor(
            QPalette.ColorRole.HighlightedText, QColor("#ffffff")
        )

        image2 = QImage(300, 50, QImage.Format.Format_ARGB32)
        painter2 = QPainter(image2)
        try:
            with patch.object(
                AlbumDelegate.__bases__[0], "paint"
            ) as base_paint:
                self.panel.list_widget.itemDelegate().paint(
                    painter2, album_opt, album_index
                )
            passed_opt = base_paint.call_args[0][1]
            self.assertTrue(passed_opt.font.bold())
            self.assertEqual(
                passed_opt.palette.color(QPalette.ColorRole.Text).name(),
                "#000000",
            )
            self.assertEqual(
                passed_opt.palette.color(QPalette.ColorRole.HighlightedText).name(),
                "#000000",
            )
        finally:
            painter2.end()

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

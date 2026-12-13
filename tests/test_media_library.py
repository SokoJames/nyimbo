import os
import tempfile
import unittest

from core.media_library import group_media_records, scan_media_roots


class MediaLibraryTests(unittest.TestCase):
    def test_scanner_finds_media_and_skips_protected_folders(self):
        with tempfile.TemporaryDirectory() as root:
            music_dir = os.path.join(root, "Music")
            windows_dir = os.path.join(root, "Windows")
            os.makedirs(music_dir)
            os.makedirs(windows_dir)

            audio_path = os.path.join(music_dir, "track.mp3")
            video_path = os.path.join(music_dir, "video.mp4")
            skipped_path = os.path.join(windows_dir, "system-song.mp3")
            for path in (audio_path, video_path, skipped_path):
                with open(path, "wb") as media_file:
                    media_file.write(b"")

            records, _ = scan_media_roots([root])

        found_paths = {record["path"] for record in records}
        self.assertIn(os.path.abspath(audio_path), found_paths)
        self.assertIn(os.path.abspath(video_path), found_paths)
        self.assertNotIn(os.path.abspath(skipped_path), found_paths)

    def test_album_grouping_uses_album_artist_and_track_order(self):
        records = [
            {
                "path": "second.mp3",
                "title": "Second",
                "artist": "Artist",
                "album": "Album",
                "album_artist": "Artist",
                "track_number": 2,
                "disc_number": 1,
                "is_video": False,
            },
            {
                "path": "first.mp3",
                "title": "First",
                "artist": "Artist",
                "album": "Album",
                "album_artist": "Artist",
                "track_number": 1,
                "disc_number": 1,
                "is_video": False,
            },
            {
                "path": "single.mp3",
                "title": "Single",
                "artist": "Artist",
                "album": "",
                "album_artist": "",
                "is_video": False,
            },
            {
                "path": "video.mp4",
                "title": "Video",
                "is_video": True,
            },
        ]

        albums, singles, videos = group_media_records(records)

        self.assertEqual(len(albums), 1)
        self.assertEqual(albums[0]["artist"], "Artist")
        self.assertEqual(
            [record["title"] for record in albums[0]["songs"]],
            ["First", "Second"],
        )
        self.assertEqual([record["title"] for record in singles], ["Single"])
        self.assertEqual([record["title"] for record in videos], ["Video"])


if __name__ == "__main__":
    unittest.main()

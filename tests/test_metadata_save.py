import io
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import imageio_ffmpeg
import miniaudio
import numpy as np
import soundfile as sf
from mutagen.flac import FLAC
from mutagen.id3 import ID3, TPE1, TPE2, USLT
from mutagen.mp3 import MP3
from PIL import Image
from PyQt6.QtWidgets import QApplication, QMessageBox

from core.media_library import read_media_record
from ui.main_window import MainWindow
from ui.playlist_panel import PlaylistPanel


def _make_cover_png(color=(180, 90, 40)):
    buf = io.BytesIO()
    Image.new("RGB", (128, 128), color).save(buf, format="PNG")
    return buf.getvalue()


def _create_sine_wav(path, duration=0.8, sr=44100):
    t = np.arange(int(sr * duration), dtype=np.float32) / sr
    wave = 0.25 * np.sin(2.0 * np.pi * 440.0 * t)
    sf.write(path, np.column_stack((wave, wave)), sr, subtype="PCM_16")


def _create_sine_mp3(path, duration=0.8, sr=44100):
    wav_tmp = path + ".src.wav"
    _create_sine_wav(wav_tmp, duration=duration, sr=sr)
    try:
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        res = subprocess.run(
            [ffmpeg, "-y", "-i", wav_tmp, "-b:a", "128k", path],
            capture_output=True,
            check=True,
        )
        assert res.returncode == 0
    finally:
        if os.path.exists(wav_tmp):
            os.remove(wav_tmp)


class MetadataSaveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_window(self):
        with patch.object(PlaylistPanel, "start_library_scan"):
            return MainWindow()

    def test_mp3_metadata_save_persists_preserves_lyrics_and_audio_integrity(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mp3_path = os.path.join(tmpdir, "track.mp3")
            _create_sine_mp3(mp3_path)

            # Seed old artist + album artist + embedded lyrics
            initial = MP3(mp3_path, ID3=ID3)
            if initial.tags is None:
                initial.add_tags()
            initial.tags.add(TPE1(encoding=3, text="Old Artist"))
            initial.tags.add(TPE2(encoding=3, text="Old Artist"))
            initial.tags.add(USLT(encoding=3, lang="eng", desc="", text="Keep these lyrics"))
            initial.save(v2_version=3)

            before_info = miniaudio.get_file_info(mp3_path)
            cover_png = _make_cover_png((200, 40, 40))

            win = self._make_window()
            try:
                win.playlist_panel.add_item(mp3_path, select_tab=False)
                win._current_media_path = mp3_path
                win._is_video_mode = False
                self.assertTrue(win._load_metadata_into_form())

                d = win.dashboard
                d.meta_title.setText("New Title")
                d.meta_artist.setText("New Artist")
                d.meta_album.setText("New Album")
                d.meta_track.setText("3")
                d.meta_genre.setCurrentText("Afrobeat")
                d.meta_comment.setPlainText("Studio master")
                d.set_metadata_artists("secondary", ["Co-Artist"])
                d.set_metadata_artists("featured", ["Feat Star"])
                d.set_metadata_credits("producer", ["Beat Maker"])
                win._set_metadata_year("2026")
                win.new_cover_data = cover_png

                with patch.object(QMessageBox, "information"):
                    win.save_metadata()

                # 1. Verify audio stream is NOT corrupted and still decodable
                after_info = miniaudio.get_file_info(mp3_path)
                self.assertEqual(after_info.sample_rate, before_info.sample_rate)
                self.assertGreater(after_info.num_frames, 0)
                decoded = miniaudio.decode_file(mp3_path)
                self.assertGreater(len(decoded.samples), 0)

                # 2. Verify all tags persisted cleanly on disk (including TPE2 & USLT)
                reloaded = MP3(mp3_path, ID3=ID3)
                self.assertEqual(str(reloaded.tags["TIT2"]), "New Title")
                self.assertEqual(str(reloaded.tags["TPE1"]), "New Artist")
                self.assertEqual(str(reloaded.tags["TPE2"]), "New Artist")
                self.assertEqual(str(reloaded.tags["TALB"]), "New Album")
                self.assertEqual(str(reloaded.tags["TDRC"]), "2026")
                self.assertEqual(str(reloaded.tags["TCON"]), "Afrobeat")
                self.assertEqual(str(reloaded.tags["TRCK"]), "3")
                self.assertEqual(reloaded.tags.getall("USLT")[0].text, "Keep these lyrics")
                self.assertEqual(reloaded.tags.getall("APIC")[0].data, cover_png)

                # 3. Verify media_library reads the exact new metadata
                record = read_media_record(mp3_path)
                self.assertEqual(record["title"], "New Title")
                self.assertEqual(record["artist"], "New Artist")
                self.assertEqual(record["album"], "New Album")
                self.assertEqual(record["album_artist"], "New Artist")
                self.assertEqual(record["track_number"], 3)

                # 4. Verify UI & form reload match saved metadata
                self.assertEqual(win.dashboard.title_label.text(), "New Title")
                self.assertIn("New Artist", win.dashboard.artist_label.text())
                self.assertTrue(win._load_metadata_into_form())
                self.assertEqual(d.meta_title.text(), "New Title")
                self.assertEqual(d.meta_artist.text(), "New Artist")
                self.assertEqual(d.meta_album.text(), "New Album")
                self.assertEqual(d.get_metadata_artists("featured"), ["Feat Star"])
                self.assertEqual(d.get_metadata_credits("producer"), ["Beat Maker"])
            finally:
                win.close()

    def test_wav_and_flac_metadata_save_without_corruption(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = os.path.join(tmpdir, "sample.wav")
            flac_path = os.path.join(tmpdir, "sample.flac")
            _create_sine_wav(wav_path)
            data, sr = sf.read(wav_path, dtype="float32")
            sf.write(flac_path, data, sr, format="FLAC")

            win = self._make_window()
            try:
                for path, title in ((wav_path, "Wave Song"), (flac_path, "Flac Song")):
                    win._current_media_path = path
                    win._is_video_mode = False
                    self.assertTrue(win._load_metadata_into_form())
                    win.dashboard.meta_title.setText(title)
                    win.dashboard.meta_artist.setText("Clean Artist")
                    win.dashboard.meta_album.setText("Clean Album")
                    with patch.object(QMessageBox, "information"):
                        win.save_metadata()

                    decoded = miniaudio.decode_file(path)
                    self.assertGreater(len(decoded.samples), 0)
                    rec = read_media_record(path)
                    self.assertEqual(rec["title"], title)
                    self.assertEqual(rec["artist"], "Clean Artist")
                    self.assertEqual(rec["album"], "Clean Album")
            finally:
                win.close()

    def test_failed_verification_leaves_original_song_untouched(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mp3_path = os.path.join(tmpdir, "safe.mp3")
            _create_sine_mp3(mp3_path)
            with open(mp3_path, "rb") as handle:
                original_bytes = handle.read()

            win = self._make_window()
            try:
                win._current_media_path = mp3_path
                win._is_video_mode = False
                win._load_metadata_into_form()
                win.dashboard.meta_title.setText("Should Not Corrupt")
                with (
                    patch.object(
                        MainWindow,
                        "_verify_audio_file_integrity",
                        side_effect=IOError("simulated verification failure"),
                    ),
                    patch.object(QMessageBox, "critical") as err_box,
                ):
                    win.save_metadata()
                err_box.assert_called_once()
            finally:
                win.close()

            with open(mp3_path, "rb") as handle:
                after_bytes = handle.read()
            self.assertEqual(after_bytes, original_bytes)
            self.assertEqual(os.listdir(tmpdir), ["safe.mp3"])


if __name__ == "__main__":
    unittest.main()

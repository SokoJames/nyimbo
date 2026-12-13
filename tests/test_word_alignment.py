import unittest
import json
import io
import sys
import subprocess
import types
from unittest.mock import patch

from core.lyrics_engine import LyricsEngine
from core.sync_engine import SyncEngine


class WordAlignmentTests(unittest.TestCase):
    def setUp(self):
        self.sync_engine = SyncEngine()

    def test_alignment_skips_extra_speech_and_writes_word_timestamps(self):
        source = "[00:00.00]Hello, bright world\nwe are here"
        spoken_words = [
            {"text": "yeah", "start": 300, "end": 500},
            {"text": "hello", "start": 1000, "end": 1300},
            {"text": "bright", "start": 1400, "end": 1700},
            {"text": "world", "start": 1800, "end": 2100},
            {"text": "we", "start": 3000, "end": 3150},
            {"text": "are", "start": 3200, "end": 3400},
            {"text": "here", "start": 3500, "end": 3800},
        ]

        aligned = self.sync_engine._build_aligned_lrc(
            self.sync_engine._parse_lyrics(source),
            spoken_words,
        )

        self.assertIn(
            "<00:01.00>Hello, <00:01.40>bright <00:01.80>world",
            aligned,
        )
        lyrics_engine = LyricsEngine()
        self.assertTrue(lyrics_engine.load_from_string(aligned))
        self.assertEqual(lyrics_engine.lyrics[0][1], "Hello, bright world")
        self.assertEqual(lyrics_engine.get_current_word_index(1399, 0), 0)
        self.assertEqual(lyrics_engine.get_current_word_index(1400, 0), 1)

    def test_unmatched_words_remain_unmarked(self):
        source = "hello moon"
        spoken_words = [{"text": "hello", "start": 500, "end": 900}]

        aligned = self.sync_engine._build_aligned_lrc(
            self.sync_engine._parse_lyrics(source),
            spoken_words,
        )

        self.assertIn("hello moon", aligned)
        self.assertIn("<00:00.50>hello", aligned)
        self.assertNotIn("<00:00.50>moon", aligned)

    def test_alignment_tolerates_minor_recognition_variants(self):
        source = "hello bright worlds"
        spoken_words = [
            {"text": "hello", "start": 500, "end": 900},
            {"text": "brght", "start": 1000, "end": 1300},
            {"text": "worlds", "start": 1400, "end": 1800},
        ]

        aligned = self.sync_engine._build_aligned_lrc(
            self.sync_engine._parse_lyrics(source),
            spoken_words,
        )

        self.assertIn("<00:01.00>bright", aligned)

    def test_alignment_never_matches_lyrics_out_of_order(self):
        source = "hello bright world"
        spoken_words = [
            {"text": "world", "start": 500, "end": 900},
            {"text": "hello", "start": 1000, "end": 1300},
            {"text": "bright", "start": 1400, "end": 1700},
        ]

        aligned = self.sync_engine._build_aligned_lrc(
            self.sync_engine._parse_lyrics(source),
            spoken_words,
        )

        self.assertIn("<00:01.00>hello", aligned)
        self.assertIn("<00:01.40>bright", aligned)
        self.assertNotIn("<00:00.50>world", aligned)

    def test_low_confidence_beat_like_recognition_is_not_aligned(self):
        source = "hello bright world"
        spoken_words = [
            {"text": "hello", "start": 500, "end": 900, "confidence": 0.42},
            {"text": "bright", "start": 1000, "end": 1300, "confidence": 0.51},
            {"text": "world", "start": 1400, "end": 1800, "confidence": 0.39},
        ]

        aligned = self.sync_engine._build_aligned_lrc(
            self.sync_engine._parse_lyrics(source),
            spoken_words,
        )

        self.assertEqual(aligned, "")

    def test_recognizer_confidence_is_preserved(self):
        words = []
        SyncEngine._append_recognized_words(
            words,
            json.dumps(
                {
                    "result": [
                        {
                            "word": "hello",
                            "start": 0.2,
                            "end": 0.6,
                            "conf": 0.91,
                        }
                    ]
                }
            ),
        )

        self.assertEqual(words[0]["confidence"], 0.91)

    def test_ffmpeg_alignment_process_does_not_open_a_console(self):
        class FakeRecognizer:
            def __init__(self, _model, _sample_rate):
                pass

            def SetWords(self, _enabled):
                pass

            def AcceptWaveform(self, _chunk):
                return False

            def Result(self):
                return '{"result":[]}'

            def FinalResult(self):
                return '{"result":[]}'

        process = types.SimpleNamespace(
            stdout=io.BytesIO(),
            stderr=io.BytesIO(),
            wait=lambda: 0,
        )
        fake_vosk = types.SimpleNamespace(KaldiRecognizer=FakeRecognizer)
        fake_ffmpeg = types.SimpleNamespace(
            get_ffmpeg_exe=lambda: "ffmpeg.exe"
        )
        no_console = 0x08000000

        with patch.dict(
            sys.modules,
            {"vosk": fake_vosk, "imageio_ffmpeg": fake_ffmpeg},
        ):
            with patch(
                "core.sync_engine.subprocess.Popen",
                return_value=process,
            ) as popen:
                with patch.object(
                    subprocess,
                    "CREATE_NO_WINDOW",
                    no_console,
                    create=True,
                ):
                    self.sync_engine._transcribe_media(
                        "track.mp3", object()
                    )

        self.assertEqual(popen.call_args.kwargs["creationflags"], no_console)

if __name__ == "__main__":
    unittest.main()

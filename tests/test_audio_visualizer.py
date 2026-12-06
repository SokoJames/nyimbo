import unittest

import numpy as np

from core.audio_visualizer import analyze_audio_chunk, SPECTRUM_BAR_COUNT


class AudioVisualizerTests(unittest.TestCase):
    def test_spectrum_and_beat_levels_respond_to_bass_audio(self):
        sample_rate = 48000
        times = np.arange(2048, dtype=np.float32) / sample_rate
        bass = 0.8 * np.sin(2 * np.pi * 90 * times)

        levels, beat_level, envelope = analyze_audio_chunk(
            np.column_stack((bass, bass)),
            sample_rate,
        )

        self.assertEqual(len(levels), SPECTRUM_BAR_COUNT)
        self.assertGreater(float(np.max(levels)), 0.5)
        self.assertGreater(beat_level, 0)
        self.assertGreater(envelope, 0)

    def test_silence_returns_zero_visualizer_levels(self):
        levels, beat_level, envelope = analyze_audio_chunk(
            np.zeros((2048, 2), dtype=np.float32),
            48000,
        )

        self.assertTrue(np.all(levels == 0))
        self.assertEqual(beat_level, 0)
        self.assertEqual(envelope, 0)


if __name__ == "__main__":
    unittest.main()

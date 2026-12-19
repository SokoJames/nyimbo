import os
import tempfile
import unittest
import wave
from unittest.mock import patch

import numpy as np

from core.audio_engine import AudioDecodeWorker, AudioEngine
from core.equalizer import Equalizer


class AudioDecodeTests(unittest.TestCase):
    def test_audio_decode_worker_emits_decoded_media_off_ui_path(self):
        worker = AudioDecodeWorker(7, "track.wav")
        results = []
        worker.signals.completed.connect(
            lambda *result: results.append(result)
        )
        decoded = (np.zeros((4, 2), dtype=np.float32), 44100, 2)

        with patch.object(AudioEngine, "decode_file", return_value=decoded):
            worker.run()

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0][:2], (7, "track.wav"))
        self.assertIs(results[0][2], decoded)
        self.assertEqual(results[0][3], "")

    def test_decode_file_returns_float_samples_and_audio_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "tone.wav")
            samples = np.array([0, 1000, -1000, 0], dtype="<i2")
            with wave.open(path, "wb") as file:
                file.setnchannels(1)
                file.setsampwidth(2)
                file.setframerate(8000)
                file.writeframes(samples.tobytes())

            decoded, sample_rate, channels = AudioEngine.decode_file(path)

        self.assertEqual(sample_rate, 44100)
        self.assertEqual(channels, 2)
        self.assertEqual(decoded.shape[1], 2)
        self.assertTrue(np.isfinite(decoded).all())

    def test_equalizer_flat_bypass_is_zero_copy_and_non_flat_filters(self):
        eq = Equalizer()
        eq.design(44100, 2)
        block = np.ones((256, 2), dtype=np.float32) * 0.25

        out_flat = eq.process(block)
        self.assertIs(out_flat, block)

        eq.set_gain(2, 6.0)
        out_boosted = eq.process(block)
        self.assertEqual(out_boosted.shape, block.shape)
        self.assertEqual(out_boosted.dtype, np.float32)
        self.assertFalse(np.allclose(out_boosted, block))

        eq.load_preset("Flat")
        self.assertIs(eq.process(block), block)

    def test_audio_callback_writes_clipped_in_place_output(self):
        engine = AudioEngine()
        samples = np.full((128, 2), 0.75, dtype=np.float32)
        engine._samples = samples
        engine._samplerate = 44100
        engine._channels = 2
        engine.is_playing = True
        engine.volume = 2.0
        outdata = np.zeros((64, 2), dtype=np.float32)

        engine._callback(outdata, 64, None, None)

        self.assertTrue(np.allclose(outdata, 1.0))
        self.assertEqual(engine._frame_pos, 64)


if __name__ == "__main__":
    unittest.main()

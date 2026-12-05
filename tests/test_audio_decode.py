import os
import tempfile
import unittest
import wave
from unittest.mock import patch

import numpy as np

from core.audio_engine import AudioDecodeWorker, AudioEngine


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


if __name__ == "__main__":
    unittest.main()

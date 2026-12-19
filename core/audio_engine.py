"""Audio playback engine.

Decodes the whole track to PCM once (via miniaudio - pure-pip, no ffmpeg
required, handles mp3/flac/wav/ogg/m4a) and streams it out through
sounddevice. Streaming from an in-memory numpy array (rather than pygame's
file-backed mixer) means nothing keeps an OS file handle open on the track
while it plays, and it gives us access to raw samples so the Equalizer can
filter them in real time before they reach the speakers.
"""
import threading
import numpy as np
import sounddevice as sd
import miniaudio
from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from core.audio_visualizer import analyze_audio_chunk, SPECTRUM_BAR_COUNT
from core.equalizer import Equalizer


class AudioDecodeSignals(QObject):
    completed = pyqtSignal(int, str, object, str)


class AudioDecodeWorker(QRunnable):
    def __init__(self, request_id, file_path):
        super().__init__()
        self.request_id = request_id
        self.file_path = file_path
        self.signals = AudioDecodeSignals()

    def run(self):
        try:
            decoded = AudioEngine.decode_file(self.file_path)
        except Exception as exc:
            self.signals.completed.emit(
                self.request_id, self.file_path, None, str(exc)
            )
            return
        self.signals.completed.emit(
            self.request_id, self.file_path, decoded, ""
        )


class AudioEngine:
    def __init__(self):
        self.file_path = None
        self.duration = 0.0
        self.is_playing = False   # app-level intent: True from play()/resume() until pause()/stop()
        self.started = False      # True once play() has run for the currently loaded file
        self.volume = 0.8
        self.equalizer = Equalizer()

        self._samples = None      # float32 np.ndarray, shape (frames, channels)
        self._samplerate = 44100
        self._channels = 2
        self._frame_pos = 0
        self._busy = False        # True while the callback is actively producing audio (see is_busy())
        self._lock = threading.Lock()
        self._stream = None
        self._visualizer_envelope = 0.0
        # Measured from inside the audio callback itself (see _callback) -
        # the real gap, in seconds, between a sample being queued and it
        # actually reaching the speaker. This is far more reliable than the
        # stream's static declared `.latency`, which on several backends
        # (Windows/WASAPI, Bluetooth) just reflects the requested buffer
        # size rather than the true end-to-end delay.
        self._measured_latency = 0.0

    # -- loading -------------------------------------------------------

    @staticmethod
    def decode_file(file_path):
        decoded = miniaudio.decode_file(
            file_path,
            output_format=miniaudio.SampleFormat.FLOAT32,
            nchannels=2,
        )
        samples = np.frombuffer(decoded.samples, dtype=np.float32)
        channels = decoded.nchannels or 2
        samples = samples.reshape(-1, channels).copy()
        return samples, decoded.sample_rate, channels

    def load(self, file_path: str) -> bool:
        try:
            decoded = self.decode_file(file_path)
        except Exception as e:
            print(f"Error loading audio file '{file_path}': {e}")
            return False
        return self.load_decoded(file_path, decoded)

    def load_decoded(self, file_path, decoded):
        samples, samplerate, channels = decoded
        self._teardown_stream()
        try:
            new_stream = sd.OutputStream(
                samplerate=samplerate,
                channels=channels,
                dtype='float32',
                blocksize=2048,
                latency=0.06,
                callback=self._callback,
            )
            new_stream.start()
        except Exception as e:
            print(f"Error loading audio file '{file_path}': {e}")
            return False

        with self._lock:
            self._samples = samples
            self._samplerate = samplerate
            self._channels = channels
            self._frame_pos = 0
            self._busy = False
            self._visualizer_envelope = 0.0
            # Seed with the stream's declared latency so get_position() has
            # a reasonable value before the first callback has run and
            # measured the real one.
            try:
                self._measured_latency = float(new_stream.latency or 0.0)
            except Exception:
                self._measured_latency = 0.0
        self._stream = new_stream

        self.duration = len(samples) / samplerate if samplerate else 0.0
        self.equalizer.design(samplerate, channels)
        self.file_path = file_path
        self.started = False
        self.is_playing = False
        return True

    def _open_stream(self):
        self._stream = sd.OutputStream(
            samplerate=self._samplerate,
            channels=self._channels,
            dtype='float32',
            blocksize=2048,
            latency=0.06,
            callback=self._callback,
        )
        self._stream.start()

    def _teardown_stream(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def _callback(self, outdata, frames, time_info, status):
        with self._lock:
            if not self.is_playing or self._samples is None:
                outdata.fill(0)
                return

            start = self._frame_pos
            end = start + frames
            chunk = self._samples[start:end]

            if len(chunk) < frames:
                pad = np.zeros((frames - len(chunk), self._channels), dtype=np.float32)
                chunk = np.concatenate([chunk, pad], axis=0) if len(chunk) else pad
                self._frame_pos = len(self._samples)
                self._busy = False
            else:
                self._frame_pos = end

            # PortAudio's own timing info: outputBufferDacTime is when this
            # buffer's first sample will actually hit the speaker;
            # currentTime is "now" in that same clock domain. Their
            # difference is the true, live output delay - measured fresh on
            # every callback (roughly every ~20ms), so it tracks reality
            # even when the OS/driver's actual buffering doesn't match
            # whatever was nominally requested when the stream was opened.
            try:
                measured = time_info.outputBufferDacTime - time_info.currentTime
                # Some backends report currentTime/outputBufferDacTime as
                # equal or unset (both 0), which would look like "zero
                # latency" and wipe out a perfectly good prior measurement.
                # Only trust a measurement that's clearly a real, positive
                # reading.
                if measured > 0.0005:
                    self._measured_latency = measured
            except Exception:
                pass

        try:
            processed = self.equalizer.process(chunk)
        except Exception:
            processed = chunk

        np.multiply(processed, self.volume, out=outdata)
        np.clip(outdata, -1.0, 1.0, out=outdata)

    # -- transport -------------------------------------------------------

    def play(self):
        if not self.file_path:
            return
        with self._lock:
            if self._samples is not None and self._frame_pos >= len(self._samples):
                self._frame_pos = 0
                self.equalizer.reset_state()
            self._busy = True
        self.is_playing = True
        self.started = True

    def pause(self):
        if self.is_playing:
            self.is_playing = False
            with self._lock:
                self._visualizer_envelope = 0.0

    def resume(self):
        if not self.is_playing and self.file_path and self.started:
            with self._lock:
                self._busy = self._frame_pos < len(self._samples) if self._samples is not None else False
            self.is_playing = True

    def stop(self):
        with self._lock:
            self._frame_pos = 0
            self._busy = False
            self._visualizer_envelope = 0.0
        self.is_playing = False
        self.equalizer.reset_state()

    def seek(self, position: float):
        if self._samples is None:
            return
        position = max(0.0, min(position, self.duration))
        with self._lock:
            self._frame_pos = int(position * self._samplerate)
            self._busy = True
            self._visualizer_envelope = 0.0
        self.equalizer.reset_state()
        self.is_playing = True
        self.started = True

    def get_visualizer_data(self):
        with self._lock:
            if not self.is_playing or self._samples is None:
                self._visualizer_envelope = 0.0
                return (
                    np.zeros(SPECTRUM_BAR_COUNT, dtype=np.float32),
                    0.0,
                )
            end = self._frame_pos
            samplerate = self._samplerate
            window_frames = max(512, int(samplerate * 0.046))
            samples = self._samples[max(0, end - window_frames):end]
            previous = self._visualizer_envelope

        if not len(samples):
            return np.zeros(SPECTRUM_BAR_COUNT, dtype=np.float32), 0.0

        levels, beat_level, envelope = analyze_audio_chunk(
            samples,
            samplerate,
            previous,
        )
        self._visualizer_envelope = envelope
        return levels, beat_level

    def get_position(self) -> float:
        """Playback position in seconds, adjusted for real output latency.

        _frame_pos tracks how many frames have been handed to the output
        stream's callback - not how many have actually reached the speaker
        yet. _measured_latency (updated live from PortAudio's own DAC
        timing inside _callback, seeded from the stream's declared latency
        until the first callback runs) is the gap between the two. Without
        subtracting it, this would report a position further along than
        what's actually audible, which is what made the video (synced to
        this value) run visibly ahead of the sound.
        """
        with self._lock:
            pos = self._frame_pos / self._samplerate if self._samplerate else 0.0
            latency = self._measured_latency
        return max(0.0, pos - latency)

    def is_busy(self) -> bool:
        """True while audio is actively being produced for the loaded track.
        Distinct from is_playing: this flips False the moment a track finishes
        on its own, while is_playing (app intent) is only cleared by an
        explicit pause()/stop() - this pairing is how the UI's playback timer
        tells "user paused" apart from "track ended naturally"."""
        with self._lock:
            return self._busy

    def set_volume(self, vol):
        self.volume = max(0.0, min(1.0, vol))

    def cleanup(self):
        self._teardown_stream()
        with self._lock:
            self._samples = None
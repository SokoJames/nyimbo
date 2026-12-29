"""Audio playback engine.

Decodes the whole track to PCM once (via miniaudio - pure-pip, no ffmpeg
required, handles mp3/flac/wav/ogg/m4a) and streams it out through
sounddevice. Streaming from an in-memory numpy array (rather than pygame's
file-backed mixer) means nothing keeps an OS file handle open on the track
while it plays, and it gives us access to raw samples so the Equalizer can
filter them in real time before they reach the speakers.
"""
import os
import threading
import numpy as np
import sounddevice as sd
import miniaudio
from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from core.audio_visualizer import analyze_audio_chunk, SPECTRUM_BAR_COUNT
from core.equalizer import Equalizer


class _ProgressiveAudioData:
    """Thread-safe audio buffer filled incrementally from miniaudio.stream_file."""

    CHUNK_FRAMES = 16384
    PREBUFFER_SECONDS = 0.6

    def __init__(self, file_path):
        info = miniaudio.get_file_info(file_path)
        self.file_path = file_path
        self.samplerate = int(info.sample_rate or 44100)
        self.channels = 2
        estimated_frames = max(
            int(info.num_frames or 0),
            int(self.samplerate * float(info.duration or 0.0)),
            self.CHUNK_FRAMES,
        )
        # Keep a small margin for VBR tracks whose true frame count slightly
        # exceeds header estimates so we avoid reallocations in normal play.
        capacity = int(estimated_frames * 1.02) + self.CHUNK_FRAMES
        self.samples = np.empty((capacity, self.channels), dtype=np.float32)
        self.decoded_frames = 0
        self.estimated_frames = max(1, int(info.num_frames or estimated_frames))
        self.done = False
        self.error = ""
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread = None
        self._generator = miniaudio.stream_file(
            file_path,
            output_format=miniaudio.SampleFormat.FLOAT32,
            nchannels=self.channels,
            sample_rate=self.samplerate,
            frames_to_read=self.CHUNK_FRAMES,
        )
        # Pre-buffer just enough PCM so playback starts almost immediately.
        target_prebuffer = max(
            self.CHUNK_FRAMES,
            int(self.samplerate * self.PREBUFFER_SECONDS),
        )
        try:
            while self.decoded_frames < target_prebuffer and not self.done:
                self._read_next_chunk()
        except Exception:
            self.cancel()
            raise
        if not self.done:
            self._thread = threading.Thread(
                target=self._fill_loop,
                name="nyimbo-audio-decode",
                daemon=True,
            )
            self._thread.start()
        else:
            self._close_generator()

    def _close_generator(self):
        gen = self._generator
        self._generator = None
        if gen is not None:
            try:
                gen.close()
            except Exception:
                pass

    def _append_chunk(self, chunk):
        n = len(chunk)
        if n <= 0:
            return
        with self._lock:
            end = self.decoded_frames + n
            if end > len(self.samples):
                new_capacity = max(end + self.CHUNK_FRAMES, int(len(self.samples) * 1.25))
                grown = np.empty((new_capacity, self.channels), dtype=np.float32)
                if self.decoded_frames > 0:
                    grown[:self.decoded_frames] = self.samples[:self.decoded_frames]
                self.samples = grown
            self.samples[self.decoded_frames:end] = chunk
            self.decoded_frames = end

    def _read_next_chunk(self):
        gen = self._generator
        if gen is None:
            self.done = True
            return
        try:
            raw = next(gen)
        except StopIteration:
            with self._lock:
                self.done = True
            self._close_generator()
            return
        chunk = np.frombuffer(raw, dtype=np.float32).reshape(-1, self.channels)
        if len(chunk) == 0:
            with self._lock:
                self.done = True
            self._close_generator()
            return
        self._append_chunk(chunk)

    def _fill_loop(self):
        try:
            while not self._cancel.is_set():
                if self.done:
                    break
                self._read_next_chunk()
        except Exception as exc:
            with self._lock:
                self.error = str(exc)
                self.done = True
        finally:
            self._close_generator()

    def finish_decoding(self, timeout: float = 5.0):
        """Wait for background progressive decode to finish and close the OS file handle."""
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        if not self.done:
            self.cancel()
        else:
            self._thread = None
            self._close_generator()

    def cancel(self):
        self._cancel.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=0.5)
        self._close_generator()

    def snapshot(self):
        with self._lock:
            return self.samples, self.decoded_frames, self.done

    @property
    def total_frames(self):
        with self._lock:
            if self.done:
                return self.decoded_frames
            return max(self.decoded_frames, self.estimated_frames)


class AudioDecodeSignals(QObject):
    completed = pyqtSignal(int, str, object, str)


class AudioDecodeWorker(QRunnable):
    def __init__(self, request_id, file_path, progressive=False):
        super().__init__()
        self.request_id = request_id
        self.file_path = file_path
        self.progressive = bool(progressive)
        self.signals = AudioDecodeSignals()
        self._cancelled = False

    def finish_decoding(self, timeout: float = 5.0):
        """Wait for background progressive decode to finish and close the OS file handle."""
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        if not self.done:
            self.cancel()
        else:
            self._thread = None
            self._close_generator()

    def cancel(self):
        self._cancelled = True

    def run(self):
        if self._cancelled:
            return
        try:
            if self.progressive:
                decoded = AudioEngine.open_progressive(self.file_path)
            else:
                decoded = AudioEngine.decode_file(self.file_path)
        except Exception as exc:
            if not self._cancelled:
                self.signals.completed.emit(
                    self.request_id, self.file_path, None, str(exc)
                )
            return
        if self._cancelled:
            if isinstance(decoded, _ProgressiveAudioData):
                decoded.cancel()
            return
        self.signals.completed.emit(
            self.request_id, self.file_path, decoded, ""
        )


class AudioEngine:
    DEFAULT_BLOCKSIZE = 2048
    DEFAULT_LATENCY = 0.12

    def __init__(self):
        self.file_path = None
        self.duration = 0.0
        self.is_playing = False   # app-level intent: True from play()/resume() until pause()/stop()
        self.started = False      # True once play() has run for the currently loaded file
        self.volume = 0.8
        self.equalizer = Equalizer()

        self._samples = None      # float32 np.ndarray, shape (frames, channels)
        self._progressive = None  # optional _ProgressiveAudioData while streaming
        self._waveform_cache = None  # cached (bins, list[float]) for current track
        self._samplerate = 44100
        self._channels = 2
        self._frame_pos = 0
        self._busy = False        # True while the callback is actively producing audio (see is_busy())
        self._lock = threading.Lock()
        self._stream = None
        self._visualizer_envelope = 0.0
        # Measured from inside the audio callback itself (see _callback) -
        # the real gap, in seconds, between a sample being queued and it
        # actually reaching the speaker.
        self._measured_latency = 0.0

    # -- loading -------------------------------------------------------

    @staticmethod
    def decode_file(file_path):
        decoded = miniaudio.decode_file(
            file_path,
            output_format=miniaudio.SampleFormat.FLOAT32,
            nchannels=2,
        )
        channels = decoded.nchannels or 2
        samples = np.frombuffer(decoded.samples, dtype=np.float32).reshape(
            -1, channels
        )
        return samples, decoded.sample_rate, channels

    @staticmethod
    def open_progressive(file_path):
        try:
            return _ProgressiveAudioData(file_path)
        except Exception:
            return AudioEngine.decode_file(file_path)

    def load(self, file_path: str) -> bool:
        try:
            decoded = self.open_progressive(file_path)
        except Exception as e:
            print(f"Error loading audio file '{file_path}': {e}")
            return False
        return self.load_decoded(file_path, decoded)

    def _cancel_progressive(self):
        prog = self._progressive
        self._progressive = None
        if prog is not None:
            prog.cancel()

    def release_file_handle(self, file_path: str = None, timeout: float = 5.0):
        """Ensure no background decoder keeps an open OS handle on file_path."""
        prog = self._progressive
        if prog is None:
            return
        if file_path is not None:
            try:
                if os.path.normcase(os.path.abspath(prog.file_path)) != os.path.normcase(
                    os.path.abspath(file_path)
                ):
                    return
            except Exception:
                pass
        prog.finish_decoding(timeout=timeout)
        samples, decoded_frames, done = prog.snapshot()
        with self._lock:
            if self._progressive is prog:
                if done and decoded_frames > 0:
                    self._samples = samples[:decoded_frames]
                    self.duration = (
                        decoded_frames / self._samplerate if self._samplerate else 0.0
                    )
                self._progressive = None

    def _ensure_stream(self, samplerate, channels):
        if (
            self._stream is not None
            and self._samplerate == samplerate
            and self._channels == channels
        ):
            try:
                if self._stream.active:
                    return self._stream
            except Exception:
                pass
        self._teardown_stream()
        new_stream = sd.OutputStream(
            samplerate=samplerate,
            channels=channels,
            dtype='float32',
            blocksize=self.DEFAULT_BLOCKSIZE,
            latency=self.DEFAULT_LATENCY,
            callback=self._callback,
        )
        new_stream.start()
        return new_stream

    def load_decoded(self, file_path, decoded):
        is_progressive = isinstance(decoded, _ProgressiveAudioData)
        if is_progressive:
            samplerate = decoded.samplerate
            channels = decoded.channels
            samples = None
            duration = decoded.total_frames / samplerate if samplerate else 0.0
        else:
            samples, samplerate, channels = decoded
            duration = len(samples) / samplerate if samplerate else 0.0

        try:
            stream = self._ensure_stream(samplerate, channels)
        except Exception as e:
            if is_progressive:
                decoded.cancel()
            print(f"Error loading audio file '{file_path}': {e}")
            return False

        old_prog = None
        with self._lock:
            old_prog = self._progressive
            self._progressive = decoded if is_progressive else None
            self._samples = None if is_progressive else samples
            self._waveform_cache = None
            self._samplerate = samplerate
            self._channels = channels
            self._frame_pos = 0
            self._busy = False
            self._visualizer_envelope = 0.0
            try:
                declared = float(stream.latency or 0.0)
                if self._stream is not stream or self._measured_latency <= 0.0:
                    self._measured_latency = declared
            except Exception:
                if self._stream is not stream:
                    self._measured_latency = 0.0
        if old_prog is not None and old_prog is not decoded:
            old_prog.cancel()
        self._stream = stream

        self.duration = duration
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
            blocksize=self.DEFAULT_BLOCKSIZE,
            latency=self.DEFAULT_LATENCY,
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

    def _buffer_info_locked(self):
        prog = self._progressive
        if prog is not None:
            samples, available, done = prog.snapshot()
            return samples, available, done
        if self._samples is None:
            return None, 0, True
        return self._samples, len(self._samples), True

    def _callback(self, outdata, frames, time_info, status):
        with self._lock:
            if not self.is_playing:
                outdata.fill(0)
                return

            samples, available, decode_done = self._buffer_info_locked()
            if samples is None:
                outdata.fill(0)
                return

            start = self._frame_pos
            if start >= available:
                outdata.fill(0)
                if decode_done:
                    self._frame_pos = available
                    self._busy = False
                return

            end = min(start + frames, available)
            count = end - start
            chunk = samples[start:end]
            if count == frames:
                self._frame_pos = end
            elif decode_done:
                self._frame_pos = available
                self._busy = False
            else:
                self._frame_pos = end

            if time_info is not None:
                try:
                    measured = time_info.outputBufferDacTime - time_info.currentTime
                    if measured > 0.0005:
                        self._measured_latency = measured
                except Exception:
                    pass

        try:
            processed = self.equalizer.process(chunk)
        except Exception:
            processed = chunk

        if count == frames:
            np.multiply(processed, self.volume, out=outdata)
            np.clip(outdata, -1.0, 1.0, out=outdata)
        else:
            np.multiply(processed, self.volume, out=outdata[:count])
            np.clip(outdata[:count], -1.0, 1.0, out=outdata[:count])
            outdata[count:].fill(0)

    # -- transport -------------------------------------------------------

    def play(self):
        if not self.file_path:
            return
        with self._lock:
            _, available, decode_done = self._buffer_info_locked()
            if decode_done and self._frame_pos >= available:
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
                _, available, decode_done = self._buffer_info_locked()
                self._busy = (not decode_done) or (self._frame_pos < available)
            self.is_playing = True

    def stop(self):
        with self._lock:
            self._frame_pos = 0
            self._busy = False
            self._visualizer_envelope = 0.0
        self.is_playing = False
        self.equalizer.reset_state()

    def seek(self, position: float):
        with self._lock:
            prog = self._progressive
            if prog is None and self._samples is None:
                return
            if prog is not None and prog.done and self._samplerate:
                self.duration = prog.decoded_frames / self._samplerate
            position = max(0.0, min(position, self.duration))
            self._frame_pos = int(position * self._samplerate)
            self._busy = True
            self._visualizer_envelope = 0.0
        self.equalizer.reset_state()
        self.is_playing = True
        self.started = True

    def get_visualizer_data(self):
        with self._lock:
            if not self.is_playing:
                self._visualizer_envelope = 0.0
                return (
                    np.zeros(SPECTRUM_BAR_COUNT, dtype=np.float32),
                    0.0,
                )
            samples, available, _ = self._buffer_info_locked()
            if samples is None:
                self._visualizer_envelope = 0.0
                return (
                    np.zeros(SPECTRUM_BAR_COUNT, dtype=np.float32),
                    0.0,
                )
            end = min(self._frame_pos, available)
            samplerate = self._samplerate
            window_frames = max(512, int(samplerate * 0.046))
            chunk = samples[max(0, end - window_frames):end]
            previous = self._visualizer_envelope

        if not len(chunk):
            return np.zeros(SPECTRUM_BAR_COUNT, dtype=np.float32), 0.0

        levels, beat_level, envelope = analyze_audio_chunk(
            chunk,
            samplerate,
            previous,
        )
        self._visualizer_envelope = envelope
        return levels, beat_level

    def get_waveform_envelope(self, bins: int = 96):
        """Return a normalized per-bin amplitude envelope (0..1) for the loaded track."""
        bins = max(16, int(bins))
        with self._lock:
            cache = self._waveform_cache
            if cache is not None and cache[0] == bins:
                return cache[1]
            samples, available, decode_done = self._buffer_info_locked()
            if samples is None or available <= 0:
                return None
            # Only finalize cache once full track is decoded
            total = available if decode_done else max(
                available,
                getattr(self._progressive, "estimated_frames", available),
            )
            if total <= 0:
                return None
            buf = samples[:available]

        # Fast strided mono RMS across each bin (< 3ms even for long tracks)
        frames_per_bin = max(1, total // bins)
        stride = max(1, frames_per_bin // 256)
        raw = np.zeros(bins, dtype=np.float32)
        for i in range(bins):
            start = i * frames_per_bin
            if start >= available:
                break
            end = min(available, start + frames_per_bin)
            if end <= start:
                continue
            chunk = buf[start:end:stride]
            mono = chunk.mean(axis=1) if chunk.ndim > 1 else chunk
            rms = float(np.sqrt(np.mean(mono * mono)))
            peak = float(np.max(np.abs(mono)))
            raw[i] = 0.65 * rms + 0.35 * peak

        max_val = float(np.max(raw))
        if max_val > 1e-5:
            # Soft contrast curve so quiet intros and loud choruses both read clearly
            norm = np.clip(raw / max_val, 0.0, 1.0)
            norm = np.power(norm, 0.78)
            envelope = [float(v) for v in norm]
        else:
            envelope = [0.0] * bins

        if decode_done:
            with self._lock:
                self._waveform_cache = (bins, envelope)
        return envelope

    def get_position(self) -> float:
        with self._lock:
            prog = self._progressive
            if prog is not None and prog.done and self._samplerate:
                self.duration = prog.decoded_frames / self._samplerate
            pos = self._frame_pos / self._samplerate if self._samplerate else 0.0
            latency = self._measured_latency
        return max(0.0, pos - latency)

    def is_busy(self) -> bool:
        with self._lock:
            return self._busy

    def set_volume(self, vol):
        self.volume = max(0.0, min(1.0, vol))

    def cleanup(self):
        self._teardown_stream()
        with self._lock:
            prog = self._progressive
            self._progressive = None
            self._samples = None
            self._waveform_cache = None
        if prog is not None:
            prog.cancel()
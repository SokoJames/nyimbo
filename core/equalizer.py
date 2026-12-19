"""10-band graphic equalizer.

Implements a cascade of RBJ "Audio EQ Cookbook" peaking biquad filters -
one per band - applied to blocks of PCM audio in AudioEngine's playback
callback. Each band boosts/cuts a narrow range of frequencies around its
center frequency; running the signal through all ten in series gives a
standard graphic-EQ curve.

Thread-safety: gains/coefficients can be changed from the Qt (UI) thread
at any time while the sounddevice audio thread is concurrently calling
process() many times a second. All shared state is guarded by one lock.
"""
import threading
import numpy as np

_SCIPY_SOS = None
_SCIPY_LOCK = threading.Lock()


def _get_scipy_sos():
    """Lazy-load scipy.signal on first non-flat EQ use to keep startup fast."""
    global _SCIPY_SOS
    if _SCIPY_SOS is None:
        with _SCIPY_LOCK:
            if _SCIPY_SOS is None:
                from scipy.signal import sosfilt, sosfilt_zi

                _SCIPY_SOS = (sosfilt, sosfilt_zi)
    return _SCIPY_SOS

# Standard 10-band graphic EQ center frequencies (Hz).
EQ_BANDS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]

MIN_GAIN_DB = -12.0
MAX_GAIN_DB = 12.0

# A few common starting points. Values are gains in dB, one per band above.
EQ_PRESETS = {
    "Flat":        [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    "Bass Boost":  [8, 7, 5, 3, 1, 0, 0, 0, 0, 0],
    "Treble Boost":[0, 0, 0, 0, 0, 1, 3, 5, 7, 8],
    "Vocal":       [-3, -3, -2, 2, 4, 4, 3, 1, -1, -2],
    "Rock":        [5, 4, 2, 0, -1, 0, 2, 4, 5, 5],
    "Pop":         [-1, 1, 3, 4, 3, 0, -1, -1, -1, -1],
    "Jazz":        [3, 2, 1, 2, -1, -1, 0, 1, 2, 3],
    "Classical":   [4, 3, 2, 1, -1, -1, 0, 2, 3, 4],
    "Electronic":  [5, 4, 1, 0, -2, 1, 0, 1, 4, 6],
    "Loudness":    [6, 4, 0, 0, -1, 0, 0, 1, 3, 5],
}


def _peaking_sos(freq_hz, gain_db, samplerate, q=1.0):
    """One second-order-section (SOS) row for an RBJ peaking EQ biquad."""
    nyquist_margin = 0.45 * samplerate
    freq_hz = min(max(freq_hz, 10.0), nyquist_margin)

    A = 10 ** (gain_db / 40.0)
    w0 = 2 * np.pi * freq_hz / samplerate
    alpha = np.sin(w0) / (2 * q)
    cos_w0 = np.cos(w0)

    b0 = 1 + alpha * A
    b1 = -2 * cos_w0
    b2 = 1 - alpha * A
    a0 = 1 + alpha / A
    a1 = -2 * cos_w0
    a2 = 1 - alpha / A

    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


class Equalizer:
    def __init__(self, bands=None):
        self.bands = list(bands or EQ_BANDS)
        self.gains = [0.0] * len(self.bands)
        self.enabled = True
        self.preset_name = "Flat"

        self._samplerate = 44100
        self._channels = 2
        self._sos = [None] * len(self.bands)
        self._zi = [None] * len(self.bands)
        self._is_flat = True
        self._lock = threading.Lock()

    # -- setup ------------------------------------------------------------

    def design(self, samplerate, channels=2):
        """(Re)build all band filters for a newly loaded track."""
        with self._lock:
            self._samplerate = samplerate
            self._channels = channels
            self._is_flat = all(gain == 0.0 for gain in self.gains)
            if self._is_flat:
                self._sos = [None] * len(self.bands)
                self._zi = [None] * len(self.bands)
                return
            self._design_locked()

    def _design_locked(self):
        for i, freq in enumerate(self.bands):
            self._sos[i] = _peaking_sos(freq, self.gains[i], self._samplerate)
        self._reset_state_locked()

    def _reset_state_locked(self):
        _, sosfilt_zi = _get_scipy_sos()
        zis = []
        for sos in self._sos:
            zi_single = sosfilt_zi(sos)  # shape (n_sections=1, 2)
            zi = np.repeat(zi_single[:, :, np.newaxis], self._channels, axis=2)
            zis.append(zi)
        self._zi = zis

    def reset_state(self):
        """Clear filter memory - call on seek/stop to avoid a stale-state
        transient bleeding into audio from a totally different position."""
        with self._lock:
            if self._sos[0] is not None and not self._is_flat:
                self._reset_state_locked()

    # -- controls -----------------------------------------------------------

    def set_gain(self, band_index, gain_db):
        gain_db = max(MIN_GAIN_DB, min(MAX_GAIN_DB, gain_db))
        with self._lock:
            self.gains[band_index] = gain_db
            was_flat = self._is_flat
            self._is_flat = all(gain == 0.0 for gain in self.gains)
            if not self._is_flat:
                if was_flat or self._sos[0] is None:
                    self._design_locked()
                else:
                    self._sos[band_index] = _peaking_sos(
                        self.bands[band_index], gain_db, self._samplerate
                    )
        self.preset_name = "Custom"

    def load_preset(self, name):
        if name not in EQ_PRESETS:
            return
        gains = EQ_PRESETS[name]
        with self._lock:
            self.gains = list(gains)
            was_flat = self._is_flat
            self._is_flat = all(gain == 0.0 for gain in self.gains)
            if not self._is_flat:
                if was_flat or self._sos[0] is None:
                    self._design_locked()
                else:
                    for i, freq in enumerate(self.bands):
                        self._sos[i] = _peaking_sos(
                            freq, self.gains[i], self._samplerate
                        )
        self.preset_name = name

    def set_enabled(self, enabled):
        self.enabled = enabled

    # -- processing (called from the audio thread) -------------------------

    def process(self, block: np.ndarray) -> np.ndarray:
        """Filter one block of audio. block: float32 array, shape (frames, channels)."""
        if not self.enabled or self._is_flat:
            return block
        sosfilt, _ = _get_scipy_sos()
        with self._lock:
            if self._is_flat:
                return block
            if self._sos[0] is None:
                self._design_locked()
            out = block.astype(np.float64, copy=False)
            for i, sos in enumerate(self._sos):
                if self.gains[i] == 0.0:
                    continue
                out, self._zi[i] = sosfilt(sos, out, axis=0, zi=self._zi[i])
            return out.astype(np.float32)

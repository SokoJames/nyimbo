from functools import lru_cache

import numpy as np


SPECTRUM_BAR_COUNT = 48


@lru_cache(maxsize=16)
def _visualizer_plan(sample_count: int, sample_rate: int):
    window = np.hanning(sample_count).astype(np.float32)
    scale = np.float32(2.0 / max(1.0, float(window.sum())))
    frequencies = np.fft.rfftfreq(sample_count, 1.0 / sample_rate)

    upper_frequency = min(16000.0, sample_rate / 2)
    edges = np.geomspace(45.0, upper_frequency, SPECTRUM_BAR_COUNT + 1)
    max_bin = len(frequencies) - 1
    bin_hz = float(sample_rate) / max(1, sample_count)
    band_slices = []
    for index in range(SPECTRUM_BAR_COUNT):
        start = int(np.searchsorted(frequencies, edges[index], side="left"))
        end = int(np.searchsorted(frequencies, edges[index + 1], side="left"))
        center_freq = float(np.sqrt(edges[index] * edges[index + 1]))
        center_bin = min(float(max_bin), max(0.0, center_freq / bin_hz))
        band_slices.append((start, end, center_bin))

    bass_start = int(np.searchsorted(frequencies, 45.0, side="left"))
    bass_end = int(np.searchsorted(frequencies, 180.0, side="right"))
    return window, scale, tuple(band_slices), bass_start, bass_end


def analyze_audio_chunk(samples, sample_rate, previous_bass_level=0.0):
    if samples is None or sample_rate <= 0 or len(samples) < 32:
        return (
            np.zeros(SPECTRUM_BAR_COUNT, dtype=np.float32),
            0.0,
            0.0,
        )

    mono = (
        np.mean(samples, axis=1)
        if samples.ndim > 1
        else samples
    )
    window, scale, band_slices, bass_start, bass_end = _visualizer_plan(
        len(mono), int(sample_rate)
    )
    spectrum = np.abs(np.fft.rfft(mono * window))
    spectrum *= scale
    max_bin = len(spectrum) - 1

    levels = np.zeros(SPECTRUM_BAR_COUNT, dtype=np.float32)
    for index, (start, end, center_bin) in enumerate(band_slices):
        if end > start:
            peak = float(np.max(spectrum[start:end]))
        else:
            lo = min(max_bin, int(center_bin))
            hi = min(max_bin, lo + 1)
            frac = center_bin - lo
            peak = float(spectrum[lo]) * (1.0 - frac) + float(spectrum[hi]) * frac
        levels[index] = np.sqrt(min(1.0, peak * 1.5))

    if bass_end > bass_start:
        bass = spectrum[bass_start:bass_end]
        bass_level = float(np.sqrt(np.mean(bass * bass)))
    else:
        bass_level = 0.0
    attack = max(0.0, bass_level - previous_bass_level)
    envelope = max(bass_level, previous_bass_level * 0.82)
    beat_level = min(1.0, bass_level * 0.35 + attack * 10.0)
    return levels, beat_level, envelope

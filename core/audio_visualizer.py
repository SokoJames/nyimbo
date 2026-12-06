import numpy as np


SPECTRUM_BAR_COUNT = 48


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
    window = np.hanning(len(mono))
    spectrum = np.abs(np.fft.rfft(mono * window))
    spectrum *= 2.0 / max(1.0, float(window.sum()))
    frequencies = np.fft.rfftfreq(len(mono), 1.0 / sample_rate)

    upper_frequency = min(16000.0, sample_rate / 2)
    edges = np.geomspace(45.0, upper_frequency, SPECTRUM_BAR_COUNT + 1)
    levels = np.zeros(SPECTRUM_BAR_COUNT, dtype=np.float32)
    for index in range(SPECTRUM_BAR_COUNT):
        band = spectrum[
            (frequencies >= edges[index])
            & (frequencies < edges[index + 1])
        ]
        if len(band):
            levels[index] = np.sqrt(
                min(1.0, float(np.max(band)) * 1.5)
            )

    bass = spectrum[(frequencies >= 45.0) & (frequencies <= 180.0)]
    bass_level = (
        float(np.sqrt(np.mean(bass * bass)))
        if len(bass)
        else 0.0
    )
    attack = max(0.0, bass_level - previous_bass_level)
    envelope = max(bass_level, previous_bass_level * 0.82)
    beat_level = min(1.0, bass_level * 0.35 + attack * 10.0)
    return levels, beat_level, envelope

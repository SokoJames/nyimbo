from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QSlider, QComboBox,
    QPushButton, QCheckBox, QSizePolicy, QWidget
)
from PyQt6.QtCore import Qt

from core.equalizer import EQ_BANDS, EQ_PRESETS, MIN_GAIN_DB, MAX_GAIN_DB

# Sliders work in tenths of a dB (int range) for smoother motion than a
# plain -12..12 int range would give.
_SLIDER_SCALE = 10


def _band_label(freq_hz: int) -> str:
    if freq_hz >= 1000:
        khz = freq_hz / 1000
        return f"{khz:g}kHz"
    return f"{freq_hz}Hz"


class EqualizerPanel:
    """Builds the equalizer page and owns its widgets. Wiring the widgets'
    signals to the actual Equalizer/AudioEngine happens in MainWindow, same
    pattern as DashboardPanel/HeaderToolbar."""

    def __init__(self, parent):
        self.parent = parent
        self.sliders = []
        self.value_labels = []
        self._build()

    def _build(self):
        page = QFrame()
        page.setObjectName("equalizerPage")
        outer = QHBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        container = QWidget(page)
        container.setMaximumWidth(900)
        container.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # -- top controls row: presets, bypass, reset -----------------------
        controls = QHBoxLayout()
        controls.setSpacing(12)

        title = QLabel("Equalizer")
        title.setObjectName("eqTitle")
        controls.addWidget(title)
        controls.addStretch()

        controls.addWidget(QLabel("Preset:"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItems(list(EQ_PRESETS.keys()) + ["Custom"])
        self.preset_combo.setMinimumWidth(140)
        controls.addWidget(self.preset_combo)

        self.enable_checkbox = QCheckBox("Enabled")
        self.enable_checkbox.setChecked(True)
        controls.addWidget(self.enable_checkbox)

        self.reset_btn = QPushButton("Reset")
        controls.addWidget(self.reset_btn)
        controls.addSpacing(34)

        layout.addLayout(controls)

        # -- band sliders -----------------------------------------------------
        bands_row = QHBoxLayout()
        bands_row.setSpacing(4)

        for i, freq in enumerate(EQ_BANDS):
            col = QVBoxLayout()
            col.setSpacing(6)

            value_label = QLabel("0.0")
            value_label.setObjectName("eqValueLabel")
            value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.value_labels.append(value_label)
            col.addWidget(value_label)

            slider = QSlider(Qt.Orientation.Vertical)
            slider.setObjectName("eqSlider")
            slider.setRange(int(MIN_GAIN_DB * _SLIDER_SCALE), int(MAX_GAIN_DB * _SLIDER_SCALE))
            slider.setValue(0)
            slider.setTickPosition(QSlider.TickPosition.NoTicks)
            slider.setMinimumHeight(160)
            slider.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            self.sliders.append(slider)
            col.addWidget(slider, alignment=Qt.AlignmentFlag.AlignHCenter)

            freq_label = QLabel(_band_label(freq))
            freq_label.setObjectName("eqFreqLabel")
            freq_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(freq_label)

            bands_row.addLayout(col)

        layout.addLayout(bands_row)
        layout.addStretch()

        self.page = page

    def get_page(self):
        return self.page

    # -- helpers used by MainWindow --------------------------------------

    def slider_value_to_db(self, value: int) -> float:
        return value / _SLIDER_SCALE

    def db_to_slider_value(self, gain_db: float) -> int:
        return int(round(gain_db * _SLIDER_SCALE))

    def set_value_label(self, index: int, gain_db: float):
        self.value_labels[index].setText(f"{gain_db:+.1f}")

    def sync_sliders_to_gains(self, gains):
        """Set slider positions (and labels) to match a list of dB gains,
        without emitting valueChanged (avoids feedback into set_gain)."""
        for i, gain_db in enumerate(gains):
            self.sliders[i].blockSignals(True)
            self.sliders[i].setValue(self.db_to_slider_value(gain_db))
            self.sliders[i].blockSignals(False)
            self.set_value_label(i, gain_db)

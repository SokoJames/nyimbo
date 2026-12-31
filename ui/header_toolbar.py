from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QWidget,
    QToolButton, QLabel, QSlider, QMessageBox, QSizePolicy,
)
from PyQt6.QtCore import Qt, QSize, QPointF, QRect, QRectF, QTimer, QVariantAnimation, QEasingCurve
from PyQt6.QtGui import (
    QBrush, QColor, QConicalGradient, QFont, QLinearGradient, QPainter,
    QPainterPath, QPen, QRadialGradient, QMouseEvent, QWheelEvent,
)
import math
import time
from core.utils import (
    app_logo_path,
    high_quality_cover_pixmap,
    high_quality_icon,
    resource_path,
)


class _AnimatedPlayButton(QToolButton):
    """Hero Play/Pause button ringed by a live monochrome (white/grey/black)
    flashing and sweeping circle."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("playerPlayBtn")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(40, 40)
        self.setIconSize(QSize(18, 18))
        self.setToolTip("Play / Pause")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._playing = False
        self._hovered = False
        self._dark_mode = True
        self._beat = 0.0
        self._t0 = time.monotonic()

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self.update)

    def set_dark_mode(self, dark: bool):
        self._dark_mode = bool(dark)
        self.update()

    def set_playing(self, playing: bool):
        playing = bool(playing)
        if playing == self._playing:
            return
        self._playing = playing
        if playing:
            self._t0 = time.monotonic()
            self._timer.start()
        else:
            self._beat = 0.0
            self._timer.stop()
        self.update()

    def set_beat_level(self, level: float):
        if not self._playing:
            return
        target = max(0.0, min(1.0, float(level)))
        self._beat = self._beat + (target - self._beat) * (0.65 if target > self._beat else 0.25)

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        rect = QRectF(self.rect())
        center = rect.center()
        elapsed = time.monotonic() - self._t0 if self._playing else 0.0

        # Subtle circular hover fill inside the ring
        inner_r = min(rect.width(), rect.height()) * 0.5 - 2.5
        if self._hovered:
            hover_bg = QColor(255, 255, 255, 22) if self._dark_mode else QColor(0, 0, 0, 18)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(hover_bg)
            painter.drawEllipse(center, inner_r, inner_r)

        # Flashing wave across white -> grey -> black
        if self._playing:
            angle = (elapsed * 150.0) % 360.0
            flash = 0.5 + 0.5 * math.sin(elapsed * 5.2)
            pulse = min(1.0, 0.35 + 0.45 * flash + 0.45 * self._beat)
        else:
            angle = 45.0
            pulse = 0.55 if self._hovered else 0.38

        # Soft monochrome outer glow when playing/flashing
        if self._playing:
            glow_r = inner_r + 2.2
            glow = QRadialGradient(center, glow_r)
            glow_alpha = int(42 + pulse * 68)
            glow_color = QColor(255, 255, 255, glow_alpha) if self._dark_mode else QColor(30, 30, 34, glow_alpha)
            glow.setColorAt(0.72, QColor(glow_color.red(), glow_color.green(), glow_color.blue(), 0))
            glow.setColorAt(0.88, glow_color)
            glow.setColorAt(1.0, QColor(glow_color.red(), glow_color.green(), glow_color.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(glow))
            painter.drawEllipse(center, glow_r, glow_r)

        # Rotating monochrome conical gradient ring (white, silver-grey, deep black)
        ring_grad = QConicalGradient(center, angle)
        hi_alpha = int(175 + pulse * 80)
        mid_alpha = int(135 + pulse * 70)
        lo_alpha = int(150 + pulse * 65)
        white_c = QColor(255, 255, 255, hi_alpha)
        grey_c = QColor(142, 142, 148, mid_alpha)
        black_c = QColor(18, 18, 20, lo_alpha)

        ring_grad.setColorAt(0.00, white_c)
        ring_grad.setColorAt(0.24, grey_c)
        ring_grad.setColorAt(0.50, black_c)
        ring_grad.setColorAt(0.74, grey_c)
        ring_grad.setColorAt(1.00, white_c)

        ring_width = (2.1 + pulse * 0.8) if self._playing else 1.8
        ring_rect = QRectF(
            center.x() - inner_r,
            center.y() - inner_r,
            inner_r * 2.0,
            inner_r * 2.0,
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QBrush(ring_grad), ring_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawEllipse(ring_rect)

        # Draw centered Play/Pause icon cleanly at native HiDPI resolution
        icon = self.icon()
        if not icon.isNull():
            sz = self.iconSize()
            ix = int(round(center.x() - sz.width() * 0.5))
            iy = int(round(center.y() - sz.height() * 0.5))
            icon.paint(painter, QRect(ix, iy, sz.width(), sz.height()))


class _VlcStyleVolumeBar(QSlider):
    """iOS-inspired ultra-smooth liquid volume capsule that swells gracefully on
    hover/drag with continuous sub-pixel fill, soft specular sheen, and subtle
    edge rubber-banding."""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setObjectName("playerVolumeSlider")
        self.setRange(0, 100)
        self.setValue(80)
        self.setFixedHeight(24)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._accent = QColor("#e8e8e8")
        self._muted = QColor("#7a7a7a")
        self._display_value = 80.0
        self._expand = 0.0        # 0.0 = sleek 6px pill, 1.0 = swelled 12px iOS bar
        self._stretch_x = 0.0     # subtle rubber-band nudge at 0% / 100%
        self._hovered = False
        self._dragging = False

        self._val_anim = QVariantAnimation(self)
        self._val_anim.setDuration(150)
        self._val_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._val_anim.valueChanged.connect(self._on_val_anim)

        self._expand_anim = QVariantAnimation(self)
        self._expand_anim.setDuration(180)
        self._expand_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._expand_anim.valueChanged.connect(self._on_expand_anim)

        self._stretch_anim = QVariantAnimation(self)
        self._stretch_anim.setDuration(220)
        self._stretch_anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self._stretch_anim.valueChanged.connect(self._on_stretch_anim)

        self._wheel_collapse = QTimer(self)
        self._wheel_collapse.setSingleShot(True)
        self._wheel_collapse.setInterval(750)
        self._wheel_collapse.timeout.connect(self._sync_expand_state)

        self.valueChanged.connect(self._on_target_changed)

    def set_colors(self, accent: str, muted: str):
        self._accent = QColor(accent)
        self._muted = QColor(muted)
        self.update()

    def _on_val_anim(self, val):
        self._display_value = float(val)
        self.update()

    def _on_expand_anim(self, val):
        self._expand = max(0.0, min(1.0, float(val)))
        self.update()

    def _on_stretch_anim(self, val):
        self._stretch_x = float(val)
        self.update()

    def _animate_expand(self, target: float):
        if abs(target - self._expand) < 0.01:
            return
        self._expand_anim.stop()
        self._expand_anim.setStartValue(self._expand)
        self._expand_anim.setEndValue(float(target))
        self._expand_anim.start()

    def _sync_expand_state(self):
        self._animate_expand(1.0 if (self._hovered or self._dragging) else 0.0)

    def _spring_stretch_back(self):
        if abs(self._stretch_x) < 0.05:
            self._stretch_x = 0.0
            return
        self._stretch_anim.stop()
        self._stretch_anim.setStartValue(self._stretch_x)
        self._stretch_anim.setEndValue(0.0)
        self._stretch_anim.start()

    def _on_target_changed(self, value: int):
        target = float(value)
        if self._dragging:
            self._val_anim.stop()
            self._display_value = target
            self.update()
            return
        if abs(target - self._display_value) < 0.4:
            self._display_value = target
            self.update()
            return
        self._val_anim.stop()
        self._val_anim.setStartValue(self._display_value)
        self._val_anim.setEndValue(target)
        self._val_anim.start()

    def _track_rect(self) -> QRectF:
        return QRectF(self.contentsRect()).adjusted(4.0, 2.0, -4.0, -2.0)

    def _set_from_x(self, x: float):
        rect = self._track_rect()
        if rect.width() <= 0:
            return
        raw = (float(x) - rect.left()) / rect.width()
        # Subtle iOS-style rubber-band stretch if dragged slightly past 0% or 100%
        if raw < 0.0:
            self._stretch_anim.stop()
            self._stretch_x = max(-3.5, raw * 10.0)
        elif raw > 1.0:
            self._stretch_anim.stop()
            self._stretch_x = min(3.5, (raw - 1.0) * 10.0)
        else:
            self._stretch_x = 0.0
        ratio = max(0.0, min(1.0, raw))
        val = int(round(self.minimum() + ratio * (self.maximum() - self.minimum())))
        self.setValue(val)
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self._wheel_collapse.stop()
        self._animate_expand(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        if not self._dragging:
            self._animate_expand(0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._wheel_collapse.stop()
            self._animate_expand(1.0)
            self._set_from_x(event.position().x())
            self.sliderPressed.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            self._set_from_x(event.position().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self._spring_stretch_back()
            self._sync_expand_state()
            self.sliderReleased.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent):
        delta = event.angleDelta().y()
        if delta != 0:
            step = 5 if delta > 0 else -5
            new_val = max(0, min(100, self.value() + step))
            if new_val == self.value() and (new_val == 0 or new_val == 100):
                self._stretch_x = -2.2 if new_val == 0 else 2.2
                self._spring_stretch_back()
            self.setValue(new_val)
            self._animate_expand(1.0)
            self._wheel_collapse.start()
            event.accept()
            return
        super().wheelEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = self._track_rect()
        if outer.width() <= 6 or outer.height() <= 4:
            return

        is_dark = self._accent.lightness() > 140
        exp = self._expand
        # Plush iPhone-style pill: confident 9px at rest, swelling to 14px on hover/drag
        bar_h = 9.0 + exp * 5.0
        cy = outer.center().y()
        left = outer.left() + min(0.0, self._stretch_x)
        right = outer.right() + max(0.0, self._stretch_x)
        capsule = QRectF(left, cy - bar_h * 0.5, max(6.0, right - left), bar_h)
        radius = bar_h * 0.5

        clip_path = QPainterPath()
        clip_path.addRoundedRect(capsule, radius, radius)

        # 1. Frosted recessed glass trough
        trough = QColor(255, 255, 255, int(26 + exp * 16)) if is_dark else QColor(0, 0, 0, int(24 + exp * 14))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(trough)
        painter.drawPath(clip_path)

        # 2. Silky continuous liquid fill clipped cleanly to the rounded capsule
        level = max(0.0, min(1.0, self._display_value / max(1, self.maximum())))
        if level > 0.002:
            fill_w = capsule.width() * level
            painter.save()
            painter.setClipPath(clip_path)

            fill_grad = QLinearGradient(capsule.left(), capsule.top(), capsule.left(), capsule.bottom())
            if is_dark:
                top_c = QColor(255, 255, 255, int(235 + exp * 20))
                bot_c = QColor(218, 218, 224, int(220 + exp * 30))
            else:
                top_c = QColor(52, 52, 56, int(225 + exp * 25))
                bot_c = QColor(28, 28, 32, int(235 + exp * 20))
            fill_grad.setColorAt(0.0, top_c)
            fill_grad.setColorAt(1.0, bot_c)

            fill_rect = QRectF(capsule.left(), capsule.top(), max(radius * 0.9, fill_w), capsule.height())
            painter.setBrush(QBrush(fill_grad))
            painter.drawRoundedRect(fill_rect, radius * 0.65, radius * 0.65)

            # Subtle glass top-edge specular sheen on hover/drag
            if exp > 0.05:
                sheen = QColor(255, 255, 255, int(68 * exp) if is_dark else int(42 * exp))
                painter.setBrush(sheen)
                painter.drawRect(
                    QRectF(capsule.left(), capsule.top(), fill_w, max(1.0, bar_h * 0.24))
                )
            painter.restore()

        # 3. Whisper-thin outer glass hairline rim
        rim = QColor(255, 255, 255, int(24 + exp * 26)) if is_dark else QColor(0, 0, 0, int(22 + exp * 24))
        painter.setPen(QPen(rim, 0.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(capsule.adjusted(0.4, 0.4, -0.4, -0.4), radius, radius)


class _VolumeRow(QWidget):
    """Full-width volume strip sitting directly under the transport buttons."""

    def __init__(self, volume_btn: QToolButton, on_volume_changed, parent=None):
        super().__init__(parent)
        self.setObjectName("playerVolumeControl")
        self._last_nonzero = 80

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.volume_btn = volume_btn
        self.volume_btn.clicked.connect(self._toggle_mute)

        self.volume_slider = _VlcStyleVolumeBar(self)
        self.volume_slider.setToolTip("Volume")
        self.volume_slider.valueChanged.connect(self._on_value_changed)
        self.volume_slider.valueChanged.connect(on_volume_changed)

        self.volume_pct = QLabel("80%")
        self.volume_pct.setObjectName("playerVolumePct")
        self.volume_pct.setFont(QFont("Consolas", 8))
        self.volume_pct.setFixedWidth(28)
        self.volume_pct.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        layout.addWidget(self.volume_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.volume_slider, 1, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.volume_pct, alignment=Qt.AlignmentFlag.AlignVCenter)

    def _on_value_changed(self, value: int):
        if value > 0:
            self._last_nonzero = value
        self.volume_pct.setText(f"{value}%")

    def _toggle_mute(self):
        if self.volume_slider.value() > 0:
            self._last_nonzero = self.volume_slider.value()
            self.volume_slider.setValue(0)
        else:
            self.volume_slider.setValue(max(10, self._last_nonzero))

    def wheelEvent(self, event: QWheelEvent):
        self.volume_slider.wheelEvent(event)

    def set_colors(self, accent: str, muted: str):
        self.volume_slider.set_colors(accent, muted)


class HeaderToolbar:
    """Full-width bottom media player bar holding track info, centered
    transport + compact seek bar, and volume/tools."""

    def __init__(self, parent):
        self.parent = parent
        self.toolbar = QFrame()
        self.toolbar.setObjectName("playerBar")
        self.toolbar.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self._icon_size = QSize(18, 18)
        self._hero_icon_size = QSize(20, 20)
        self._progress_slot_layout = None
        self._track_info_layout = None
        self._controls_divider = None

        self._setup()

    def _make_icon_button(self, icon_name, tooltip, callback, size=34, icon_size=None, obj_name="playerIconBtn"):
        btn = QToolButton()
        btn.setObjectName(obj_name)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setIcon(self.icon(icon_name, size=(icon_size or self._icon_size).width()))
        btn.setIconSize(icon_size or self._icon_size)
        btn.setFixedSize(size, size)
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if callback is not None:
            btn.clicked.connect(callback)
        return btn

    def _setup(self):
        root = QVBoxLayout(self.toolbar)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Row 1: Progress / spectrum bar aligned flush with the controls below
        self._progress_slot = QWidget()
        self._progress_slot.setObjectName("playerProgressSlot")
        self._progress_slot_layout = QHBoxLayout(self._progress_slot)
        self._progress_slot_layout.setContentsMargins(0, 0, 0, 0)
        self._progress_slot_layout.setSpacing(0)
        root.addWidget(self._progress_slot)

        # Row 2: 3-column aligned controls row (Track Info | Transport | Animated Volume)
        controls_row = QWidget()
        controls_row.setObjectName("playerControlsRow")
        grid = QGridLayout(controls_row)
        grid.setContentsMargins(16, 4, 16, 10)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(0)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 0)
        grid.setColumnStretch(2, 1)

        # Left zone: Now Playing (dashboard cover/title/artist get docked here)
        self._track_info_container = QWidget()
        self._track_info_container.setObjectName("playerTrackInfo")
        self._track_info_container.setMinimumWidth(140)
        self._track_info_container.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        self._track_info_layout = QHBoxLayout(self._track_info_container)
        self._track_info_layout.setContentsMargins(0, 0, 0, 0)
        self._track_info_layout.setSpacing(12)

        # Fallback logo placeholder shown until dashboard widgets attach
        self._logo_label = QLabel()
        self._logo_label.setFixedSize(44, 44)
        self._logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_pixmap = high_quality_cover_pixmap(
            app_logo_path(),
            30,
            30,
            dpr=self._logo_label.devicePixelRatioF(),
        )
        if not logo_pixmap.isNull():
            self._logo_label.setPixmap(logo_pixmap)
        else:
            self._logo_label.setText("N")
            self._logo_label.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        self._track_info_layout.addWidget(self._logo_label)
        grid.addWidget(
            self._track_info_container,
            0, 0,
            alignment=Qt.AlignmentFlag.AlignVCenter,
        )

        # Center zone: Transport controls on top, VLC-style ascending volume meter
        # directly underneath matching the exact width of the transport buttons
        transport = QWidget()
        transport.setObjectName("playerTransport")
        transport_stack = QVBoxLayout(transport)
        transport_stack.setContentsMargins(0, 0, 0, 0)
        transport_stack.setSpacing(3)

        buttons_row = QWidget()
        buttons_row.setObjectName("playerTransportButtons")
        transport_layout = QHBoxLayout(buttons_row)
        transport_layout.setContentsMargins(0, 0, 0, 0)
        transport_layout.setSpacing(6)

        self.shuffle_btn = self._make_icon_button(
            "media-playlist-shuffle.png",
            "Shuffle: Off",
            self.parent.toggle_shuffle,
            size=32,
        )
        self.prev_btn = self._make_icon_button(
            "media-skip-backward-6.png",
            "Previous Song",
            self.parent.prev_song,
            size=32,
        )
        self.play_btn = _AnimatedPlayButton(buttons_row)
        self.play_btn.setIcon(self.icon("play.png", size=18))
        self.play_btn.clicked.connect(self.parent.toggle_playback)
        self.next_btn = self._make_icon_button(
            "media-skip-forward-6.png",
            "Next Song",
            self.parent.next_song,
            size=32,
        )
        self.repeat_btn = self._make_icon_button(
            "media-playlist-repeat.png",
            "Repeat: Off",
            self.parent.toggle_repeat,
            size=32,
        )
        self.stop_btn = self._make_icon_button(
            "stop.png",
            "Stop",
            self.parent.stop_playback,
            size=32,
            icon_size=QSize(15, 15),
        )

        transport_layout.addWidget(self.shuffle_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addWidget(self.prev_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addSpacing(2)
        transport_layout.addWidget(self.play_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addSpacing(2)
        transport_layout.addWidget(self.next_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addWidget(self.repeat_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addWidget(self.stop_btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.volume_btn = self._make_icon_button(
            "audio-volume-high.png",
            "Mute / Unmute",
            None,
            size=22,
            icon_size=QSize(15, 15),
        )
        self.volume_control = _VolumeRow(
            self.volume_btn,
            self.parent.change_volume,
            parent=transport,
        )
        self.volume_slider = self.volume_control.volume_slider

        transport_stack.addWidget(buttons_row)
        transport_stack.addWidget(self.volume_control)
        grid.addWidget(
            transport,
            0, 1,
            alignment=Qt.AlignmentFlag.AlignCenter,
        )

        # Symmetrical right spacer so the centered transport + volume stack stays dead-center
        right = QWidget()
        right.setObjectName("playerRightControls")
        grid.addWidget(right, 0, 2)

        root.addWidget(controls_row)

    def attach_dashboard_widgets(self, dashboard):
        """Dock the dashboard's progress bar into Row 1 (flush with the panel
        edges) and track info into Row 2's left zone."""
        # Move progress bar into Row 1, aligned edge-to-edge with Row 2
        progress_frame = dashboard.progress_frame
        prog_layout = progress_frame.layout()
        if prog_layout is not None:
            prog_layout.setContentsMargins(16, 6, 16, 2)
            prog_layout.setSpacing(10)
        progress_frame.setMaximumHeight(42)
        progress_frame.setMinimumHeight(38)
        dashboard.progress_slider.setFixedHeight(32)
        dashboard.current_time.setFont(QFont("Segoe UI", 9))
        dashboard.total_time.setFont(QFont("Segoe UI", 9))
        dashboard.current_time.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        dashboard.total_time.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        dashboard.current_time.setFixedWidth(46)
        dashboard.total_time.setFixedWidth(46)
        self._progress_slot_layout.addWidget(progress_frame)
        progress_frame.show()

        # Replace placeholder logo with the live cover/title/artist widgets
        if self._logo_label is not None:
            self._track_info_layout.removeWidget(self._logo_label)
            self._logo_label.deleteLater()
            self._logo_label = None

        dashboard.cover_label.setFixedSize(44, 44)
        dashboard.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_logo = high_quality_cover_pixmap(
            app_logo_path(),
            30,
            30,
            dpr=dashboard.cover_label.devicePixelRatioF(),
        )
        if not idle_logo.isNull():
            dashboard.cover_label.setPixmap(idle_logo)

        dashboard.title_label.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        dashboard.artist_label.setFont(QFont("Segoe UI", 9))

        details = QWidget()
        details.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        details_layout = QVBoxLayout(details)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.setSpacing(2)
        details_layout.addWidget(dashboard.title_label)
        details_layout.addWidget(dashboard.artist_label)

        self._track_info_layout.addWidget(
            dashboard.cover_label,
            alignment=Qt.AlignmentFlag.AlignVCenter,
        )
        self._track_info_layout.addWidget(
            details,
            1,
            alignment=Qt.AlignmentFlag.AlignVCenter,
        )

        dashboard.mark_player_bar_attached()

    def _toggle_recording(self):
        if hasattr(self.parent, "toggle_recording"):
            self.parent.toggle_recording()

    def get_toolbar(self):
        return self.toolbar

    def icon(self, filename, size=None):
        path = resource_path(f"assets/icons/{filename}")
        dim = int(size or self._icon_size.width())
        return high_quality_icon(
            path,
            dim,
            dim,
            dpr=self.toolbar.devicePixelRatioF(),
        )

    def set_play_icon(self, icon):
        self.play_btn.setIcon(icon)

    def set_playing_state(self, playing: bool):
        if hasattr(self.play_btn, "set_playing"):
            self.play_btn.set_playing(playing)

    def set_play_beat_level(self, level: float):
        if hasattr(self.play_btn, "set_beat_level"):
            self.play_btn.set_beat_level(level)

    def set_volume_icon(self, icon):
        self.volume_btn.setIcon(icon)

    def apply_theme(self, theme):
        if hasattr(self, "volume_control"):
            self.volume_control.set_colors(
                theme["accent"],
                theme["text_secondary"],
            )
        if hasattr(self.play_btn, "set_dark_mode"):
            self.play_btn.set_dark_mode(QColor(theme["accent"]).lightness() > 140)

    def set_video_mode(self, is_video: bool):
        """Update player bar controls for video vs audio mode."""
        pass

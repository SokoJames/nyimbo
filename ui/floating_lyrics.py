from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QApplication
from PyQt6.QtCore import Qt, QTimer, QRect
from PyQt6.QtGui import QFont, QGuiApplication


class FloatingLyrics(QWidget):
    def __init__(self, parent=None):
        super().__init__(None)
        self.parent = parent
        self.drag_pos = None
        self._current_is_dark_text = False  # tracks current text color mode
        self._locked_center = None  # anchor point that stays fixed across resizes
        self.setup_ui()
        self.hide()

        # Timer that periodically samples what's behind the widget and
        # switches text color between white/black for readability.
        self.bg_timer = QTimer(self)
        self.bg_timer.setInterval(500)  # check twice a second
        self.bg_timer.timeout.connect(self._update_text_color_for_background)
        self.bg_timer.start()

    def setup_ui(self):
        self.setWindowTitle("Nyimbo")
        self.setMinimumSize(300, 60)
        self.resize(600, 100)
        # NOTE: Qt.Tool was removed. Tool windows are treated by the window
        # manager as transient children of the parent window, so when the
        # main window is minimized the WM also minimizes the floating
        # widget - and WindowStaysOnTopHint cannot override an explicit
        # WindowMinimized state. This only manifests in the packaged build
        # because the WM ordering / timing differs from running from source.
        # Qt.Window makes this a proper top-level peer; WindowDoesNotAcceptFocus
        # preserves the "don't steal keyboard focus" behaviour that Tool gave us.
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Window |
            Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 5, 20, 5)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lyrics_label = QLabel("")
        self.lyrics_label.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
        self.lyrics_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lyrics_label.setWordWrap(True)
        self.lyrics_label.setMinimumHeight(50)

        # Text-shadow keeps the label legible on any background while the
        # color itself still adapts (white text / black text) below.
        self._apply_text_style(dark_text=False)

        layout.addWidget(self.lyrics_label)

    # ---------- lifecycle ----------

    def showEvent(self, event):
        """Some WMs re-minimize Tool-style top-level windows whenever the
        parent window is minimized, even after .show() is called. Force
        the window out of the minimized state every time it becomes
        visible so it actually renders in the packaged build."""
        super().showEvent(event)
        self.setWindowState(
            (self.windowState() & ~Qt.WindowState.WindowMinimized)
            | Qt.WindowState.WindowActive
        )
        self.raise_()

    def _force_show_unminimized(self):
        """Public helper - call this after MainWindow.showMinimized() from
        a QTimer.singleShot(0, ...) so the WM has processed the parent's
        minimize before we try to re-show the widget."""
        self.show()
        self.setWindowState(
            (self.windowState() & ~Qt.WindowState.WindowMinimized)
            | Qt.WindowState.WindowActive
        )
        self.raise_()

    # ---------- text styling ----------

    def _apply_text_style(self, dark_text: bool):
        """Switch label color, adding an outline-ish shadow so it stays
        readable even mid-transition or on busy backgrounds."""
        if dark_text:
            color = "black"
            shadow = "rgba(255, 255, 255, 180)"
        else:
            color = "white"
            shadow = "rgba(0, 0, 0, 180)"

        self.lyrics_label.setStyleSheet(f"""
            QLabel {{
                color: {color};
                background: transparent;
            }}
        """)

        # A simple text-shadow via rich text isn't supported by QLabel's
        # stylesheet text-shadow property reliably, so we fake an outline
        # using QGraphicsDropShadowEffect instead.
        from PyQt6.QtWidgets import QGraphicsDropShadowEffect
        from PyQt6.QtGui import QColor
        effect = QGraphicsDropShadowEffect(self.lyrics_label)
        effect.setBlurRadius(6)
        effect.setOffset(0, 0)
        effect.setColor(QColor(shadow))
        self.lyrics_label.setGraphicsEffect(effect)

        self._current_is_dark_text = dark_text

    def _update_text_color_for_background(self):
        """Grab the screen pixels currently behind this widget and decide
        whether black or white text reads better on top of them."""
        if not self.isVisible():
            return

        screen = QGuiApplication.screenAt(self.geometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return

        geo = self.geometry()
        # grabWindow(0, ...) grabs the composited desktop; since our own
        # background is fully transparent, this samples what's underneath.
        # NOTE: this only works under X11/XWayland. On native Wayland this
        # call returns a null pixmap and we simply no-op below, which is
        # why launching the app with QT_QPA_PLATFORM=xcb (see build.sh) is
        # required for this feature to function at all.
        try:
            pixmap = screen.grabWindow(0, geo.x(), geo.y(), geo.width(), geo.height())
        except Exception:
            return
        if pixmap.isNull():
            return

        image = pixmap.toImage()
        # Downscale for a fast average-brightness estimate.
        small = image.scaled(16, 16, Qt.AspectRatioMode.IgnoreAspectRatio,
                              Qt.TransformationMode.FastTransformation)

        total_luminance = 0
        count = 0
        for y in range(small.height()):
            for x in range(small.width()):
                pixel = small.pixelColor(x, y)
                r, g, b = pixel.red(), pixel.green(), pixel.blue()
                luminance = 0.299 * r + 0.587 * g + 0.114 * b
                total_luminance += luminance
                count += 1

        if count == 0:
            return

        avg_luminance = total_luminance / count
        should_be_dark = avg_luminance > 180  # bright/white-ish background

        if should_be_dark != self._current_is_dark_text:
            self._apply_text_style(dark_text=should_be_dark)

    # ---------- lyrics updates ----------

    def update_lyrics(self, current_text, previous_text="", next_text=""):
        if current_text:
            self.lyrics_label.setText(current_text)
            self._resize_within_bounds()

    def update_progress(self, progress):
        pass

    # ---------- keep the widget inside the screen border ----------

    def _resize_within_bounds(self):
        """Resize to fit the text, but never exceed the current screen's
        available geometry. Crucially, the widget's CENTER point is kept
        fixed across resizes, so when lyric text changes length the box
        grows/shrinks in place instead of visibly drifting left/right or
        up/down. The only time the position itself changes is if the
        resize would otherwise push an edge off-screen."""
        screen = QGuiApplication.screenAt(self.geometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        available: QRect = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

        # Anchor: wherever the user last dragged it to (or its current
        # position, the first time this runs).
        anchor_center = self._locked_center if self._locked_center is not None else self.geometry().center()

        # Cap the label's width so wordWrap actually wraps instead of the
        # window growing past the screen edge.
        max_width = min(1000, available.width() - 40)
        self.lyrics_label.setMaximumWidth(max_width)

        self.adjustSize()

        # Clamp size itself to the available screen area.
        new_width = min(self.width(), available.width())
        new_height = min(self.height(), available.height())
        if (new_width, new_height) != (self.width(), self.height()):
            self.resize(new_width, new_height)

        # Re-center on the anchor point instead of leaving the old
        # top-left corner in place (that's what caused the drift).
        new_rect = self.geometry()
        new_rect.moveCenter(anchor_center)
        self.setGeometry(new_rect)

        self._clamp_position_to_screen(available)

        # Lock in the (possibly clamped) center as the new anchor so the
        # next resize keeps this exact spot.
        self._locked_center = self.geometry().center()

    def _clamp_position_to_screen(self, available: QRect = None):
        if available is None:
            screen = QGuiApplication.screenAt(self.geometry().center())
            if screen is None:
                screen = QApplication.primaryScreen()
            available = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

        geo = self.geometry()
        x = geo.x()
        y = geo.y()

        if x < available.left():
            x = available.left()
        if y < available.top():
            y = available.top()
        if x + geo.width() > available.right():
            x = available.right() - geo.width()
        if y + geo.height() > available.bottom():
            y = available.bottom() - geo.height()

        self.move(x, y)

    # ---------- dragging ----------

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            new_pos = event.globalPosition().toPoint() - self.drag_pos
            self.move(new_pos)
            self._clamp_position_to_screen()
            # Keep the anchor in sync live, so if a lyric update lands
            # mid-drag it doesn't snap back to the old spot.
            self._locked_center = self.geometry().center()
            event.accept()

    def mouseReleaseEvent(self, event):
        if self.drag_pos is not None:
            self.drag_pos = None
            # Lock this as the fixed position: future resizes (new lyric
            # lines, longer/shorter text, etc.) will anchor to this exact
            # center instead of drifting.
            self._locked_center = self.geometry().center()

    def mouseDoubleClickEvent(self, event):
        self.hide()
        if self.parent:
            self.parent.showNormal()
            self.parent.activateWindow()
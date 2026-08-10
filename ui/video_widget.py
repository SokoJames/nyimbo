from PyQt6.QtWidgets import QWidget, QLabel, QVBoxLayout
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPixmap, QPainter, QColor, QFont
from core.utils import resource_path


class VideoCaptionOverlay(QWidget):
    """Single-line caption overlay for video playback - styled like a
    standard video subtitle/caption bar (one current line, centered near the
    bottom), not the previous/current/next lyric stack used in the main
    lyrics panel.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.current_text = ""
        self._opacity = 0.0
        self._fade_timer = QTimer()
        self._fade_timer.timeout.connect(self._update_fade)
        self._fade_timer.setInterval(16)  # ~60fps

    def set_caption(self, text):
        """Update the caption text, with a quick fade-in on change."""
        text = text or ""
        if text != self.current_text:
            self.current_text = text
            self._opacity = 0.0 if text else 1.0
            if text:
                self._fade_timer.start()
            self.update()

    def _update_fade(self):
        if self._opacity < 1.0:
            self._opacity = min(1.0, self._opacity + 0.15)
            self.update()
        else:
            self._fade_timer.stop()

    def paintEvent(self, event):
        """Draw a single caption line - plain text (no background bar), with
        a dark outline around the glyphs so it stays readable over any video
        content instead of relying on a background box."""
        if not self.current_text:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        font = QFont("Segoe UI", 18, QFont.Weight.Bold)
        painter.setFont(font)
        fm = painter.fontMetrics()

        max_text_width = max(40, self.width() - 80)
        text = self.current_text
        if fm.horizontalAdvance(text) > max_text_width:
            text = fm.elidedText(text, Qt.TextElideMode.ElideRight, max_text_width)

        bottom_margin = 32
        text_rect = self.rect().adjusted(20, 0, -20, -bottom_margin)

        outline_alpha = int(220 * self._opacity)
        fill_alpha = int(255 * self._opacity)

        # Outline: draw the text offset in every direction in dark, then the
        # real text in white on top - a classic subtitle look without a box.
        painter.setPen(QColor(0, 0, 0, outline_alpha))
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1)):
            painter.drawText(text_rect.translated(dx, dy),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, text)

        painter.setPen(QColor(255, 255, 255, fill_alpha))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignHCenter |
                       Qt.AlignmentFlag.AlignBottom, text)


class VideoWidget(QWidget):
    """Widget for displaying video with lyrics overlay."""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("videoWidget")
        self.setMinimumSize(320, 180)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        # Video display label
        self.video_label = QLabel()
        self.video_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video_label.setStyleSheet("background-color: black;")
        self.video_label.setMinimumSize(320, 180)
        layout.addWidget(self.video_label)
        
        # Single-line caption overlay (standard subtitle style)
        self.lyrics_overlay = VideoCaptionOverlay(self.video_label)
        # NOTE: use .rect() (local 0,0,w,h), not .geometry() (position in the
        # *parent's* coordinate space). lyrics_overlay is a child of
        # video_label, so geometry() was placing it using the wrong
        # coordinate frame - it happened to look okay only because margins
        # were 0, but was never actually correct, and could end up
        # mis-sized/mis-positioned so the subtitles never showed.
        self.lyrics_overlay.setGeometry(self.video_label.rect())
        self.lyrics_overlay.raise_()

        self.original_pixmap = None
        
    def resizeEvent(self, event):
        """Keep lyrics overlay sized to match video label."""
        super().resizeEvent(event)
        self.lyrics_overlay.setGeometry(self.video_label.rect())
        self.lyrics_overlay.raise_()
    
    def set_frame(self, pixmap):
        """Display a video frame."""
        if pixmap and not pixmap.isNull():
            # Scale to fit while maintaining aspect ratio
            scaled = pixmap.scaled(
                self.video_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            self.video_label.setPixmap(scaled)
            self.original_pixmap = pixmap
            self.lyrics_overlay.raise_()
    
    def update_lyrics(self, current_text, next_text=""):
        """Update the on-video caption (single current line - next_text is
        accepted for backward compatibility but no longer displayed, to
        match standard video subtitle/caption behavior rather than the
        previous/current/next lyric stack used elsewhere in the app)."""
        self.lyrics_overlay.set_caption(current_text)
    
    def clear(self):
        """Clear video display."""
        self.video_label.clear()
        self.video_label.setStyleSheet("background-color: black;")
        self.original_pixmap = None
        self.lyrics_overlay.current_text = ""
        self.lyrics_overlay.update()
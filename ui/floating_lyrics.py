import sys
from PyQt6.QtCore import Qt, QPoint
from PyQt6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QHBoxLayout, QPushButton,
    QGraphicsDropShadowEffect
)
from PyQt6.QtGui import QFont, QFontMetrics, QColor


class FloatingLyrics(QWidget):
    """
    Floating overlay window for lyrics display.
    Uses dynamic font metrics to perfectly fit long lyrics, paired with 
    modern semi-transparent overlay styling.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.drag_position = QPoint()
        self._init_ui()

    def _init_ui(self):
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # Main Layout
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(12, 12, 12, 12)

        # Main Card Overlay
        self.container = QWidget(self)
        self.container.setStyleSheet("""
            QWidget {
                background-color: rgba(15, 15, 20, 0.88);
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 16px;
            }
        """)
        
        # Soft Drop Shadow for float effect
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(25)
        shadow.setColor(QColor(0, 0, 0, 160))
        shadow.setOffset(0, 8)
        self.container.setGraphicsEffect(shadow)

        container_layout = QVBoxLayout(self.container)
        container_layout.setContentsMargins(16, 12, 16, 16)

        # Header bar
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        
        self.title_label = QLabel("LYRICS", self.container)
        self.title_label.setStyleSheet("""
            color: rgba(255, 255, 255, 0.4);
            font-size: 10px;
            font-weight: bold;
            letter-spacing: 1.5px;
            border: none;
            background: transparent;
        """)
        header_layout.addWidget(self.title_label)
        header_layout.addStretch()

        self.btn_close = QPushButton("✕", self.container)
        self.btn_close.setFixedSize(22, 22)
        self.btn_close.setStyleSheet("""
            QPushButton {
                color: rgba(255, 255, 255, 0.5);
                background-color: rgba(255, 255, 255, 0.05);
                border: none;
                border-radius: 11px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover {
                color: #ffffff;
                background-color: rgba(235, 50, 50, 0.8);
            }
        """)
        self.btn_close.clicked.connect(self.hide)
        header_layout.addWidget(self.btn_close)

        container_layout.addLayout(header_layout)

        # Main Lyric Label
        self.lyric_label = QLabel("...", self.container)
        self.lyric_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lyric_label.setWordWrap(True)
        self.lyric_label.setTextFormat(Qt.TextFormat.RichText)
        self.lyric_label.setStyleSheet("border: none; background: transparent; padding: 4px;")
        
        container_layout.addWidget(self.lyric_label)
        self.layout.addWidget(self.container)

        self.setMinimumWidth(400)
        self.resize(540, 130)

    def _get_fitted_font_size(self, text: str, max_width: int, max_height: int) -> int:
        """
        Uses QFontMetrics to calculate the largest font size that perfectly 
        fits the text inside the window without overflowing.
        """
        target_width = max_width - 60
        target_height = max_height - 50

        for size in range(20, 8, -1):
            font = QFont("Segoe UI", size, QFont.Weight.Bold)
            metrics = QFontMetrics(font)
            rect = metrics.boundingRect(
                0, 0, target_width, 2000, 
                Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter, 
                text
            )
            if rect.height() <= target_height:
                return size
        return 9

    def set_text(self, text: str):
        """Direct static update using dynamic pixel fitting."""
        clean_text = str(text).strip() if text else "..."
        
        # Determine optimal height based on character volume
        length = len(clean_text)
        if length < 40:
            new_height = 120
        elif length < 90:
            new_height = 140
        elif length < 160:
            new_height = 170
        else:
            new_height = 210

        self.resize(self.width(), new_height)

        # Calculate exact fitted font size
        font_size = self._get_fitted_font_size(clean_text, self.width(), new_height)
        
        formatted_html = f"""
        <div style='
            color: #ffffff; 
            font-family: "Segoe UI", sans-serif;
            font-size: {font_size}px; 
            font-weight: 700;
            line-height: 1.3;
            text-align: center;'>
            {clean_text}
        </div>
        """
        self.lyric_label.setText(formatted_html)

    def update_lyric_text(self, text: str):
        """Alias method for set_text."""
        self.set_text(text)

    def update_lyrics(self, current: str = "", prev: str = "", nxt: str = ""):
        """
        Displays 3-line contextual lyrics with Spotify-style fading 
        for previous and upcoming lines.
        """
        if prev or nxt:
            combined_len = len(prev) + len(current) + len(nxt)
            new_height = 160 if combined_len < 100 else 220
            self.resize(self.width(), new_height)

            font_size = self._get_fitted_font_size(current, self.width(), new_height)
            sub_size = max(font_size - 3, 9)

            html = "<div style='font-family: \"Segoe UI\", sans-serif; text-align: center; line-height: 1.3;'>"
            if prev:
                html += f"<div style='color: rgba(255, 255, 255, 0.35); font-size: {sub_size}px; font-weight: 500; margin-bottom: 4px;'>{prev}</div>"
            
            html += f"<div style='color: #ffffff; font-size: {font_size}px; font-weight: 700;'>{current if current else '...'}</div>"
            
            if nxt:
                html += f"<div style='color: rgba(255, 255, 255, 0.35); font-size: {sub_size}px; font-weight: 500; margin-top: 4px;'>{nxt}</div>"
            
            html += "</div>"
            self.lyric_label.setText(html)
        else:
            self.set_text(current)

    # Window Drag Controls
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and not self.drag_position.isNull():
            self.move(event.globalPosition().toPoint() - self.drag_position)
            event.accept()

    def mouseReleaseEvent(self, event):
        self.drag_position = QPoint()
        event.accept()
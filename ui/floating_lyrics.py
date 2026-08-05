from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt6.QtCore import Qt, QPoint
from PyQt6.QtGui import QFont


class FloatingLyrics(QWidget):
    def __init__(self, parent=None):
        super().__init__(None)
        self.parent = parent
        self.drag_pos = None
        
        self.setup_ui()
        self.hide()
    
    def setup_ui(self):
        self.setWindowTitle("Nyimbo")
        self.setMinimumSize(300, 60)
        self.resize(600, 100)
        
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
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
        self.lyrics_label.setStyleSheet("color: white; background: transparent;")
        layout.addWidget(self.lyrics_label)
    
    def update_lyrics(self, current_text, previous_text="", next_text=""):
        if current_text:
            self.lyrics_label.setText(current_text)
            self.adjustSize()
    
    def update_progress(self, progress):
        pass
    
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
    
    def mouseMoveEvent(self, event):
        if self.drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_pos)
            event.accept()
    
    def mouseReleaseEvent(self, event):
        if self.drag_pos is not None:
            self.drag_pos = None
    
    def mouseDoubleClickEvent(self, event):
        self.hide()
        if self.parent:
            self.parent.showNormal()
            self.parent.activateWindow()
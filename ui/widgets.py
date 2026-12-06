from PyQt6.QtWidgets import QLabel, QComboBox, QPushButton, QHBoxLayout, QWidget
from PyQt6.QtCore import Qt

class ControlBar(QWidget):
    def __init__(self, on_theme_change, on_font_change, on_close):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        
        self.file_label = QLabel("Drop audio file here")
        self.file_label.setStyleSheet("font-size: 11px; opacity: 0.7;")
        
        from config.themes import get_theme_names
        from config.fonts import get_font_names
        
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(get_theme_names())
        self.theme_combo.currentTextChanged.connect(on_theme_change)
        self.theme_combo.setFixedWidth(100)
        
        self.font_combo = QComboBox()
        self.font_combo.addItems(get_font_names())
        self.font_combo.setCurrentText("Medium")
        self.font_combo.currentTextChanged.connect(on_font_change)
        self.font_combo.setFixedWidth(100)
        
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(28, 28)
        close_btn.clicked.connect(on_close)
        close_btn.setStyleSheet("""
            QPushButton {
                background: transparent; border: none; font-size: 16px;
            }
            QPushButton:hover {
                background: rgba(128,128,128,0.2); border-radius: 14px;
            }
        """)
        
        layout.addWidget(self.file_label)
        layout.addStretch()
        layout.addWidget(self.theme_combo)
        layout.addWidget(self.font_combo)
        layout.addWidget(close_btn)
    
    def set_file_name(self, name: str):
        self.file_label.setText(f"🎵 {name}")

class LyricsDisplay(QLabel):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumHeight(160)
        self.setText("🎵 Drop an audio file to begin\n\nSpace = Play/Pause  |  ← → = Seek\nEsc = Close")
    
    def show_lyrics(self, current: str, previous: str = None, next_line: str = None, 
                    text_color: str = "#fff", dim_color: str = "#666"):
        lines = []
        
        if previous:
            lines.append(f'<span style="color: {dim_color}; font-size: 16px;">{previous}</span>')
        else:
            lines.append('<span style="font-size: 16px;">&nbsp;</span>')
        
        lines.append(f'<span style="color: {text_color}; font-size: 26px; font-weight: bold;">{current}</span>')
        
        if next_line:
            lines.append(f'<span style="color: {dim_color}; font-size: 16px;">{next_line}</span>')
        else:
            lines.append('<span style="font-size: 16px;">&nbsp;</span>')
        
        self.setText('<br>'.join(lines))
    
    def show_no_lyrics(self, song_name: str):
        self.setText(f"♪ {song_name}\n\nNo synced lyrics found")
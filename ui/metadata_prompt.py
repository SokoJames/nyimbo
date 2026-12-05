from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QMessageBox
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from config.themes import get_theme


class MetadataPrompt(QDialog):
    """Dialog to prompt user for correct artist/title before searching lyrics."""
    
    def __init__(self, parent, file_path, guessed_artist, guessed_title):
        super().__init__(parent)
        self.file_path = file_path
        self.artist = guessed_artist
        self.title = guessed_title
        self.accepted = False
        self.sync_requested = False
        self.imported_lyrics = None
        
        self._setup_ui()
        self._apply_theme()
    
    def _setup_ui(self):
        self.setWindowTitle("Lyrics Not Found")
        self.setMinimumSize(620, 250)
        self.setModal(True)
        
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # Header
        header = QLabel("Lyrics Not Found")
        header.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(header)
        
        # Info
        import os
        file_name = os.path.basename(self.file_path)
        info = QLabel(f"Could not find lyrics for:\n{file_name}\n\nPlease verify the artist and title to search again:")
        info.setWordWrap(True)
        info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(info)
        
        # Artist
        artist_layout = QHBoxLayout()
        artist_layout.addWidget(QLabel("Artist:"))
        self.artist_edit = QLineEdit()
        self.artist_edit.setText(self.artist)
        self.artist_edit.setPlaceholderText("Artist name")
        artist_layout.addWidget(self.artist_edit)
        layout.addLayout(artist_layout)
        
        # Title
        title_layout = QHBoxLayout()
        title_layout.addWidget(QLabel("Title:"))
        self.title_edit = QLineEdit()
        self.title_edit.setText(self.title)
        self.title_edit.setPlaceholderText("Song title")
        title_layout.addWidget(self.title_edit)
        layout.addLayout(title_layout)
        
        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        
        self.search_btn = QPushButton("Search Again")
        self.search_btn.setObjectName("searchBtn")
        self.search_btn.clicked.connect(self._on_search)
        self.search_btn.setMinimumHeight(35)
        
        self.import_btn = QPushButton("Import LRC File...")
        self.import_btn.clicked.connect(self._on_import)
        self.import_btn.setMinimumHeight(35)
        
        self.sync_btn = QPushButton("Upload & Sync...")
        self.sync_btn.clicked.connect(self._on_sync)
        self.sync_btn.setMinimumHeight(35)

        self.skip_btn = QPushButton("Skip")
        self.skip_btn.clicked.connect(self.reject)
        self.skip_btn.setMinimumHeight(35)
        
        btn_layout.addWidget(self.search_btn)
        btn_layout.addWidget(self.import_btn)
        btn_layout.addWidget(self.sync_btn)
        btn_layout.addWidget(self.skip_btn)
        layout.addLayout(btn_layout)
    
    def _apply_theme(self):
        parent = self.parent()
        dark = parent.dark_mode if parent and hasattr(parent, "dark_mode") else True
        theme = get_theme("Dark" if dark else "Light")
        bg = theme["bg"]
        surface = theme["surface"]
        text = theme["text"]
        accent = theme["accent"]
        border = theme["border"]
        input_bg = theme["input_bg"]
        hover = theme["hover"]
        
        self.setStyleSheet(f"""
            QDialog, QMessageBox {{ background-color: {bg}; color: {text}; }}
            QLabel {{ color: {text}; background: transparent; }}
            QLineEdit {{ background-color: {input_bg}; color: {text}; border: 1px solid {border}; border-radius: 4px; padding: 8px 12px; font-size: 13px; }}
            QLineEdit:focus {{ border-color: {accent}; }}
            QPushButton {{ background-color: {surface}; color: {text}; border: 1px solid {border}; border-radius: 4px; padding: 8px 16px; font-size: 12px; }}
            QPushButton:hover {{ background-color: {hover}; }}
            #searchBtn {{ background-color: {accent}; color: white; border: none; font-weight: bold; }}
            #searchBtn:hover {{ opacity: 0.9; }}
        """)
    
    def _on_search(self):
        self.artist = self.artist_edit.text().strip()
        self.title = self.title_edit.text().strip()
        
        if not self.artist or not self.title:
            QMessageBox.warning(self, "Warning", "Please enter both artist and title.")
            return
        
        self.accepted = True
        self.accept()

    def _on_sync(self):
        self.sync_requested = True
        self.accept()
    
    def _on_import(self):
        from PyQt6.QtWidgets import QFileDialog
        import os
        
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Import LRC File",
            os.path.dirname(self.file_path),
            "Lyrics Files (*.lrc *.txt);;All Files (*)"
        )
        if file_path:
            try:
                with open(file_path, "r", encoding="utf-8-sig") as lyrics_file:
                    self.imported_lyrics = lyrics_file.read()
            except OSError as exc:
                QMessageBox.warning(self, "Could not read lyrics", str(exc))
                return
            self.accept()
    
    def get_artist_title(self):
        return self.artist, self.title
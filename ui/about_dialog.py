from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QPixmap, QDesktopServices
from PyQt6.QtCore import QUrl


class AboutPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(40, 30, 40, 30)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        layout.addStretch()
        
        # Logo
        logo_label = QLabel()
        logo_pixmap = QPixmap("assets/icons/logo.png")
        if not logo_pixmap.isNull():
            logo_label.setPixmap(logo_pixmap.scaled(80, 80, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(logo_label)
        
        # App Name
        name_label = QLabel("Nyimbo")
        name_label.setFont(QFont("Segoe UI", 28, QFont.Weight.Bold))
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(name_label)
        
        # Motto
        motto_label = QLabel("Know The Lyrics")
        motto_label.setFont(QFont("Segoe UI", 14))
        motto_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(motto_label)
        
        layout.addSpacing(10)
        
        # Version
        version_label = QLabel("Version 1.0.0")
        version_label.setFont(QFont("Segoe UI", 10))
        version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(version_label)
        
        layout.addSpacing(10)
        
        # Separator
        sep = QLabel()
        sep.setFixedHeight(1)
        sep.setMaximumWidth(300)
        layout.addWidget(sep, alignment=Qt.AlignmentFlag.AlignCenter)
        
        layout.addSpacing(5)
        
        # GitHub
        github_btn = QPushButton("github.com/sokojames/nyimbo")
        github_btn.setFont(QFont("Segoe UI", 10))
        github_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        github_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://github.com/sokojames/nyimbo")))
        layout.addWidget(github_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # Contribute
        contribute_label = QLabel("Contributions are welcome!")
        contribute_label.setFont(QFont("Segoe UI", 9))
        contribute_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(contribute_label)
        
        layout.addSpacing(15)
        
        # Links
        links_layout = QHBoxLayout()
        links_layout.setSpacing(25)
        links_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        authors_btn = QPushButton("Authors")
        authors_btn.setFont(QFont("Segoe UI", 10))
        authors_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        authors_btn.clicked.connect(self._show_authors)
        links_layout.addWidget(authors_btn)
        
        license_btn = QPushButton("License")
        license_btn.setFont(QFont("Segoe UI", 10))
        license_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        license_btn.clicked.connect(self._show_license)
        links_layout.addWidget(license_btn)
        
        credits_btn = QPushButton("Credits")
        credits_btn.setFont(QFont("Segoe UI", 10))
        credits_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        credits_btn.clicked.connect(self._show_credits)
        links_layout.addWidget(credits_btn)
        
        layout.addLayout(links_layout)
        
        layout.addStretch()
    
    def apply_theme(self):
        if self.parent and hasattr(self.parent, 'dark_mode'):
            dark = self.parent.dark_mode
        else:
            dark = True
        
        if dark:
            bg = "#1a1a1a"
            text = "#e0e0e0"
            btn_bg = "#2d2d2d"
            btn_text = "#e0e0e0"
            link_color = "#4CAF50"
        else:
            bg = "#f5f5f5"
            text = "#333333"
            btn_bg = "#e0e0e0"
            btn_text = "#333333"
            link_color = "#0078d4"
        
        self.setStyleSheet(f"""
            QWidget {{ background-color: {bg}; }}
            QLabel {{ color: {text}; background: transparent; }}
            QPushButton {{ 
                background-color: transparent; 
                color: {link_color}; 
                border: none; 
                text-decoration: underline;
                font-size: 10px;
                padding: 4px 8px;
            }}
            QPushButton:hover {{ opacity: 0.7; }}
        """)
    
    def _show_authors(self):
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.information(self, "Authors", "Nyimbo - Created by Soko James\nGitHub: @sokojames")
    
    def _show_license(self):
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.information(self, "License", "MIT License\n\nCopyright (c) 2024 Soko James")
    
    def _show_credits(self):
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.information(self, "Credits", "Built with PyQt6, Pygame, Mutagen\nIcons: Custom\nLyrics: LRCLIB")
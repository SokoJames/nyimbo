from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont


class CreditsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.setObjectName("aboutContent")
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # Built with section
        built_label = QLabel("Built with:")
        built_label.setObjectName("aboutSectionTitle")
        built_label.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        built_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(built_label)
        
        techs = [
            ("PyQt6", "https://www.riverbankcomputing.com/software/pyqt/"),
            ("miniaudio", "https://github.com/irmen/pyminiaudio"),
            ("sounddevice", "https://python-sounddevice.readthedocs.io/"),
            ("Mutagen", "https://mutagen.readthedocs.io/")
        ]
        
        for name, url in techs:
            link = self._create_link_label(name, url)
            layout.addWidget(link)
        
        layout.addSpacing(10)
        
        # Icons section
        icons_label = QLabel("Icons:")
        icons_label.setObjectName("aboutSectionTitle")
        icons_label.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        icons_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icons_label)
        
        icons_link = self._create_link_label("Open Icon Library", "https://sourceforge.net/projects/openiconlibrary/")
        layout.addWidget(icons_link)
        
        layout.addSpacing(10)
        
        # Lyrics section
        lyrics_label = QLabel("Lyrics:")
        lyrics_label.setObjectName("aboutSectionTitle")
        lyrics_label.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        lyrics_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(lyrics_label)
        
        lyrics_link = self._create_link_label("LRCLIB", "https://lrclib.net/")
        layout.addWidget(lyrics_link)
    
    def _get_accent_color(self):
        """Get accent color from theme"""
        if self.parent and hasattr(self.parent, 'parent') and hasattr(self.parent.parent, 'dark_mode'):
            from config.themes import get_theme
            theme_name = "Dark" if self.parent.parent.dark_mode else "Light"
            theme = get_theme(theme_name)
            return theme.get("accent", "#f0f0f0")
        return "#f0f0f0"
    
    def _create_link_label(self, text, url):
        """Create a clickable link label with theme color"""
        accent = self._get_accent_color()
        link = QLabel()
        link.setObjectName("aboutLink")
        link.setTextFormat(Qt.TextFormat.RichText)
        link.setText(
            f'<a href="{url}" style="color: {accent}; text-decoration: none; font-weight: normal;">{text}</a>'
        )
        link.setAlignment(Qt.AlignmentFlag.AlignCenter)
        link.setOpenExternalLinks(True)
        link.setCursor(Qt.CursorShape.PointingHandCursor)
        link.setStyleSheet(f"background: transparent; color: {accent};")
        return link
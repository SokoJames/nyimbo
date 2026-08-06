from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont


class AuthorsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.setObjectName("aboutContent")
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        author_label = QLabel("Nyimbo - Created by Soko James")
        author_label.setObjectName("aboutAuthorText")
        author_label.setFont(QFont("Segoe UI", 12))
        author_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(author_label)
        
        # Clickable GitHub link
        github_link = self._create_link_label("GitHub: @sokojames", "https://github.com/sokojames")
        layout.addWidget(github_link)
    
    def _get_accent_color(self):
        """Get accent color from theme"""
        if self.parent and hasattr(self.parent, 'parent') and hasattr(self.parent.parent, 'dark_mode'):
            from config.themes import get_theme
            theme_name = "Dark" if self.parent.parent.dark_mode else "Light"
            theme = get_theme(theme_name)
            return theme.get("accent", "#4CAF50")
        return "#4CAF50"
    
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
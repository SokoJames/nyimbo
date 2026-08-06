from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QPixmap, QDesktopServices, QIcon
from PyQt6.QtCore import QUrl
from core.utils import resource_path
import os


class AboutPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.setObjectName("aboutPage")
        self.main_layout = None
        self._setup_ui()
    
    def _setup_ui(self):
        # Remove existing layout if any
        if self.layout() is not None:
            old_layout = self.layout()
            self._clear_layout(old_layout)
            QWidget().setLayout(old_layout)
        
        # Create main layout
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setSpacing(10)
        self.main_layout.setContentsMargins(40, 30, 40, 30)
        self.main_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.main_layout.addStretch()
        
        # Logo
        logo_label = QLabel()
        logo_label.setObjectName("aboutLogo")
        logo_pixmap = QPixmap(resource_path("assets/icons/logo.png"))
        if not logo_pixmap.isNull():
            logo_label.setPixmap(logo_pixmap.scaled(80, 80, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.main_layout.addWidget(logo_label)
        
        # App Name
        name_label = QLabel("Nyimbo")
        name_label.setObjectName("aboutName")
        name_label.setFont(QFont("Segoe UI", 28, QFont.Weight.Bold))
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.main_layout.addWidget(name_label)
        
        # Motto
        motto_label = QLabel("Know The Lyrics")
        motto_label.setObjectName("aboutMotto")
        motto_label.setFont(QFont("Segoe UI", 14))
        motto_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.main_layout.addWidget(motto_label)
        
        self.main_layout.addSpacing(10)
        
        # Version
        version_label = QLabel("Version 1.0.0")
        version_label.setObjectName("aboutVersion")
        version_label.setFont(QFont("Segoe UI", 10))
        version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.main_layout.addWidget(version_label)
        
        self.main_layout.addSpacing(10)
        
        # Separator
        sep = QLabel()
        sep.setObjectName("aboutSeparator")
        sep.setFixedHeight(1)
        sep.setMaximumWidth(300)
        self.main_layout.addWidget(sep, alignment=Qt.AlignmentFlag.AlignCenter)
        
        self.main_layout.addSpacing(5)
        
        # GitHub
        github_btn = QPushButton("github.com/sokojames/nyimbo")
        github_btn.setObjectName("aboutGitHub")
        github_btn.setFont(QFont("Segoe UI", 10))
        github_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        github_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://github.com/sokojames/nyimbo")))
        self.main_layout.addWidget(github_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # Contribute
        contribute_label = QLabel("Contributions are welcome!")
        contribute_label.setObjectName("aboutContribute")
        contribute_label.setFont(QFont("Segoe UI", 9))
        contribute_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.main_layout.addWidget(contribute_label)
        
        self.main_layout.addSpacing(15)
        
        # Links
        links_layout = QHBoxLayout()
        links_layout.setSpacing(25)
        links_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        authors_btn = QPushButton("Authors")
        authors_btn.setObjectName("aboutAuthorsBtn")
        authors_btn.setFont(QFont("Segoe UI", 10))
        authors_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        authors_btn.clicked.connect(self._show_authors)
        links_layout.addWidget(authors_btn)
        
        license_btn = QPushButton("License")
        license_btn.setObjectName("aboutLicenseBtn")
        license_btn.setFont(QFont("Segoe UI", 10))
        license_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        license_btn.clicked.connect(self._show_license)
        links_layout.addWidget(license_btn)
        
        credits_btn = QPushButton("Credits")
        credits_btn.setObjectName("aboutCreditsBtn")
        credits_btn.setFont(QFont("Segoe UI", 10))
        credits_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        credits_btn.clicked.connect(self._show_credits)
        links_layout.addWidget(credits_btn)
        
        self.main_layout.addLayout(links_layout)
        
        self.main_layout.addStretch()
        
        # Apply theme if parent exists
        if self.parent:
            self.apply_theme()
    
    def apply_theme(self):
        """Apply theme - called by main window"""
        # Just force style update on this widget
        self.style().unpolish(self)
        self.style().polish(self)
    
    def _get_accent_color(self):
        """Get accent color from theme"""
        if self.parent and hasattr(self.parent, 'dark_mode'):
            from config.themes import get_theme
            theme_name = "Dark" if self.parent.dark_mode else "Light"
            theme = get_theme(theme_name)
            return theme.get("accent", "#4CAF50")
        return "#4CAF50"
    
    def _create_page(self, title, content_widget):
        """Create a page with back button and content"""
        # Clear main layout
        self._clear_layout(self.main_layout)
        
        # Top bar with back button
        top_layout = QHBoxLayout()
        top_layout.setContentsMargins(0, 0, 0, 0)
        back_btn = self._create_back_button()
        top_layout.addWidget(back_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        top_layout.addStretch()
        self.main_layout.addLayout(top_layout)
        
        # Content with scroll
        scroll = QScrollArea()
        scroll.setObjectName("aboutScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        content = QWidget()
        content.setObjectName("aboutContent")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(40, 10, 40, 20)
        content_layout.setSpacing(15)
        content_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        content_layout.addStretch()
        
        # Title
        title_label = QLabel(title)
        title_label.setObjectName("aboutTitle")
        title_label.setFont(QFont("Segoe UI", 18, QFont.Weight.Bold))
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(title_label)
        
        # Add the content
        content_layout.addWidget(content_widget)
        
        content_layout.addStretch()
        
        scroll.setWidget(content)
        self.main_layout.addWidget(scroll)
        
        # Apply theme
        self.apply_theme()
    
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
    
    def _show_authors(self):
        """Display authors page"""
        # Create authors content
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(10)
        content_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        author_label = QLabel("Nyimbo - Created by Soko James")
        author_label.setObjectName("aboutAuthorText")
        author_label.setFont(QFont("Segoe UI", 12))
        author_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(author_label)
        
        # Clickable GitHub link
        github_link = self._create_link_label("GitHub: @sokojames", "https://github.com/sokojames")
        content_layout.addWidget(github_link)
        
        self._create_page("Authors", content)
    
    def _show_license(self):
        """Display license page"""
        # Create license content
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(10)
        
        license_text = self._get_license_text()
        text_label = QLabel(license_text)
        text_label.setObjectName("aboutLicenseText")
        text_label.setFont(QFont("Courier New", 10))
        text_label.setWordWrap(True)
        text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        content_layout.addWidget(text_label)
        
        self._create_page("License", content)
    
    def _show_credits(self):
        """Display credits page"""
        # Create credits content
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(10)
        content_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # Built with section
        built_label = QLabel("Built with:")
        built_label.setObjectName("aboutSectionTitle")
        built_label.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        built_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(built_label)
        
        techs = [
            ("PyQt6", "https://www.riverbankcomputing.com/software/pyqt/"),
            ("Pygame", "https://www.pygame.org/"),
            ("Mutagen", "https://mutagen.readthedocs.io/")
        ]
        
        for name, url in techs:
            link = self._create_link_label(name, url)
            content_layout.addWidget(link)
        
        content_layout.addSpacing(10)
        
        # Icons section
        icons_label = QLabel("Icons:")
        icons_label.setObjectName("aboutSectionTitle")
        icons_label.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        icons_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(icons_label)
        
        icons_link = self._create_link_label("Open Icon Library", "https://sourceforge.net/projects/openiconlibrary/")
        content_layout.addWidget(icons_link)
        
        content_layout.addSpacing(10)
        
        # Lyrics section
        lyrics_label = QLabel("Lyrics:")
        lyrics_label.setObjectName("aboutSectionTitle")
        lyrics_label.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        lyrics_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(lyrics_label)
        
        lyrics_link = self._create_link_label("LRCLIB", "https://lrclib.net/")
        content_layout.addWidget(lyrics_link)
        
        self._create_page("Credits", content)
    
    def _create_back_button(self):
        """Create a standardized back button without hover effect"""
        back_btn = QPushButton()
        back_btn.setObjectName("aboutBackBtn")
        back_pixmap = QPixmap(resource_path("assets/icons/back.png"))
        if not back_pixmap.isNull():
            back_btn.setIcon(QIcon(back_pixmap))
            back_btn.setIconSize(back_pixmap.size().scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio))
        else:
            back_btn.setText("← Back")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.setFixedSize(30, 30)
        back_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: none;
                padding: 0px;
            }
        """)
        back_btn.clicked.connect(self._show_about)
        return back_btn
    
    def _show_about(self):
        """Restore the about page layout"""
        self._clear_layout(self.main_layout)
        self._setup_ui()
    
    def _clear_layout(self, layout):
        """Clear all widgets from a layout"""
        if layout is not None:
            while layout.count():
                item = layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()
                else:
                    sub_layout = item.layout()
                    if sub_layout is not None:
                        self._clear_layout(sub_layout)
    
    def _get_license_text(self):
        """Read LICENSE file from project root"""
        possible_paths = [
            resource_path("LICENSE"),
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "LICENSE"),
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "LICENSE"),
            "LICENSE",
            "LICENSE.txt",
        ]
        
        for path in possible_paths:
            try:
                if os.path.exists(path):
                    with open(path, 'r', encoding='utf-8') as f:
                        return f.read()
            except:
                continue
        
        return "ERROR: LICENSE file not found in the project directory."
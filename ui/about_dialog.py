from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QPixmap, QDesktopServices, QIcon
from PyQt6.QtCore import QUrl
from core.utils import (
    app_logo_path,
    get_app_version,
    high_quality_cover_pixmap,
    resource_path,
)
from ui.authors_page import AuthorsPage
from ui.license_page import LicensePage
from ui.credits_page import CreditsPage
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
        logo_pixmap = high_quality_cover_pixmap(
            app_logo_path(),
            80,
            80,
            dpr=logo_label.devicePixelRatioF(),
        )
        if not logo_pixmap.isNull():
            logo_label.setPixmap(logo_pixmap)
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
        version_label = QLabel(f"Version {get_app_version()}")
        version_label.setObjectName("aboutVersion")
        version_label.setFont(QFont("Segoe UI", 10))
        version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.main_layout.addWidget(version_label)

        if self.parent and hasattr(self.parent, "check_for_updates"):
            update_btn = QPushButton("Check for Updates")
            update_btn.setObjectName("aboutUpdatesBtn")
            update_btn.setFont(QFont("Segoe UI", 9))
            update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            update_btn.clicked.connect(lambda: self.parent.check_for_updates(manual=True))
            self.main_layout.addWidget(update_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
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
        
        # Set the content widget directly
        scroll.setWidget(content_widget)
        self.main_layout.addWidget(scroll)
        
        # Apply theme
        self.apply_theme()
    
    def _show_authors(self):
        """Display authors page"""
        authors_page = AuthorsPage(self)
        self._create_page("Authors", authors_page)
    
    def _show_license(self):
        """Display license page"""
        license_page = LicensePage(self)
        self._create_page("License", license_page)
    
    def _show_credits(self):
        """Display credits page"""
        credits_page = CreditsPage(self)
        self._create_page("Credits", credits_page)
    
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
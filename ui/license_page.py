from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from core.utils import resource_path
import os


class LicensePage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.setObjectName("aboutContent")
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        
        license_text = self._get_license_text()
        text_label = QLabel(license_text)
        text_label.setObjectName("aboutLicenseText")
        text_label.setFont(QFont("Courier New", 10))
        text_label.setWordWrap(True)
        text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(text_label)
    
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
            except OSError as e:
                print(f"Could not read license file '{path}': {e}")
                continue
        
        return "ERROR: LICENSE file not found in the project directory."
from PyQt6.QtGui import QFont

FONTS = {
    "Small": QFont("Segoe UI", 20, QFont.Weight.Normal),
    "Medium": QFont("Segoe UI", 26, QFont.Weight.Bold),
    "Large": QFont("Segoe UI", 32, QFont.Weight.Bold),
    "Extra Large": QFont("Segoe UI", 40, QFont.Weight.Bold),
}

def get_font(name: str = "Medium") -> QFont:
    return FONTS.get(name, FONTS["Medium"])

def get_font_names() -> list:
    return list(FONTS.keys())
from datetime import date, datetime
import io
import os
import sys

from PIL import Image
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon, QImage, QPixmap


def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


def get_app_version() -> str:
    """Read the application version from version.txt without hardcoding it."""
    candidates = [
        resource_path("version.txt"),
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "version.txt",
        ),
    ]
    for path in candidates:
        try:
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as handle:
                    version = handle.read().strip()
                if version:
                    return version.lstrip("vV")
        except OSError:
            continue
    return "0.0.0"


def is_holiday_season(current_date=None) -> bool:
    """Return True during the December-New Year holiday season (Dec 1 - Jan 5)."""
    if current_date is None:
        current_date = date.today()
    elif isinstance(current_date, datetime):
        current_date = current_date.date()
    return current_date.month == 12 or (
        current_date.month == 1 and current_date.day <= 5
    )


def app_logo_relative_path(current_date=None) -> str:
    """Return the relative path to the active app logo for the given date."""
    filename = "logo-holiday.png" if is_holiday_season(current_date) else "logo.png"
    return os.path.join("assets", "icons", filename)


def app_logo_path(current_date=None) -> str:
    """Resolve the active app logo path, falling back to logo.png if needed."""
    candidate = resource_path(app_logo_relative_path(current_date))
    if os.path.exists(candidate):
        return candidate
    return resource_path(os.path.join("assets", "icons", "logo.png"))


def _pil_to_qpixmap(pil_image: Image.Image, dpr: float = 1.0) -> QPixmap:
    rgba = pil_image.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimage = QImage(
        data,
        rgba.width,
        rgba.height,
        rgba.width * 4,
        QImage.Format.Format_RGBA8888,
    ).copy()
    pixmap = QPixmap.fromImage(qimage)
    if dpr > 1.0:
        pixmap.setDevicePixelRatio(dpr)
    return pixmap


def high_quality_cover_pixmap(
    source,
    width: int,
    height: int,
    dpr: float = 1.0,
    crop_square: bool = False,
) -> QPixmap:
    """Decode and downsample artwork with LANCZOS at device-pixel resolution."""
    scale = max(1.0, float(dpr or 1.0))
    target_w = max(1, round(width * scale))
    target_h = max(1, round(height * scale))

    pil_image = None
    try:
        if isinstance(source, (bytes, bytearray, memoryview)) and source:
            with Image.open(io.BytesIO(bytes(source))) as opened:
                pil_image = opened.copy()
        elif isinstance(source, str) and source and os.path.isfile(source):
            with Image.open(source) as opened:
                pil_image = opened.copy()
    except Exception:
        pil_image = None

    if pil_image is not None:
        try:
            src_w, src_h = pil_image.size
            if src_w > 0 and src_h > 0:
                if crop_square:
                    ratio = max(target_w / src_w, target_h / src_h)
                    resized_w = max(target_w, round(src_w * ratio))
                    resized_h = max(target_h, round(src_h * ratio))
                    resized = pil_image.resize(
                        (resized_w, resized_h), Image.Resampling.LANCZOS
                    )
                    left = max(0, (resized_w - target_w) // 2)
                    top = max(0, (resized_h - target_h) // 2)
                    cropped = resized.crop(
                        (left, top, left + target_w, top + target_h)
                    )
                    return _pil_to_qpixmap(cropped, scale)

                ratio = min(target_w / src_w, target_h / src_h)
                new_w = max(1, round(src_w * ratio))
                new_h = max(1, round(src_h * ratio))
                resized = pil_image.resize(
                    (new_w, new_h), Image.Resampling.LANCZOS
                )
                return _pil_to_qpixmap(resized, scale)
        except Exception:
            pass

    pixmap = QPixmap()
    if isinstance(source, QPixmap):
        pixmap = source
    elif isinstance(source, (bytes, bytearray, memoryview)) and source:
        pixmap.loadFromData(bytes(source))
    elif isinstance(source, str) and source and os.path.exists(source):
        pixmap = QPixmap(source)

    if pixmap.isNull():
        return QPixmap()

    aspect_mode = (
        Qt.AspectRatioMode.KeepAspectRatioByExpanding
        if crop_square
        else Qt.AspectRatioMode.KeepAspectRatio
    )
    scaled = pixmap.scaled(
        target_w,
        target_h,
        aspect_mode,
        Qt.TransformationMode.SmoothTransformation,
    )
    if crop_square:
        left = max(0, (scaled.width() - target_w) // 2)
        top = max(0, (scaled.height() - target_h) // 2)
        scaled = scaled.copy(left, top, target_w, target_h)
    if scale > 1.0:
        scaled.setDevicePixelRatio(scale)
    return scaled


def high_quality_icon(source, width: int, height: int, dpr: float = 1.0) -> QIcon:
    """Load a PNG icon at its display resolution using high-quality downsampling."""
    pixmap = high_quality_cover_pixmap(source, width, height, dpr=dpr)
    if pixmap.isNull():
        return QIcon(source) if isinstance(source, str) else QIcon()
    return QIcon(pixmap)
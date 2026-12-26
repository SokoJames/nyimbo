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
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(
            os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "version.txt")
        )
    candidates.extend([
        resource_path("version.txt"),
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "version.txt",
        ),
    ])
    for path in candidates:
        try:
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8-sig") as handle:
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


_APP_ICON_CACHE = {}
_PIXMAP_CACHE = {}
_ICON_CACHE = {}
_CACHE_LIMIT = 128


def _fast_reduce_for_target(pil_image: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Box-reduce oversized images before LANCZOS so large PNGs resize quickly."""
    src_w, src_h = pil_image.size
    if src_w > target_w * 4 and src_h > target_h * 4:
        factor = min(src_w // (target_w * 2), src_h // (target_h * 2))
        if factor >= 2:
            return pil_image.reduce(factor)
    return pil_image


def build_app_icon(source: str = None, current_date=None) -> QIcon:
    """Build a multi-resolution QIcon for window and Windows taskbar display."""
    path = source or app_logo_path(current_date)
    if not path or not os.path.exists(path):
        fallback = resource_path(os.path.join("assets", "icons", "logo.ico"))
        return QIcon(fallback) if os.path.exists(fallback) else QIcon()

    try:
        cache_key = (os.path.abspath(path), os.path.getmtime(path))
    except OSError:
        cache_key = (os.path.abspath(path), None)
    cached = _APP_ICON_CACHE.get(cache_key)
    if cached is not None:
        return cached

    if path.lower().endswith(".ico"):
        icon = QIcon(path)
        if not icon.isNull():
            _APP_ICON_CACHE[cache_key] = icon
        return icon

    icon = QIcon()
    try:
        with Image.open(path) as opened:
            opened.load()
            base = opened if opened.mode == "RGBA" else opened.convert("RGBA")
        src_w, src_h = base.size
        if src_w > 0 and src_h > 0:
            base = _fast_reduce_for_target(base, 256, 256)
            step_src = base
            for size in (256, 128, 64, 48, 32, 24, 16):
                cur_w, cur_h = step_src.size
                ratio = min(size / cur_w, size / cur_h)
                new_w = max(1, round(cur_w * ratio))
                new_h = max(1, round(cur_h * ratio))
                resized = step_src.resize(
                    (new_w, new_h), Image.Resampling.LANCZOS
                )
                step_src = resized
                canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                canvas.paste(
                    resized,
                    ((size - new_w) // 2, (size - new_h) // 2),
                )
                icon.addPixmap(_pil_to_qpixmap(canvas))
            if not icon.isNull():
                _APP_ICON_CACHE[cache_key] = icon
                return icon
    except Exception:
        pass

    return QIcon(path)


def _pil_to_qpixmap(pil_image: Image.Image, dpr: float = 1.0) -> QPixmap:
    rgba = pil_image if pil_image.mode == "RGBA" else pil_image.convert("RGBA")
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

    cache_key = None
    if isinstance(source, str) and source and os.path.isfile(source):
        try:
            cache_key = (
                os.path.abspath(source),
                os.path.getmtime(source),
                target_w,
                target_h,
                round(scale, 2),
                bool(crop_square),
            )
            cached = _PIXMAP_CACHE.get(cache_key)
            if cached is not None:
                return cached
        except OSError:
            cache_key = None

    pil_image = None
    try:
        if isinstance(source, (bytes, bytearray, memoryview)) and source:
            with Image.open(io.BytesIO(bytes(source))) as opened:
                opened.load()
                pil_image = _fast_reduce_for_target(opened, target_w, target_h)
                if pil_image is opened:
                    pil_image = opened.copy()
        elif isinstance(source, str) and source and os.path.isfile(source):
            with Image.open(source) as opened:
                opened.load()
                pil_image = _fast_reduce_for_target(opened, target_w, target_h)
                if pil_image is opened:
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
                    result = _pil_to_qpixmap(cropped, scale)
                else:
                    ratio = min(target_w / src_w, target_h / src_h)
                    new_w = max(1, round(src_w * ratio))
                    new_h = max(1, round(src_h * ratio))
                    resized = pil_image.resize(
                        (new_w, new_h), Image.Resampling.LANCZOS
                    )
                    result = _pil_to_qpixmap(resized, scale)
                if cache_key is not None and not result.isNull():
                    if len(_PIXMAP_CACHE) >= _CACHE_LIMIT:
                        _PIXMAP_CACHE.clear()
                    _PIXMAP_CACHE[cache_key] = result
                return result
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
    if cache_key is not None and not scaled.isNull():
        if len(_PIXMAP_CACHE) >= _CACHE_LIMIT:
            _PIXMAP_CACHE.clear()
        _PIXMAP_CACHE[cache_key] = scaled
    return scaled


def high_quality_icon(source, width: int, height: int, dpr: float = 1.0) -> QIcon:
    """Load a PNG icon at its display resolution using high-quality downsampling."""
    scale = max(1.0, float(dpr or 1.0))
    cache_key = None
    if isinstance(source, str) and source and os.path.isfile(source):
        try:
            cache_key = (
                os.path.abspath(source),
                os.path.getmtime(source),
                int(width),
                int(height),
                round(scale, 2),
            )
            cached = _ICON_CACHE.get(cache_key)
            if cached is not None:
                return cached
        except OSError:
            cache_key = None

    pixmap = high_quality_cover_pixmap(source, width, height, dpr=scale)
    if pixmap.isNull():
        return QIcon(source) if isinstance(source, str) else QIcon()
    icon = QIcon(pixmap)
    if cache_key is not None and not icon.isNull():
        if len(_ICON_CACHE) >= _CACHE_LIMIT:
            _ICON_CACHE.clear()
        _ICON_CACHE[cache_key] = icon
    return icon
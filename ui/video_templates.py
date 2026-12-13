"""Music video templates. Every frame is laid out on a 1920x1080 canvas."""
import math
from functools import lru_cache

import numpy as np
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import (
    QBrush, QColor, QConicalGradient, QFont, QFontMetrics, QImage, QLinearGradient, QPainter,
    QPainterPath, QPen,
)

from core.utils import app_logo_path

W, H = 1920, 1080
DEFAULT_TEMPLATE_ID = "disc"
VIDEO_TEMPLATES = [
    {"id": "disc", "name": "Spinning disc", "description": "Turning cover art over a blurred backdrop."},
    {"id": "vinyl", "name": "Vinyl", "description": "A record on the left, lyrics on the right."},
    {"id": "cassette", "name": "Cassette", "description": "A tape with turning reels."},
    {"id": "cover", "name": "Full cover", "description": "Artwork fills the frame behind the lyrics."},
    {"id": "cd", "name": "CD", "description": "A spinning compact disc."},
    {"id": "bars", "name": "Bars", "description": "Disc with moving equalizer bars."},
    {"id": "split", "name": "Split", "description": "Artwork on one half, lyrics on the other."},
    {"id": "polaroid", "name": "Polaroid", "description": "Artwork as a tilted photo."},
    {"id": "pulse", "name": "Pulse", "description": "Disc with expanding rings."},
]
WHITE = QColor("#ffffff")
SOFT = QColor(255, 255, 255, 180)
FAINT = QColor(255, 255, 255, 105)


def _canvas(w, h):
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#2a2a2e"))
    return image


def _fill(image, w, h):
    scaled = image.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                          Qt.TransformationMode.SmoothTransformation)
    return scaled.copy((scaled.width() - w) // 2, (scaled.height() - h) // 2, w, h)


@lru_cache(maxsize=4)
def _cover(data):
    image = QImage.fromData(data) if data else QImage()
    if image.isNull():
        image = _canvas(800, 800)
        p = QPainter(image)
        gradient = QLinearGradient(0, 0, 800, 800)
        gradient.setColorAt(0, QColor("#6a6a72"))
        gradient.setColorAt(1, QColor("#222226"))
        p.fillRect(image.rect(), gradient)
        p.end()
    return _fill(image, 800, 800)


@lru_cache(maxsize=4)
def _blurred(data):
    small = _fill(_cover(data), 240, 135).convertToFormat(QImage.Format.Format_RGB32)
    ptr = small.bits()
    ptr.setsize(small.sizeInBytes())
    pixels = np.frombuffer(ptr, np.uint8).reshape(135, 240, 4).astype(np.float32)
    radius = 9
    kernel = np.ones(2 * radius + 1) / (2 * radius + 1)
    for _ in range(3):
        for axis in (0, 1):
            pad = [(radius, radius) if a == axis else (0, 0) for a in range(3)]
            pixels = np.apply_along_axis(
                np.convolve, axis, np.pad(pixels, pad, mode="edge"), kernel, "valid")
    out = np.ascontiguousarray(pixels.clip(0, 255).astype(np.uint8))
    image = QImage(out.data, 240, 135, 960, QImage.Format.Format_RGB32).copy()
    return _fill(image, W, H)


def _font(size, bold=False):
    font = QFont("Arial")
    font.setPixelSize(size)
    font.setBold(bold)
    return font


def _line(p, text, rect, size, color, bold=False, align=Qt.AlignmentFlag.AlignLeft):
    font = _font(size, bold)
    p.setFont(font)
    p.setPen(color)
    text = QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width()))
    p.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, text)


def _lyrics(p, rect, current, previous, following, size=64):
    """Previous, current and next line. The current line shrinks to fit."""
    flags = int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap)
    third = rect.height() / 4
    rows = (
        (previous, QRectF(rect.x(), rect.y(), rect.width(), third), int(size * .6), FAINT, False),
        (current, QRectF(rect.x(), rect.y() + third, rect.width(), third * 2), size, WHITE, True),
        (following, QRectF(rect.x(), rect.y() + third * 3, rect.width(), third), int(size * .6), FAINT, False),
    )
    for text, box, px, color, bold in rows:
        while px > 22:
            font = _font(px, bold)
            need = QFontMetrics(font).boundingRect(box.toRect(), flags, text)
            if need.height() <= box.height() and need.width() <= box.width():
                break
            px -= 2
        p.setFont(_font(px, bold))
        p.setPen(color)
        p.drawText(box, flags, text)


def _disc(p, cover, center, radius, angle):
    p.save()
    p.translate(center)
    p.rotate(angle)
    circle = QRectF(-radius, -radius, radius * 2, radius * 2)
    path = QPainterPath()
    path.addEllipse(circle)
    p.setClipPath(path)
    p.drawImage(circle, cover)
    p.setClipping(False)
    p.setPen(QPen(QColor(0, 0, 0, 200), 4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(circle)
    p.restore()


def _dot(p, center, radius, color):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(color))
    p.drawEllipse(center, radius, radius)


def _draw_disc(p, s):
    _disc(p, s["cover"], QPointF(209, 209), 145, s["angle"])
    _line(p, s["title"], QRectF(390, 165, 1450, 62), 46, WHITE, True)
    _line(p, s["artist"], QRectF(390, 228, 1450, 44), 34, SOFT)
    _lyrics(p, QRectF(180, 420, 1560, 470), *s["lines"])


def _draw_vinyl(p, s):
    center = QPointF(530, 540)
    _dot(p, center, 400, QColor("#0c0c0e"))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 22), 2))
    for radius in range(215, 392, 16):
        p.drawEllipse(center, radius, radius)
    _disc(p, s["cover"], center, 195, s["angle"])
    _dot(p, center, 13, QColor("#d8d8d8"))
    _line(p, s["title"], QRectF(1020, 150, 820, 70), 50, WHITE, True)
    _line(p, s["artist"], QRectF(1020, 224, 820, 46), 34, SOFT)
    _lyrics(p, QRectF(1020, 340, 820, 540), *s["lines"], size=62)


def _draw_cassette(p, s):
    p.setPen(QPen(QColor(255, 255, 255, 60), 3))
    p.setBrush(QColor(12, 12, 14, 225))
    p.drawRoundedRect(QRectF(520, 70, 880, 530), 34, 34)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ececec"))
    p.drawRoundedRect(QRectF(570, 115, 780, 390), 18, 18)
    p.drawImage(QRectF(595, 140, 110, 110), s["cover"])
    ink, grey = QColor("#161618"), QColor("#55555a")
    _line(p, s["title"], QRectF(730, 145, 590, 60), 42, ink, True)
    _line(p, s["artist"], QRectF(730, 205, 590, 40), 30, grey)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(ink)
    p.drawRoundedRect(QRectF(650, 285, 620, 180), 90, 90)
    for x in (745, 1175):
        center = QPointF(x, 375)
        _dot(p, center, 68, QColor("#ececec"))
        _dot(p, center, 45, ink)
        p.save()
        p.translate(center)
        p.rotate(s["angle"])
        for _ in range(6):
            p.fillRect(QRectF(-7, -47, 14, 22), QColor("#ececec"))
            p.rotate(60)
        p.restore()
    _lyrics(p, QRectF(180, 650, 1560, 360), *s["lines"], size=58)


def _draw_cover(p, s):
    p.drawImage(QRectF(0, -420, W, W), s["cover"])
    shade = QLinearGradient(0, 0, 0, H)
    shade.setColorAt(0, QColor(0, 0, 0, 175))
    shade.setColorAt(.25, QColor(0, 0, 0, 60))
    shade.setColorAt(.5, QColor(0, 0, 0, 110))
    shade.setColorAt(1, QColor(0, 0, 0, 235))
    p.fillRect(QRectF(0, 0, W, H), shade)
    center = Qt.AlignmentFlag.AlignHCenter
    _line(p, s["title"], QRectF(260, 50, 1400, 62), 46, WHITE, True, center)
    _line(p, s["artist"], QRectF(260, 112, 1400, 44), 32, SOFT, False, center)
    _lyrics(p, QRectF(220, 620, 1480, 390), *s["lines"], size=68)


def _draw_cd(p, s):
    center = QPointF(960, 345)
    _disc(p, s["cover"], center, 285, s["angle"])
    shine = QConicalGradient(center, 40)
    for stop, alpha in ((0, 0), (.1, 90), (.2, 0), (.5, 0), (.6, 90), (.7, 0), (1, 0)):
        shine.setColorAt(stop, QColor(255, 255, 255, alpha))
    _dot(p, center, 285, shine)
    _dot(p, center, 72, QColor(215, 215, 220, 210))
    _dot(p, center, 34, QColor("#151517"))
    mid = Qt.AlignmentFlag.AlignHCenter
    _line(p, s["title"], QRectF(260, 660, 1400, 58), 44, WHITE, True, mid)
    _line(p, s["artist"], QRectF(260, 718, 1400, 40), 30, SOFT, False, mid)
    _lyrics(p, QRectF(220, 775, 1480, 285), *s["lines"], size=56)


def _draw_bars(p, s):
    mid = Qt.AlignmentFlag.AlignHCenter
    _disc(p, s["cover"], QPointF(960, 210), 150, s["angle"])
    _line(p, s["title"], QRectF(260, 385, 1400, 58), 44, WHITE, True, mid)
    _line(p, s["artist"], QRectF(260, 443, 1400, 40), 30, SOFT, False, mid)
    _lyrics(p, QRectF(220, 500, 1480, 340), *s["lines"])
    t = s["time"]
    for i in range(64):
        level = abs(math.sin(t * 3.1 + i * .55) * math.sin(t * 1.7 + i * .21))
        height = 14 + 170 * level
        p.fillRect(QRectF(96 + i * 27, 1040 - height, 16, height), FAINT)


def _draw_split(p, s):
    p.drawImage(QRectF(-60, 0, H, H), s["cover"])
    p.fillRect(QRectF(960, 0, 960, H), QColor(10, 10, 12, 245))
    _line(p, s["title"], QRectF(1040, 110, 800, 64), 48, WHITE, True)
    _line(p, s["artist"], QRectF(1040, 180, 800, 44), 32, SOFT)
    _lyrics(p, QRectF(1040, 300, 800, 620), *s["lines"], size=66)


def _draw_polaroid(p, s):
    p.save()
    p.translate(510, 525)
    p.rotate(-5)
    p.fillRect(QRectF(-330, -390, 660, 790), QColor("#f4f4f4"))
    p.drawImage(QRectF(-295, -355, 590, 590), s["cover"])
    ink = QColor("#1c1c1e")
    mid = Qt.AlignmentFlag.AlignHCenter
    _line(p, s["title"], QRectF(-295, 265, 590, 55), 40, ink, True, mid)
    _line(p, s["artist"], QRectF(-295, 322, 590, 40), 30, ink, False, mid)
    p.restore()
    _lyrics(p, QRectF(960, 250, 880, 580), *s["lines"])


def _draw_pulse(p, s):
    center = QPointF(960, 340)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for i in range(4):
        phase = (s["time"] * .5 + i / 4) % 1
        p.setPen(QPen(QColor(255, 255, 255, int(110 * (1 - phase))), 5))
        radius = 210 + phase * 230
        p.drawEllipse(center, radius, radius)
    _disc(p, s["cover"], center, 210, s["angle"])
    mid = Qt.AlignmentFlag.AlignHCenter
    _line(p, s["title"], QRectF(260, 660, 1400, 58), 44, WHITE, True, mid)
    _line(p, s["artist"], QRectF(260, 718, 1400, 40), 30, SOFT, False, mid)
    _lyrics(p, QRectF(220, 775, 1480, 285), *s["lines"], size=56)


_DRAWERS = {"disc": _draw_disc, "vinyl": _draw_vinyl,
            "cassette": _draw_cassette, "cover": _draw_cover,
            "cd": _draw_cd, "bars": _draw_bars, "split": _draw_split,
            "polaroid": _draw_polaroid, "pulse": _draw_pulse}


@lru_cache(maxsize=1)
def _logo():
    """A QImage, because frames are also drawn on the recording thread."""
    return QImage(str(app_logo_path()))


def render_frame(template_id, title="", artist="", current="", previous="",
                 following="", cover_data=None, width=W, height=H,
                 position_seconds=0.0, show_logo=True):
    """Return one frame as a (height, width, 3) BGR uint8 array."""
    data = bytes(cover_data) if cover_data else b""
    image = _canvas(width, height)
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing
                     | QPainter.RenderHint.TextAntialiasing
                     | QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(width / W, height / H)
    p.drawImage(0, 0, _blurred(data))
    p.fillRect(QRectF(0, 0, W, H), QColor(0, 0, 0, 165))
    state = {"title": title, "artist": artist, "cover": _cover(data),
             "lines": (current, previous, following),
             "angle": (position_seconds * 45) % 360,
             "time": position_seconds}
    _DRAWERS.get(template_id, _draw_disc)(p, state)
    logo = _logo() if show_logo else QImage()
    if not logo.isNull():
        size = logo.size().scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio)
        # Bars uses the bottom edge, so its logo sits at the top.
        top = 50 if template_id == "bars" else 940
        p.drawImage(QRectF(60, top, size.width(), size.height()), logo)
    p.end()

    image = image.convertToFormat(QImage.Format.Format_BGR888)
    ptr = image.constBits()
    ptr.setsize(image.sizeInBytes())
    rows = np.frombuffer(ptr, np.uint8).reshape(height, image.bytesPerLine())
    return rows[:, :width * 3].reshape(height, width, 3).copy()


def __getattr__(name):
    """Keep the template picker import compatible with existing callers."""
    if name in {"VideoTemplatesPage", "TemplateStage", "TemplateCard"}:
        from core import video_templates as picker
        return getattr(picker, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

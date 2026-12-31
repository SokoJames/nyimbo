import os
import re
from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QMenu, QFileDialog, QMessageBox,
    QStyledItemDelegate, QTabWidget, QWidget, QStyle, QStyleOptionViewItem,
    QLineEdit,
)
from PyQt6.QtCore import (
    Qt, QSize, QPointF, QRectF, QObject, QRunnable, QThreadPool, QTimer, pyqtSignal, pyqtSlot,
)
from PyQt6.QtGui import (
    QBrush, QColor, QConicalGradient, QFont, QFontMetrics, QIcon, QPixmap,
    QPainter, QPainterPath, QPen, QImage, QPalette,
)
from core.utils import high_quality_cover_pixmap, high_quality_icon, resource_path
from mutagen import File as MutagenFile
from mutagen.id3 import ID3, APIC
from mutagen.flac import FLAC
from mutagen.mp4 import MP4
from core.media_library import (
    MediaLibraryScanWorker,
    detect_disc_number_from_path,
    extract_and_cache_album_cover,
    group_media_records,
    invalidate_album_cover_cache,
    read_media_record,
    scan_media_roots,
    update_media_library_cache_entry,
)


class AlbumCoverSignals(QObject):
    ready = pyqtSignal(int, str)


class AlbumCoverReceiver(QObject):
    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback

    @pyqtSlot(int, str)
    def receive(self, album_id, cover_path):
        self._callback(album_id, cover_path)


class AlbumCoverWorker(QRunnable):
    def __init__(self, album_id, song_paths, album_key=""):
        super().__init__()
        self.album_id = album_id
        self.song_paths = list(song_paths)
        self.album_key = album_key
        self.signals = AlbumCoverSignals()

    def run(self):
        try:
            cover_path = extract_and_cache_album_cover(
                self.song_paths, album_key=self.album_key
            )
        except Exception:
            cover_path = None
        if cover_path:
            self.signals.ready.emit(self.album_id, cover_path)


class VideoThumbnailSignals(QObject):
    ready = pyqtSignal(str, QImage)


class VideoThumbnailReceiver(QObject):
    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback

    @pyqtSlot(str, QImage)
    def receive(self, file_path, image):
        self._callback(file_path, image)


class MediaLibraryScanReceiver(QObject):
    def __init__(self, panel, parent=None):
        super().__init__(parent)
        self._panel = panel

    @pyqtSlot(int)
    def progress(self, count):
        self._panel._on_library_scan_progress(count)

    @pyqtSlot(object)
    def batch_ready(self, records):
        self._panel._on_library_scan_batch(records)

    @pyqtSlot(object, int)
    def completed(self, records, skipped_count):
        self._panel._on_library_scan_completed(records, skipped_count)

    @pyqtSlot(str)
    def failed(self, error):
        self._panel._on_library_scan_failed(error)


class VideoThumbnailWorker(QRunnable):
    def __init__(self, file_path):
        super().__init__()
        self.file_path = file_path
        self.signals = VideoThumbnailSignals()

    def run(self):
        image = QImage()
        capture = None
        try:
            import cv2
        except ImportError:
            self.signals.ready.emit(self.file_path, image)
            return
        try:
            capture = cv2.VideoCapture(self.file_path)
            if capture.isOpened():
                frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
                if frame_count > 1:
                    positions = sorted({
                        int((frame_count - 1) * fraction)
                        for fraction in (0.1, 0.35, 0.65)
                    })
                    property_id = cv2.CAP_PROP_POS_FRAMES
                else:
                    positions = (500, 2000)
                    property_id = cv2.CAP_PROP_POS_MSEC

                best_score = -1.0
                for position in positions:
                    capture.set(property_id, position)
                    success, frame = capture.read()
                    if not success:
                        continue

                    height, width = frame.shape[:2]
                    # Downscale before Laplacian sharpness scoring so 1080p/4K
                    # videos thumbnail quickly without competing with playback.
                    score_scale = min(320 / width, 240 / height, 1.0)
                    small = (
                        cv2.resize(
                            frame,
                            (max(1, int(width * score_scale)), max(1, int(height * score_scale))),
                            interpolation=cv2.INTER_AREA,
                        )
                        if score_scale < 1
                        else frame
                    )
                    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                    mean = float(cv2.mean(gray)[0])
                    sharpness = float(
                        cv2.Laplacian(gray, cv2.CV_64F).var()
                    )
                    exposure = max(0.25, 1.0 - abs(mean - 128.0) / 180.0)
                    score = sharpness * exposure
                    if score <= best_score:
                        continue

                    scale = min(480 / width, 360 / height, 1.0)
                    if scale < 1:
                        frame = cv2.resize(
                            frame,
                            (max(1, int(width * scale)), max(1, int(height * scale))),
                            interpolation=cv2.INTER_AREA,
                        )
                    frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    height, width, channels = frame.shape
                    image = QImage(
                        frame.data,
                        width,
                        height,
                        channels * width,
                        QImage.Format.Format_RGB888,
                    ).copy()
                    best_score = score
        except cv2.error as exc:
            print(f"Could not create video thumbnail for '{self.file_path}': {exc}")
        finally:
            if capture is not None:
                capture.release()

        self.signals.ready.emit(self.file_path, image)


class AlbumDelegate(QStyledItemDelegate):
    def __init__(self, type_role, album_role, disc_info_role=None, parent=None, panel=None):
        super().__init__(parent)
        self.type_role = type_role
        self.album_role = album_role
        self.disc_info_role = disc_info_role
        self.panel = panel
        self.cover_cache = {}

    def _cover_pixmap(self, cover_path, dpr: float = 1.0):
        scale = round(max(1.0, float(dpr or 1.0)), 2)
        norm_path = os.path.normcase(os.path.abspath(cover_path)) if cover_path else ""
        cache_key = (norm_path, scale)
        if cache_key in self.cover_cache:
            return self.cover_cache[cache_key]

        pixmap = QPixmap()
        if cover_path and os.path.exists(cover_path):
            pixmap = high_quality_cover_pixmap(
                cover_path, 72, 72, dpr=scale, crop_square=True
            )

        if pixmap.isNull():
            pixmap = high_quality_cover_pixmap(
                resource_path("assets/icons/folder-music.png"),
                72,
                72,
                dpr=scale,
                crop_square=False,
            )

        self.cover_cache[cache_key] = pixmap
        return pixmap

    def paint(self, painter, option, index):
        item_type = index.data(self.type_role)
        if item_type == 'disc':
            self._paint_disc_header(painter, option, index)
            return
        if item_type == 'song':
            opt = QStyleOptionViewItem(option)
            is_playing = bool(self.panel and self.panel._is_playing_index(index))
            is_light = bool(self.panel and self.panel._is_light_theme())
            if is_light:
                black = QColor("#000000")
                opt.palette.setColor(QPalette.ColorRole.HighlightedText, black)
                if is_playing:
                    opt.palette.setColor(QPalette.ColorRole.Text, black)
            elif is_playing:
                white = QColor("#ffffff")
                opt.palette.setColor(QPalette.ColorRole.HighlightedText, white)
                opt.palette.setColor(QPalette.ColorRole.Text, white)
            if is_playing:
                opt.font.setBold(True)
            super().paint(painter, opt, index)
            return
        if item_type != 'album':
            super().paint(painter, option, index)
            return

        album = index.data(self.album_role)
        if not album:
            super().paint(painter, option, index)
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        style = option.widget.style() if option.widget else None
        if style:
            style_option = option
            style_option.text = ""
            style.drawControl(
                style.ControlElement.CE_ItemViewItem,
                style_option,
                painter,
                option.widget,
            )

        rect = option.rect
        cover_rect = rect.adjusted(8, 8, 0, -8)
        cover_rect.setWidth(72)
        cover_rect.setHeight(72)

        dpr = option.widget.devicePixelRatioF() if option.widget else 1.0
        painter.drawPixmap(cover_rect, self._cover_pixmap(album.get('cover'), dpr=dpr))

        text_rect = rect.adjusted(92, 18, -12, -14)
        palette = option.palette
        name_font = QFont(option.font)
        name_font.setPointSize(max(name_font.pointSize(), 11))
        name_font.setBold(True)
        painter.setFont(name_font)
        painter.setPen(palette.text().color())
        metrics = painter.fontMetrics()
        name = metrics.elidedText(album['name'], Qt.TextElideMode.ElideRight, text_rect.width())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, name)

        details = self.format_album_details(album)
        meta_font = QFont(option.font)
        meta_font.setPointSize(max(meta_font.pointSize() - 1, 9))
        painter.setFont(meta_font)
        painter.setPen(palette.placeholderText().color())
        details = painter.fontMetrics().elidedText(
            details, Qt.TextElideMode.ElideRight, text_rect.width()
        )
        painter.drawText(text_rect.adjusted(0, 25, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, details)

        painter.restore()

    @staticmethod
    def format_album_details(album):
        count = len(album["songs"])
        song_word = "song" if count == 1 else "songs"
        artist = (album.get("artist") or "").strip()
        disc_count = album.get("disc_count", 1) or 1
        count_text = (
            f"{count} {song_word} · {disc_count} discs"
            if disc_count > 1
            else f"{count} {song_word}"
        )
        return f"{artist} · {count_text}" if artist else count_text

    def _paint_disc_header(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        disc_info = (
            index.data(self.disc_info_role)
            if self.disc_info_role is not None
            else None
        ) or {}
        disc_num = disc_info.get("disc_number", 1)
        song_count = disc_info.get("song_count", 0)
        expanded = disc_info.get("expanded", True)
        label = index.data(Qt.ItemDataRole.DisplayRole) or f"Disc {disc_num}"

        palette = option.palette
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        is_light = bool(self.panel and self.panel._is_light_theme())
        is_playing_disc = bool(
            self.panel
            and hasattr(self.panel, "_is_playing_disc_index")
            and self.panel._is_playing_disc_index(index)
        )

        card = QRectF(option.rect).adjusted(2.0, 5.0, -2.0, -3.0)
        if is_light:
            if is_playing_disc:
                card_bg = QColor(0, 0, 0, 24 if (hovered or selected) else 18)
                card_border = QColor(0, 0, 0, 44 if (hovered or selected) else 32)
            else:
                card_bg = QColor(0, 0, 0, 22 if (hovered or selected) else 11)
                card_border = QColor(0, 0, 0, 34 if (hovered or selected) else 20)
            pill_bg = QColor(0, 0, 0, 18 if is_playing_disc else 14)
            text_color = QColor("#111113" if is_playing_disc else "#18181b")
            meta_color = QColor("#45454c" if is_playing_disc else "#5a5a62")
            chevron_color = QColor(24, 24, 27, 195 if (expanded or is_playing_disc) else 125)
            accent_color = QColor(20, 20, 22, 220)
        else:
            if is_playing_disc:
                card_bg = QColor(255, 255, 255, 26 if (hovered or selected) else 18)
                card_border = QColor(255, 255, 255, 48 if (hovered or selected) else 34)
            else:
                card_bg = QColor(255, 255, 255, 22 if (hovered or selected) else 11)
                card_border = QColor(255, 255, 255, 34 if (hovered or selected) else 18)
            pill_bg = QColor(255, 255, 255, 22 if is_playing_disc else 16)
            text_color = QColor("#ffffff" if is_playing_disc else "#f0f0f2")
            meta_color = QColor("#b8b8c0" if is_playing_disc else "#9a9aa2")
            chevron_color = QColor(245, 245, 248, 210 if (expanded or is_playing_disc) else 120)
            accent_color = QColor(255, 255, 255, 230)

        # 1. Frosted rounded disc section card
        painter.setPen(QPen(card_border, 1.0))
        painter.setBrush(card_bg)
        painter.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), 8.0, 8.0)

        # Subtle monochrome edge pill when the currently playing track is on this disc
        if is_playing_disc:
            bar_h = min(18.0, card.height() - 12.0)
            accent_rect = QRectF(
                card.left() + 3.5,
                card.center().y() - bar_h * 0.5,
                2.5,
                bar_h,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent_color)
            painter.drawRoundedRect(accent_rect, 1.25, 1.25)

        cy = card.center().y()

        # 2. Custom vector metallic disc emblem on the left
        disc_r = 9.0
        disc_cx = card.left() + 21.0
        disc_center = QPointF(disc_cx, cy)
        disc_grad = QConicalGradient(disc_center, 35.0)
        bright_emblem = expanded or is_playing_disc
        if is_light:
            hi = QColor(32, 32, 36, 235 if bright_emblem else 150)
            mid = QColor(120, 120, 128, 200 if bright_emblem else 130)
            lo = QColor(218, 218, 224, 220 if bright_emblem else 150)
        else:
            hi = QColor(250, 250, 252, 240 if bright_emblem else 145)
            mid = QColor(145, 145, 152, 195 if bright_emblem else 120)
            lo = QColor(50, 50, 56, 225 if bright_emblem else 150)
        disc_grad.setColorAt(0.00, hi)
        disc_grad.setColorAt(0.25, mid)
        disc_grad.setColorAt(0.50, lo)
        disc_grad.setColorAt(0.75, mid)
        disc_grad.setColorAt(1.00, hi)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(disc_grad))
        painter.drawEllipse(disc_center, disc_r, disc_r)

        # Subtle inner vinyl/CD groove ring
        groove_c = QColor(255, 255, 255, 55) if is_light else QColor(0, 0, 0, 75)
        painter.setPen(QPen(groove_c, 0.9))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(disc_center, disc_r * 0.62, disc_r * 0.62)

        # Center spindle hole
        hole_bg = QColor("#e9e9ec") if is_light else QColor("#1e1e20")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(hole_bg)
        painter.drawEllipse(disc_center, 2.7, 2.7)

        # 3. Crisp antialiased vector chevron on the far right
        chev_cx = card.right() - 14.0
        chev_path = QPainterPath()
        if expanded:
            chev_path.moveTo(chev_cx - 3.6, cy - 1.6)
            chev_path.lineTo(chev_cx, cy + 2.2)
            chev_path.lineTo(chev_cx + 3.6, cy - 1.6)
        else:
            chev_path.moveTo(chev_cx - 1.6, cy - 3.6)
            chev_path.lineTo(chev_cx + 2.2, cy)
            chev_path.lineTo(chev_cx - 1.6, cy + 3.6)
        painter.setPen(
            QPen(
                chevron_color,
                1.6,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(chev_path)

        # 4. Track count pill badge beside the chevron
        right_limit = chev_cx - 10.0
        if song_count:
            song_word = "song" if song_count == 1 else "songs"
            count_text = f"{song_count} {song_word}"
            count_font = QFont(option.font)
            count_font.setPointSize(max(count_font.pointSize() - 1, 8))
            count_fm = QFontMetrics(count_font)
            pill_w = count_fm.horizontalAdvance(count_text) + 14.0
            pill_h = 19.0
            pill_rect = QRectF(
                right_limit - pill_w,
                cy - pill_h * 0.5,
                pill_w,
                pill_h,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(pill_bg)
            painter.drawRoundedRect(pill_rect, pill_h * 0.5, pill_h * 0.5)
            painter.setFont(count_font)
            painter.setPen(meta_color)
            painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, count_text)
            right_limit = pill_rect.left() - 8.0

        # 5. Crisp disc label
        title_font = QFont(option.font)
        title_font.setWeight(QFont.Weight.DemiBold)
        title_left = disc_cx + disc_r + 10.0
        title_rect = QRectF(
            title_left,
            card.top(),
            max(20.0, right_limit - title_left),
            card.height(),
        )
        painter.setFont(title_font)
        painter.setPen(text_color)
        elided = QFontMetrics(title_font).elidedText(
            label, Qt.TextElideMode.ElideRight, int(title_rect.width())
        )
        painter.drawText(
            title_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided,
        )

        painter.restore()

    def sizeHint(self, option, index):
        item_type = index.data(self.type_role)
        if item_type == 'album':
            return QSize(0, 88)
        if item_type == 'disc':
            return QSize(0, 44)
        if item_type == 'song':
            return QSize(0, 38)
        return super().sizeHint(option, index)


class MediaPreviewDelegate(QStyledItemDelegate):
    def __init__(self, preview_size, parent=None, panel=None):
        super().__init__(parent)
        self.preview_size = preview_size
        self.panel = panel

    def paint(self, painter, option, index):
        painter.save()
        style = option.widget.style() if option.widget else None
        if style:
            style_option = QStyleOptionViewItem(option)
            style_option.text = ""
            style_option.icon = QIcon()
            style.drawControl(
                QStyle.ControlElement.CE_ItemViewItem,
                style_option,
                painter,
                option.widget,
            )

        rect = option.rect
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon):
            pixmap = icon.pixmap(self.preview_size)
            x = rect.left() + 8
            y = rect.top() + (rect.height() - self.preview_size.height()) // 2
            painter.drawPixmap(x, y, pixmap)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        is_playing = bool(self.panel and self.panel._is_playing_index(index))
        is_light = bool(self.panel and self.panel._is_light_theme())
        font = QFont(option.font)
        if is_playing:
            font.setBold(True)
        if is_light:
            pen_color = (
                QColor("#000000")
                if (selected or is_playing)
                else option.palette.color(QPalette.ColorRole.Text)
            )
        elif is_playing:
            pen_color = QColor("#ffffff")
        elif selected:
            pen_color = option.palette.color(QPalette.ColorRole.HighlightedText)
        else:
            pen_color = option.palette.color(QPalette.ColorRole.Text)
        painter.setPen(pen_color)
        painter.setFont(font)
        text_rect = rect.adjusted(
            self.preview_size.width() + 20, 0, -10, 0
        )
        text = painter.fontMetrics().elidedText(
            index.data(Qt.ItemDataRole.DisplayRole) or "",
            Qt.TextElideMode.ElideRight,
            text_rect.width(),
        )
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            text,
        )
        painter.restore()

    def sizeHint(self, option, index):
        return QSize(0, 72)


class PlaylistPanel:
    AUDIO_EXTENSIONS = ('.mp3', '.wav', '.ogg', '.flac', '.m4a', '.wma')
    VIDEO_EXTENSIONS = ('.mp4', '.avi', '.mkv', '.mov', '.webm', '.flv', '.wmv')
    MEDIA_EXTENSIONS = AUDIO_EXTENSIONS + VIDEO_EXTENSIONS
    IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.webp', '.bmp')
    COVER_NAMES = ('cover', 'folder', 'album', 'front')

    # Custom data roles stored on QListWidgetItem
    TYPE_ROLE = Qt.ItemDataRole.UserRole
    PATH_ROLE = Qt.ItemDataRole.UserRole + 1
    ALBUM_ROLE = Qt.ItemDataRole.UserRole + 2
    ALBUM_REF_ROLE = Qt.ItemDataRole.UserRole + 3
    TITLE_ROLE = Qt.ItemDataRole.UserRole + 4
    IS_VIDEO_ROLE = Qt.ItemDataRole.UserRole + 5
    DISC_ROLE = Qt.ItemDataRole.UserRole + 6
    DISC_INFO_ROLE = Qt.ItemDataRole.UserRole + 7

    def __init__(self, parent):
        self.parent = parent
        self.frame = QFrame()
        self.frame.setObjectName("leftPanel")
        self.frame.setMinimumWidth(200)
        self.frame.setMaximumWidth(350)

        self._renaming_item = None
        self._next_album_id = 0
        self._playing_path = None
        self._pending_playing_path_reveal = False
        self._programmatic_tab_change = False
        self._theme = None
        self._active_album_id = None
        self._play_order = []
        self._play_order_paths = set()
        self._session_entries = []
        self._session_path_keys = set()
        self._known_media_paths = set()
        self._media_records = {}
        self._album_items = {}
        self._received_scan_batch = False
        self._cover_requested_ids = set()
        self._cover_pool = QThreadPool(parent)
        self._cover_pool.setMaxThreadCount(2)
        self._cover_receiver = AlbumCoverReceiver(
            self._on_album_cover_ready, parent
        )
        self._library_scan_worker = None
        self._scan_cancelled = False
        self._library_scan_pool = QThreadPool(parent)
        self._library_scan_pool.setMaxThreadCount(1)
        self._library_scan_receiver = MediaLibraryScanReceiver(
            self, parent
        )
        self._video_thumbnail_cache = {}
        self._video_thumbnail_workers = {}
        self._thumbnail_pool = QThreadPool(parent)
        self._thumbnail_pool.setMaxThreadCount(1)
        self._thumbnail_receiver = VideoThumbnailReceiver(
            self._on_video_thumbnail_ready, parent
        )
        self._video_placeholder_icon = high_quality_icon(
            resource_path("assets/icons/play.png"),
            64,
            48,
            dpr=self.frame.devicePixelRatioF(),
        )
        self._setup()

    def _setup(self):
        layout = QVBoxLayout(self.frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        search_wrap = QWidget()
        search_wrap.setObjectName("playlistSearchWrap")
        search_wrap_layout = QHBoxLayout(search_wrap)
        search_wrap_layout.setContentsMargins(10, 10, 10, 4)
        search_wrap_layout.setSpacing(0)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("playlistSearch")
        self.search_input.setPlaceholderText("Search songs...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.search_input.textChanged.connect(self._filter_lists)
        orig_search_key_press = self.search_input.keyPressEvent

        def _search_key_press(event):
            if event.key() == Qt.Key.Key_Escape:
                self.search_input.clearFocus()
                self.parent.setFocus()
                event.accept()
                return
            orig_search_key_press(event)

        self.search_input.keyPressEvent = _search_key_press
        search_wrap_layout.addWidget(self.search_input)
        layout.addWidget(search_wrap)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("playlistTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.tabBar().setUsesScrollButtons(False)
        self.tabs.tabBar().setCursor(Qt.CursorShape.PointingHandCursor)

        self.albums_page = QWidget()
        albums_layout = QVBoxLayout(self.albums_page)
        albums_layout.setContentsMargins(0, 0, 0, 0)
        albums_layout.setSpacing(0)

        self.pinned_header = QListWidget(self.albums_page)
        self.pinned_header.setObjectName("pinnedAlbumHeader")
        self.pinned_header.setFixedHeight(96)
        self.pinned_header.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pinned_header.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pinned_header.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.pinned_header.setItemDelegate(
            AlbumDelegate(
                self.TYPE_ROLE,
                self.ALBUM_ROLE,
                self.DISC_INFO_ROLE,
                self.pinned_header,
            )
        )
        self.pinned_header.itemDoubleClicked.connect(self._collapse_pinned_album)
        self.pinned_header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pinned_header.customContextMenuRequested.connect(self._pinned_context_menu)
        self.pinned_header.hide()

        self.list_widget = QListWidget(self.albums_page)
        self.list_widget.setObjectName("playlistWidget")
        self.list_widget.setIconSize(QSize(72, 72))
        self.list_widget.setItemDelegate(
            AlbumDelegate(
                self.TYPE_ROLE,
                self.ALBUM_ROLE,
                self.DISC_INFO_ROLE,
                self.list_widget,
                panel=self,
            )
        )
        self._configure_list(self.list_widget)
        albums_layout.addWidget(self.pinned_header)
        albums_layout.addWidget(self.list_widget, 1)
        self.tabs.addTab(self.albums_page, "Albums")

        self.videos_list = QListWidget()
        self.videos_list.setObjectName("playlistVideos")
        self.videos_list.setIconSize(QSize(64, 48))
        self.videos_list.setItemDelegate(
            MediaPreviewDelegate(QSize(64, 48), self.videos_list, panel=self)
        )
        self._configure_list(self.videos_list)
        self.tabs.addTab(self.videos_list, "Videos")

        self.singles_list = QListWidget()
        self.singles_list.setObjectName("playlistSingles")
        self.singles_list.setIconSize(QSize(56, 56))
        self.singles_list.setItemDelegate(
            MediaPreviewDelegate(QSize(56, 56), self.singles_list, panel=self)
        )
        self._configure_list(self.singles_list)
        self.tabs.addTab(self.singles_list, "Singles")

        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs)

    def _configure_list(self, widget):
        widget.setSpacing(4)
        widget.setMouseTracking(False)
        widget.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, False)
        widget.itemDoubleClicked.connect(self._item_double_clicked)
        widget.itemChanged.connect(self._on_item_changed)
        widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        widget.customContextMenuRequested.connect(
            lambda pos, source=widget: self._context_menu(pos, source)
        )
        widget.keyPressEvent = lambda event, target=widget: self._list_key_press(event, target)
        widget.setAcceptDrops(True)
        widget.dragEnterEvent = self._drag_enter
        widget.dragMoveEvent = self._drag_move
        widget.dropEvent = self._handle_drop

    # ---------- metadata extraction ----------

    def _get_album_name_from_metadata(self, file_path):
        """Extract album name from audio file metadata."""
        # Skip for video files
        if file_path.lower().endswith(self.VIDEO_EXTENSIONS):
            return None
            
        try:
            audio = MutagenFile(file_path)
            if audio is None:
                return None
            
            # MP3 files
            if file_path.lower().endswith('.mp3'):
                if audio.tags:
                    for tag in audio.tags.values():
                        if tag.FrameID == 'TALB':
                            return str(tag)
                    if hasattr(audio, 'tags') and audio.tags:
                        return str(audio.tags.get('TALB', audio.tags.get('album', '')))
            
            # FLAC files
            elif file_path.lower().endswith('.flac'):
                if audio.tags:
                    album = audio.tags.get('album', audio.tags.get('ALBUM', None))
                    if album:
                        return str(album[0]) if isinstance(album, list) else str(album)
            
            # M4A/MP4 files
            elif file_path.lower().endswith(('.m4a', '.mp4')):
                if audio.tags:
                    album = audio.tags.get('\xa9alb', [None])[0]
                    if album:
                        return str(album)
            
            # OGG files
            elif file_path.lower().endswith('.ogg'):
                if audio.tags:
                    album = audio.tags.get('album', audio.tags.get('ALBUM', None))
                    if album:
                        return str(album[0]) if isinstance(album, list) else str(album)
            
            # WAV files
            elif file_path.lower().endswith('.wav'):
                if hasattr(audio, 'tags') and audio.tags:
                    album = audio.tags.get('album', audio.tags.get('ALBUM', None))
                    if album:
                        return str(album)
                    
        except Exception:
            pass
        
        return None

    def _get_cover_from_metadata(self, file_path):
        """Extract cover art from audio file metadata."""
        # Skip for video files
        if file_path.lower().endswith(self.VIDEO_EXTENSIONS):
            return None
            
        try:
            audio = MutagenFile(file_path)
            if audio is None:
                return None
            
            if file_path.lower().endswith('.mp3'):
                if isinstance(audio, ID3) or (hasattr(audio, 'tags') and audio.tags):
                    tags = audio.tags if hasattr(audio, 'tags') else audio
                    apics = [
                        tag for tag in tags.values()
                        if getattr(tag, 'FrameID', None) == 'APIC' and getattr(tag, 'data', None)
                    ]
                    if apics:
                        apics.sort(
                            key=lambda tag: (getattr(tag, 'type', 0) == 3, len(tag.data)),
                            reverse=True,
                        )
                        return apics[0].data

            elif file_path.lower().endswith('.flac'):
                if audio.pictures:
                    pics = sorted(
                        audio.pictures,
                        key=lambda p: (getattr(p, 'type', 0) == 3, len(p.data)),
                        reverse=True,
                    )
                    return pics[0].data

            elif file_path.lower().endswith(('.m4a', '.mp4')):
                if hasattr(audio, 'tags') and audio.tags:
                    covr = audio.tags.get('covr', [])
                    if covr:
                        best = max(covr, key=lambda item: len(bytes(item)))
                        return bytes(best)
            
            elif file_path.lower().endswith('.ogg'):
                if hasattr(audio, 'tags') and audio.tags:
                    metadata_block = audio.tags.get('metadata_block_picture', [])
                    if metadata_block:
                        import base64
                        try:
                            data = base64.b64decode(metadata_block[0])
                            import struct
                            pos = 4
                            mime_len = struct.unpack('>I', data[pos:pos+4])[0]
                            pos += 4 + mime_len
                            desc_len = struct.unpack('>I', data[pos:pos+4])[0]
                            pos += 4 + desc_len
                            pos += 16
                            pic_len = struct.unpack('>I', data[pos:pos+4])[0]
                            pos += 4
                            return data[pos:pos+pic_len]
                        except Exception:
                            pass
        except Exception:
            pass
        
        return None

    def _get_display_title(self, file_path):
        """Extract title from metadata if available, else from filename."""
        ext = os.path.splitext(file_path)[1].lower()
        
        # For video files, use filename with special cleaning
        if ext in self.VIDEO_EXTENSIONS:
            name_without_ext = os.path.splitext(os.path.basename(file_path))[0]
            # Remove common patterns from video filenames
            cleaned = re.sub(r'^\d+[\.\s\-_]+', '', name_without_ext).strip()
            cleaned = re.sub(r'\s*\(Official.*?\)', '', cleaned, flags=re.IGNORECASE).strip()
            cleaned = re.sub(r'\s*\[.*?\]', '', cleaned).strip()
            cleaned = re.sub(r'\s*-\s*\w+VEVO.*$', '', cleaned, flags=re.IGNORECASE).strip()
            cleaned = re.sub(r'\s*\(\d+p.*?\)', '', cleaned, flags=re.IGNORECASE).strip()
            cleaned = re.sub(r'\s*\(h\d+.*?\)', '', cleaned, flags=re.IGNORECASE).strip()
            return cleaned if cleaned else name_without_ext

        record = self._media_records.get(
            self._normalized_media_path(file_path)
        )
        if record and record.get("title"):
            return record["title"]
        
        # For audio files, try metadata first
        try:
            audio = MutagenFile(file_path)
            if audio and audio.tags:
                title = None
                
                if ext == '.mp3':
                    for tag in audio.tags.values():
                        if tag.FrameID == 'TIT2':
                            title = str(tag)
                            break
                elif ext == '.flac':
                    t = audio.tags.get('title', audio.tags.get('TITLE', None))
                    if t:
                        title = str(t[0]) if isinstance(t, list) else str(t)
                elif ext in ('.m4a', '.mp4'):
                    title = str(audio.tags.get('\xa9nam', [None])[0])
                elif ext == '.ogg':
                    t = audio.tags.get('title', audio.tags.get('TITLE', None))
                    if t:
                        title = str(t[0]) if isinstance(t, list) else str(t)
                
                if title and title.strip():
                    return title.strip()
        except Exception:
            pass
        
        # Fallback to filename
        filename = os.path.basename(file_path)
        name_without_ext = os.path.splitext(filename)[0]
        cleaned = re.sub(r'^\d+[\.\s\-_]+', '', name_without_ext).strip()
        return cleaned if cleaned else name_without_ext

    def _is_video_file(self, file_path):
        """Check if file is a video file."""
        return file_path.lower().endswith(self.VIDEO_EXTENSIONS)

    # ---------- keyboard ----------

    def _list_key_press(self, event, widget=None):
        widget = widget or self.list_widget
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            QListWidget.keyPressEvent(widget, event)
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.parent.keyPressEvent(event)
        elif event.key() == Qt.Key.Key_Space:
            self.parent.keyPressEvent(event)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            current = widget.currentItem()
            if current:
                self._item_double_clicked(current)
        else:
            QListWidget.keyPressEvent(widget, event)

    # ---------- drag & drop ----------

    def _drag_enter(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def _drag_move(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def _handle_drop(self, event):
        if not event.mimeData().hasUrls():
            event.ignore()
            return

        errors = []
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if not path:
                continue
            try:
                if os.path.isdir(path):
                    self.add_album(path)
                elif path.lower().endswith(self.MEDIA_EXTENSIONS):
                    self.add_item(path)
            except Exception as exc:
                errors.append(f"{path}: {exc}")

        event.acceptProposedAction()
        if errors:
            QMessageBox.warning(
                self.parent,
                "Could not add dropped media",
                "Some dropped items could not be added:\n\n" + "\n".join(errors),
            )

    # ---------- adding content ----------

    def _add_files(self):
        folder = QFileDialog.getExistingDirectory(
            self.parent, "Select Folder (Cancel to pick files)", "",
            QFileDialog.Option.ShowDirsOnly
        )

        if folder:
            self.add_album(folder)
        else:
            file_paths, _ = QFileDialog.getOpenFileNames(
                self.parent, "Open Media Files", "",
                "Media Files (*.mp3 *.wav *.ogg *.flac *.m4a *.mp4 *.avi *.mkv *.mov *.webm *.flv *.wmv);;Audio Files (*.mp3 *.wav *.ogg *.flac *.m4a);;Video Files (*.mp4 *.avi *.mkv *.mov *.webm *.flv *.wmv);;All Files (*)"
            )
            for fp in file_paths:
                self.add_item(fp)
            if file_paths and not self.parent.audio.file_path:
                self.parent.load_audio(file_paths[0])

    def start_library_scan(self):
        if self._scan_cancelled or self._library_scan_worker is not None:
            return
        worker = MediaLibraryScanWorker()
        worker.signals.progress.connect(
            self._library_scan_receiver.progress
        )
        worker.signals.batch_ready.connect(
            self._library_scan_receiver.batch_ready
        )
        worker.signals.completed.connect(
            self._library_scan_receiver.completed
        )
        worker.signals.failed.connect(
            self._library_scan_receiver.failed
        )
        self._library_scan_worker = worker
        self._received_scan_batch = False
        self.parent.statusBar().showMessage(
            "Scanning fixed local drives for music and videos..."
        )
        self._library_scan_pool.start(worker)

    def cancel_library_scan(self):
        self._scan_cancelled = True
        if self._library_scan_worker is not None:
            self._library_scan_worker.cancel()
        self._library_scan_pool.clear()
        self._cover_pool.clear()

    def _on_library_scan_progress(self, count):
        self.parent.statusBar().showMessage(
            f"Scanning local drives... found {count} media files"
        )

    def _on_library_scan_batch(self, records):
        if self._scan_cancelled or not records:
            return
        self._received_scan_batch = True
        self.add_library_records(records, notify=False)
        if self._pending_playing_path_reveal and self._playing_path:
            self.set_playing_path(self._playing_path)

    def _on_library_scan_completed(self, records, skipped_count):
        self._library_scan_worker = None
        if not self._received_scan_batch:
            self.add_library_records(records, notify=False)
        self._received_scan_batch = False
        if self._pending_playing_path_reveal and self._playing_path:
            self.set_playing_path(self._playing_path)
        self.parent.on_playlist_changed()
        message = f"Library scan complete: {len(records)} media files found."
        if skipped_count:
            message += f" {skipped_count} inaccessible folders were skipped."
        self.parent.statusBar().showMessage(message, 15000)

    def _on_library_scan_failed(self, error):
        self._library_scan_worker = None
        self.parent.statusBar().showMessage(
            f"Library scan failed: {error}", 15000
        )

    def refresh_item_metadata(self, file_path):
        """Re-read a track's tags from disk and refresh its sidebar entry & cover."""
        if not file_path or not os.path.isfile(file_path):
            return
        abs_path = os.path.abspath(file_path)
        norm_key = self._normalized_media_path(abs_path)
        record = update_media_library_cache_entry(abs_path)
        if record is None:
            record = read_media_record(abs_path)

        # Clear delegate pixmap caches so updated/removed album art repaints immediately
        for widget in (self.list_widget, self.pinned_header):
            delegate = widget.itemDelegate()
            if hasattr(delegate, "cover_cache"):
                delegate.cover_cache.clear()
        self._cover_requested_ids.clear()

        # Remove existing single or album track entry (invalidating old album cover cache)
        was_known = norm_key in self._known_media_paths
        for row in range(self.singles_list.count()):
            item = self.singles_list.item(row)
            if item and self._normalized_media_path(item.data(self.PATH_ROLE) or "") == norm_key:
                self._remove_single(item)
                was_known = True
                break

        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            if item is None:
                continue
            item_type = item.data(self.TYPE_ROLE)
            if item_type == "album":
                album = item.data(self.ALBUM_ROLE)
                if not album:
                    continue
                matching_song = next(
                    (
                        sp for sp in album.get("songs", [])
                        if self._normalized_media_path(sp) == norm_key
                    ),
                    None,
                )
                if matching_song is None:
                    continue
                was_known = True
                old_key = album.get("group_key")
                old_album_key = (
                    f"{old_key[0]}|{old_key[1]}"
                    if isinstance(old_key, tuple) and len(old_key) == 2
                    else ""
                )
                invalidate_album_cover_cache(album.get("songs", []), album_key=old_album_key)
                if album.get("expanded"):
                    self._collapse_album(item)
                album["songs"] = [
                    sp for sp in album.get("songs", [])
                    if self._normalized_media_path(sp) != norm_key
                ]
                album["cover"] = None
                self._forget_session_path(matching_song)
                if matching_song in self._play_order:
                    self._play_order.remove(matching_song)
                self._play_order_paths.discard(norm_key)
                self._known_media_paths.discard(norm_key)
                self._media_records.pop(norm_key, None)
                if not album["songs"]:
                    self._album_items.pop(old_key, None)
                    self.list_widget.takeItem(row)
                else:
                    album["count"] = len(album["songs"])
                    item.setData(self.ALBUM_ROLE, album)
                    self._request_album_cover(album)
                break

        # Invalidate cover cache for the track's new album group too
        new_album_name = (record.get("album") or "").strip()
        if new_album_name:
            new_artist = (record.get("album_artist") or record.get("artist") or "").strip()
            new_group_key = (new_artist.casefold(), new_album_name.casefold())
            new_album_key = f"{new_group_key[0]}|{new_group_key[1]}"
            invalidate_album_cover_cache([abs_path], album_key=new_album_key)
            existing_target = self._album_items.get(new_group_key)
            if existing_target is not None:
                target_album = existing_target.data(self.ALBUM_ROLE)
                if target_album:
                    target_album["cover"] = None
                    existing_target.setData(self.ALBUM_ROLE, target_album)

        if was_known or self._playing_path == abs_path:
            self.add_library_records(
                [record],
                session_paths=[abs_path],
                select_tab=False,
                load_covers=True,
                create_video_thumbnails=False,
            )
            if self._playing_path and self._normalized_media_path(self._playing_path) == norm_key:
                self.set_playing_path(abs_path)

    def add_item(self, file_path, select_tab=True):
        """Add a media file, grouping tagged songs into their album."""
        self.add_library_records(
            [read_media_record(file_path)],
            session_paths=[file_path],
            select_tab=select_tab,
            load_covers=True,
            create_video_thumbnails=True,
        )

    def add_album(self, folder_path, select_tab=True, load_first_audio=None):
        """Add a folder's media, grouping albums from embedded tags."""
        records, skipped = scan_media_roots([folder_path])
        if not records:
            if skipped:
                self.parent.statusBar().showMessage(
                    f"Could not read media under {folder_path}.", 10000
                )
            return
        if load_first_audio is None:
            load_first_audio = not self.parent.audio.file_path
        self.add_library_records(
            records,
            session_paths=[record["path"] for record in records],
            select_tab=select_tab,
            load_first_audio=load_first_audio,
            load_covers=True,
            create_video_thumbnails=True,
        )

    @staticmethod
    def _normalized_media_path(file_path):
        return os.path.normcase(os.path.abspath(file_path))

    def _remember_session_path(self, path):
        key = self._normalized_media_path(path)
        if key not in self._session_path_keys:
            self._session_path_keys.add(key)
            self._session_entries.append(path)

    def _forget_session_path(self, path):
        key = self._normalized_media_path(path)
        self._session_entries = [
            entry
            for entry in self._session_entries
            if self._normalized_media_path(entry) != key
        ]
        self._session_path_keys.discard(key)

    def _remember_playable_path(self, path):
        key = self._normalized_media_path(path)
        if key not in self._play_order_paths:
            self._play_order_paths.add(key)
            self._play_order.append(path)

    def add_library_records(
        self,
        records,
        session_paths=None,
        select_tab=False,
        load_first_audio=False,
        load_covers=False,
        create_video_thumbnails=False,
        notify=True,
    ):
        records = [dict(record) for record in records]
        for record in records:
            record["path"] = os.path.abspath(record["path"])
            self._media_records[
                self._normalized_media_path(record["path"])
            ] = record

        albums, singles, videos = group_media_records(records)
        added_paths = []
        touched_albums = []
        widgets_to_pause = (self.list_widget, self.videos_list, self.singles_list)
        for widget in widgets_to_pause:
            widget.setUpdatesEnabled(False)
        try:
            for album_group in albums:
                new_paths, album_item = self._add_album_group(
                    album_group, load_covers, defer_filter=True, defer_order=True
                )
                added_paths.extend(new_paths)
                if album_item is not None:
                    touched_albums.append(album_item)
            for record in singles + videos:
                if self._add_media_item(record, create_video_thumbnails):
                    added_paths.append(record["path"])
            if touched_albums:
                for album_item in touched_albums:
                    album = album_item.data(self.ALBUM_ROLE)
                    if album:
                        if not album.get("cover"):
                            self._request_album_cover(album)
                if len(touched_albums) == 1:
                    only_album = touched_albums[0].data(self.ALBUM_ROLE)
                    if only_album:
                        self._sync_album_play_order(only_album)
                else:
                    # Single O(N) rebuild of play order for large batches.
                    album_by_song = {}
                    for album_item in touched_albums:
                        album = album_item.data(self.ALBUM_ROLE)
                        if not album:
                            continue
                        for sp in album["songs"]:
                            album_by_song[self._normalized_media_path(sp)] = album
                    rebuilt = []
                    emitted_albums = set()
                    for path in self._play_order:
                        pkey = self._normalized_media_path(path)
                        owner = album_by_song.get(pkey)
                        if owner is None:
                            rebuilt.append(path)
                        elif owner["id"] not in emitted_albums:
                            emitted_albums.add(owner["id"])
                            rebuilt.extend(owner["songs"])
                    self._play_order = rebuilt
                    self._play_order_paths = {
                        self._normalized_media_path(p) for p in rebuilt
                    }
                self._apply_active_album_filter()
        finally:
            for widget in widgets_to_pause:
                widget.setUpdatesEnabled(True)

        for path in session_paths or ():
            self._remember_session_path(path)

        if select_tab:
            if videos and not albums and not singles:
                self._set_current_tab(self.videos_list)
            elif singles and not albums:
                self._set_current_tab(self.singles_list)
            elif albums:
                self._set_current_tab(self.albums_page)
            elif videos:
                self._set_current_tab(self.videos_list)

        if load_first_audio and not self.parent.audio.file_path:
            first_audio = next(
                (record["path"] for record in records
                 if not record.get("is_video")),
                None,
            )
            if first_audio:
                self.parent.load_audio(first_audio)

        if notify and added_paths:
            self.parent.on_playlist_changed()
        return len(added_paths)

    def _request_album_cover(self, album):
        album_id = album.get("id")
        songs = album.get("songs") or []
        if album_id is None or not songs or album.get("cover"):
            return
        req_key = (album_id, len(songs))
        if req_key in self._cover_requested_ids:
            return
        self._cover_requested_ids.add(req_key)
        key = album.get("group_key")
        album_key = f"{key[0]}|{key[1]}" if isinstance(key, tuple) and len(key) == 2 else ""
        worker = AlbumCoverWorker(album_id, songs, album_key=album_key)
        worker.signals.ready.connect(self._cover_receiver.receive)
        self._cover_pool.start(worker)

    def _on_album_cover_ready(self, album_id, cover_path):
        if not cover_path:
            return
        item = self._find_album_header(album_id)
        if item is None:
            return
        album = item.data(self.ALBUM_ROLE)
        if not album or album.get("cover"):
            return
        album["cover"] = cover_path
        item.setData(self.ALBUM_ROLE, album)
        self._update_album_item_text(item)
        self.list_widget.viewport().update()
        if self._active_album_id == album_id:
            self._update_pinned_header(album)

    def _add_album_group(self, album_group, load_cover, defer_filter=False, defer_order=False):
        key = (
            album_group["artist"].casefold(),
            album_group["name"].casefold(),
        )
        item = self._album_items.get(key)
        added_records = []
        for record in album_group["songs"]:
            path = record["path"]
            path_key = self._normalized_media_path(path)
            if path_key in self._known_media_paths:
                continue
            self._known_media_paths.add(path_key)
            self._remember_playable_path(path)
            added_records.append(record)

        if not added_records:
            return [], None

        if item is None:
            first_path = added_records[0]["path"]
            cover_path = None
            if load_cover:
                cover_path = extract_and_cache_album_cover(
                    [r["path"] for r in added_records],
                    album_key=f"{key[0]}|{key[1]}",
                )

            self._next_album_id += 1
            album = {
                "id": self._next_album_id,
                "name": album_group["name"],
                "artist": album_group["artist"],
                "group_key": key,
                "path": os.path.dirname(first_path),
                "cover": cover_path,
                "songs": [],
                "expanded": False,
                "expanded_discs": {},
            }
            item = QListWidgetItem()
            item.setData(self.TYPE_ROLE, "album")
            item.setData(self.ALBUM_ROLE, album)
            self.list_widget.addItem(item)
            self._album_items[key] = item
        else:
            album = item.data(self.ALBUM_ROLE)

        was_expanded = bool(album.get("expanded"))
        if was_expanded:
            self._collapse_album(item)
        album["songs"].extend(record["path"] for record in added_records)
        album["songs"].sort(
            key=lambda path: (
                self._media_records[
                    self._normalized_media_path(path)
                ].get("disc_number", 0) or 0,
                self._media_records[
                    self._normalized_media_path(path)
                ].get("track_number", 0) or 0,
                self._get_display_title(path).casefold(),
                path.casefold(),
            )
        )
        self._recompute_album_disc_count(album)
        if not defer_order:
            self._sync_album_play_order(album)
        item.setData(self.ALBUM_ROLE, album)
        self._update_album_item_text(item)
        if was_expanded:
            self._expand_album(item)
        if not defer_filter:
            self._apply_active_album_filter()
        if not defer_order and not album.get("cover"):
            self._request_album_cover(album)
        return [record["path"] for record in added_records], item

    def _recompute_album_disc_count(self, album):
        disc_numbers = {
            self._media_records.get(
                self._normalized_media_path(path), {}
            ).get("disc_number", 0) or 0
            for path in album["songs"]
        }
        non_zero_discs = {d for d in disc_numbers if d > 0}
        album["disc_count"] = (
            len(non_zero_discs)
            if len(non_zero_discs) > 1 or (non_zero_discs and max(non_zero_discs) > 1)
            else 1
        )
        return album["disc_count"]

    def _sync_album_play_order(self, album):
        album_song_keys = {
            self._normalized_media_path(path) for path in album["songs"]
        }
        if not album_song_keys:
            return
        first_idx = next(
            (
                index
                for index, path in enumerate(self._play_order)
                if self._normalized_media_path(path) in album_song_keys
            ),
            len(self._play_order),
        )
        remaining = [
            path
            for path in self._play_order
            if self._normalized_media_path(path) not in album_song_keys
        ]
        self._play_order = (
            remaining[:first_idx] + list(album["songs"]) + remaining[first_idx:]
        )
        self._play_order_paths = {
            self._normalized_media_path(path) for path in self._play_order
        }

    def _add_media_item(self, record, create_video_thumbnail):
        path = record["path"]
        path_key = self._normalized_media_path(path)
        if path_key in self._known_media_paths:
            return False
        self._known_media_paths.add(path_key)
        self._remember_playable_path(path)

        is_video = bool(record.get("is_video"))
        target = self.videos_list if is_video else self.singles_list
        display_title = (
            self._get_display_title(path)
            if is_video
            else record.get("title")
            or os.path.splitext(os.path.basename(path))[0]
        )
        item = QListWidgetItem(display_title)
        item.setData(self.TYPE_ROLE, "single")
        item.setData(self.PATH_ROLE, path)
        item.setData(self.TITLE_ROLE, display_title)
        item.setData(self.IS_VIDEO_ROLE, is_video)
        item.setSizeHint(QSize(0, 64))
        if is_video and create_video_thumbnail:
            item.setIcon(self._media_preview_icon(path, True))
        elif is_video:
            item.setIcon(self._video_placeholder_icon)
        else:
            item.setIcon(
                high_quality_icon(
                    resource_path("assets/icons/song.png"),
                    64,
                    48,
                    dpr=self.videos_list.devicePixelRatioF(),
                )
            )
        target.addItem(item)
        return True

    def _media_preview_icon(self, file_path, is_video):
        if is_video:
            key = os.path.normcase(os.path.abspath(file_path))
            if key in self._video_thumbnail_cache:
                return self._video_thumbnail_cache[key]
            if key not in self._video_thumbnail_workers:
                worker = VideoThumbnailWorker(file_path)
                worker.signals.ready.connect(self._thumbnail_receiver.receive)
                self._video_thumbnail_workers[key] = worker
                self._thumbnail_pool.start(worker)
            return self._video_placeholder_icon

        dpr = self.singles_list.devicePixelRatioF() if hasattr(self, "singles_list") else 1.0
        cover_data = self._get_cover_from_metadata(file_path)
        if cover_data:
            pixmap = high_quality_cover_pixmap(
                cover_data, 56, 56, dpr=dpr, crop_square=True
            )
            if not pixmap.isNull():
                return QIcon(pixmap)

        return high_quality_icon(
            resource_path("assets/icons/song.png"), 56, 56, dpr=dpr
        )

    def _on_video_thumbnail_ready(self, file_path, image):
        key = os.path.normcase(os.path.abspath(file_path))
        self._video_thumbnail_workers.pop(key, None)
        if image.isNull():
            self._video_thumbnail_cache[key] = self._video_placeholder_icon
            return

        logical_icon_size = QSize(64, 48)
        dpr = max(1.0, self.videos_list.devicePixelRatioF())
        icon_size = QSize(
            round(logical_icon_size.width() * dpr),
            round(logical_icon_size.height() * dpr),
        )
        pixmap = QPixmap.fromImage(image).scaled(
            icon_size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = max(0, (pixmap.width() - icon_size.width()) // 2)
        y = max(0, (pixmap.height() - icon_size.height()) // 2)
        pixmap = pixmap.copy(x, y, icon_size.width(), icon_size.height())
        pixmap.setDevicePixelRatio(dpr)
        icon = QIcon(pixmap)
        self._video_thumbnail_cache[key] = icon

        for row in range(self.videos_list.count()):
            item = self.videos_list.item(row)
            item_path = item.data(self.PATH_ROLE)
            if item_path and os.path.normcase(os.path.abspath(item_path)) == key:
                item.setIcon(icon)

    # ---------- cover art ----------

    def _find_cover_image(self, folder_path):
        try:
            entries = os.listdir(folder_path)
        except (OSError, PermissionError):
            return None

        candidates = [e for e in entries if e.lower().endswith(self.IMAGE_EXTENSIONS)]
        if not candidates:
            return None

        for preferred in self.COVER_NAMES:
            for c in candidates:
                if os.path.splitext(c)[0].lower() == preferred:
                    return os.path.join(folder_path, c)

        return os.path.join(folder_path, sorted(candidates)[0])

    def _make_cover_icon(self, cover_path):
        """Create a high-quality 72 px cover icon."""
        if cover_path and os.path.exists(cover_path):
            dpr = (
                self.list_widget.devicePixelRatioF()
                if hasattr(self, "list_widget")
                else 1.0
            )
            pixmap = high_quality_cover_pixmap(
                cover_path, 72, 72, dpr=dpr, crop_square=True
            )
            if not pixmap.isNull():
                return QIcon(pixmap)
        return high_quality_icon(
            resource_path("assets/icons/folder-music.png"), 72, 72
        )

    # ---------- expand / collapse ----------

    def _item_double_clicked(self, item):
        item_type = item.data(self.TYPE_ROLE)
        if item_type == 'album':
            self._toggle_album(item)
        elif item_type == 'disc':
            self._toggle_disc(item)
        else:
            self.parent.playlist_item_clicked(item)

    def _toggle_album(self, item):
        album = item.data(self.ALBUM_ROLE)
        if not album:
            return
        if album['expanded']:
            self._collapse_album(item)
        else:
            self._expand_album(item)

    def _toggle_disc(self, disc_item):
        album_id = disc_item.data(self.ALBUM_REF_ROLE)
        disc_num = disc_item.data(self.DISC_ROLE)
        album_item = self._find_album_header(album_id)
        if not album_item or not disc_num:
            return
        album = album_item.data(self.ALBUM_ROLE)
        if not album:
            return
        expanded_discs = album.setdefault("expanded_discs", {})
        new_state = not expanded_discs.get(disc_num, True)
        self._set_disc_expanded(album_item, disc_num, new_state)

    def _set_disc_expanded(self, album_item, disc_num, expanded):
        album = album_item.data(self.ALBUM_ROLE)
        if not album or not disc_num:
            return
        expanded_discs = album.setdefault("expanded_discs", {})
        expanded_discs[disc_num] = bool(expanded)
        album_item.setData(self.ALBUM_ROLE, album)
        for row in range(self.list_widget.count()):
            candidate = self.list_widget.item(row)
            if (
                candidate.data(self.TYPE_ROLE) == 'disc'
                and candidate.data(self.ALBUM_REF_ROLE) == album['id']
                and candidate.data(self.DISC_ROLE) == disc_num
            ):
                info = dict(candidate.data(self.DISC_INFO_ROLE) or {})
                info["expanded"] = bool(expanded)
                candidate.setData(self.DISC_INFO_ROLE, info)
                candidate.setToolTip(
                    "Double-click to minimize"
                    if expanded
                    else "Double-click to expand"
                )
                break
        self._apply_active_album_filter()

    def _build_album_song_item(self, album_id, song_path, index_in_group, disc_num):
        display_title = self._get_display_title(song_path)
        is_video = self._is_video_file(song_path)
        record = self._media_records.get(
            self._normalized_media_path(song_path), {}
        )
        track_num = record.get("track_number", 0) or 0

        if is_video:
            prefix = "VIDEO  "
        else:
            num_str = (
                f"{track_num:02d}"
                if track_num > 0
                else f"{index_in_group + 1:02d}"
            )
            prefix = f"{num_str}  "

        song_item = QListWidgetItem(prefix + display_title)
        song_item.setData(self.TYPE_ROLE, 'song')
        song_item.setData(self.PATH_ROLE, song_path)
        song_item.setData(self.ALBUM_REF_ROLE, album_id)
        song_item.setData(self.DISC_ROLE, disc_num)
        song_item.setData(self.TITLE_ROLE, display_title)
        song_item.setData(self.IS_VIDEO_ROLE, is_video)
        song_item.setSizeHint(QSize(0, 38))
        if is_video:
            song_item.setIcon(
                high_quality_icon(
                    resource_path("assets/icons/video.png"), 64, 48
                )
            )
        return song_item

    def _expand_album(self, item):
        album = item.data(self.ALBUM_ROLE)
        if not album or album['expanded']:
            return
        if self._active_album_id is not None and self._active_album_id != album['id']:
            active_item = self._find_album_header(self._active_album_id)
            if active_item:
                self._collapse_album(active_item)

        row = self.list_widget.row(item)
        disc_count = album.get("disc_count", 1) or 1
        show_disc_headers = disc_count > 1
        expanded_discs = album.setdefault("expanded_discs", {})
        insert_offset = 1

        if show_disc_headers:
            disc_groups = []
            for song_path in album['songs']:
                record = self._media_records.get(
                    self._normalized_media_path(song_path), {}
                )
                disc_num = record.get("disc_number", 0) or 0
                if not disc_groups or disc_groups[-1][0] != disc_num:
                    disc_groups.append((disc_num, []))
                disc_groups[-1][1].append(song_path)

            for disc_num, disc_songs in disc_groups:
                if disc_num > 0:
                    is_disc_expanded = expanded_discs.setdefault(disc_num, True)
                    disc_item = QListWidgetItem(f"Disk {disc_num}")
                    disc_item.setData(self.TYPE_ROLE, 'disc')
                    disc_item.setData(self.ALBUM_REF_ROLE, album['id'])
                    disc_item.setData(self.DISC_ROLE, disc_num)
                    disc_item.setData(self.TITLE_ROLE, f"Disk {disc_num}")
                    disc_item.setData(
                        self.DISC_INFO_ROLE,
                        {
                            "disc_number": disc_num,
                            "song_count": len(disc_songs),
                            "expanded": is_disc_expanded,
                        },
                    )
                    disc_item.setToolTip(
                        "Double-click to minimize"
                        if is_disc_expanded
                        else "Double-click to expand"
                    )
                    disc_item.setSizeHint(QSize(0, 44))
                    self.list_widget.insertItem(row + insert_offset, disc_item)
                    insert_offset += 1

                for idx_in_disc, song_path in enumerate(disc_songs):
                    song_item = self._build_album_song_item(
                        album['id'], song_path, idx_in_disc, disc_num
                    )
                    self.list_widget.insertItem(row + insert_offset, song_item)
                    insert_offset += 1
        else:
            for i, song_path in enumerate(album['songs']):
                record = self._media_records.get(
                    self._normalized_media_path(song_path), {}
                )
                disc_num = record.get("disc_number", 0) or 0
                song_item = self._build_album_song_item(
                    album['id'], song_path, i, disc_num
                )
                self.list_widget.insertItem(row + insert_offset, song_item)
                insert_offset += 1

        album['expanded'] = True
        item.setData(self.ALBUM_ROLE, album)
        self._active_album_id = album['id']
        self.list_widget.setRowHidden(row, True)
        self._update_album_item_text(item)
        self._update_pinned_header(album)
        if self._playing_path and self._playing_path in album['songs'] and show_disc_headers:
            playing_record = self._media_records.get(
                self._normalized_media_path(self._playing_path), {}
            )
            playing_disc = playing_record.get("disc_number", 0) or 0
            if playing_disc > 0 and not expanded_discs.get(playing_disc, True):
                self._set_disc_expanded(item, playing_disc, True)
        self._apply_active_album_filter()
        if self._playing_path in album['songs']:
            for song_row in range(row + 1, row + insert_offset):
                song_item = self.list_widget.item(song_row)
                if (
                    song_item.data(self.TYPE_ROLE) == 'song'
                    and song_item.data(self.PATH_ROLE) == self._playing_path
                ):
                    self.list_widget.setCurrentItem(song_item)
                    self.list_widget.scrollToItem(song_item)
                    break

    def _collapse_album(self, item):
        album = item.data(self.ALBUM_ROLE)
        if not album or not album['expanded']:
            return
        was_playing_from_album = self._playing_path in album['songs']
        row = self.list_widget.row(item)
        while row + 1 < self.list_widget.count():
            child = self.list_widget.item(row + 1)
            if child.data(self.ALBUM_REF_ROLE) != album['id']:
                break
            self.list_widget.takeItem(row + 1)

        album['expanded'] = False
        item.setData(self.ALBUM_ROLE, album)
        if self._active_album_id == album['id']:
            self._active_album_id = None
            self.pinned_header.clear()
            self.pinned_header.hide()
        self._apply_active_album_filter()
        self._update_album_item_text(item)
        if was_playing_from_album:
            self.list_widget.setCurrentItem(item)

    def _set_current_tab(self, widget_or_index):
        self._programmatic_tab_change = True
        try:
            if isinstance(widget_or_index, int):
                self.tabs.setCurrentIndex(widget_or_index)
            else:
                self.tabs.setCurrentWidget(widget_or_index)
        finally:
            self._programmatic_tab_change = False

    def _is_light_theme(self):
        if isinstance(self._theme, dict) and "bg" in self._theme:
            return QColor(self._theme["bg"]).lightness() > 128
        if hasattr(self.parent, "dark_mode"):
            return not bool(self.parent.dark_mode)
        return True

    def _is_playing_index(self, index):
        if not self._playing_path:
            return False
        candidate = index.data(self.PATH_ROLE)
        if not candidate:
            return False
        return (
            candidate == self._playing_path
            or self._normalized_media_path(candidate)
            == self._normalized_media_path(self._playing_path)
        )

    def _is_playing_disc_index(self, index):
        if not self._playing_path:
            return False
        disc_num = index.data(self.DISC_ROLE)
        album_id = index.data(self.ALBUM_REF_ROLE)
        if not disc_num or album_id is None:
            return False
        playing_key = self._normalized_media_path(self._playing_path)
        record = self._media_records.get(playing_key)
        if not record or (record.get("disc_number", 0) or 0) != disc_num:
            return False
        album_item = self._find_album_header(album_id)
        album = album_item.data(self.ALBUM_ROLE) if album_item else None
        if not album:
            return False
        return any(
            self._normalized_media_path(p) == playing_key
            for p in album.get("songs", [])
        )

    def set_playing_path(self, file_path):
        """Select and reveal the playlist row for the currently playing file."""
        self._playing_path = file_path
        for list_widget in (self.list_widget, self.videos_list, self.singles_list):
            list_widget.viewport().update()

        target_key = (
            self._normalized_media_path(file_path) if file_path else None
        )

        def matches_path(candidate):
            if not candidate or not file_path:
                return False
            return (
                candidate == file_path
                or self._normalized_media_path(candidate) == target_key
            )

        if self._active_album_id is not None:
            active_item = self._find_album_header(self._active_album_id)
            active_album = active_item.data(self.ALBUM_ROLE) if active_item else None
            if not active_album or not any(
                matches_path(path) for path in active_album['songs']
            ):
                if active_item:
                    self._collapse_album(active_item)

        for list_widget, tab_index in (
            (self.videos_list, 1),
            (self.singles_list, 2),
        ):
            for row in range(list_widget.count()):
                item = list_widget.item(row)
                if matches_path(item.data(self.PATH_ROLE)):
                    self._pending_playing_path_reveal = False
                    self._set_current_tab(tab_index)
                    list_widget.setCurrentItem(item)
                    list_widget.scrollToItem(item)
                    return True

        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            item_type = item.data(self.TYPE_ROLE)
            if item_type == 'song':
                if matches_path(item.data(self.PATH_ROLE)):
                    self._pending_playing_path_reveal = False
                    self._set_current_tab(0)
                    album_id = item.data(self.ALBUM_REF_ROLE)
                    disc_num = item.data(self.DISC_ROLE) or 0
                    if album_id is not None and disc_num > 0:
                        album_item = self._find_album_header(album_id)
                        album = (
                            album_item.data(self.ALBUM_ROLE)
                            if album_item
                            else None
                        )
                        if (
                            album
                            and (album.get("disc_count", 1) or 1) > 1
                            and not album.get("expanded_discs", {}).get(
                                disc_num, True
                            )
                        ):
                            self._set_disc_expanded(album_item, disc_num, True)
                    self.list_widget.setCurrentItem(item)
                    self.list_widget.scrollToItem(item)
                    return True
            elif item_type == 'album':
                album = item.data(self.ALBUM_ROLE)
                if album and any(matches_path(path) for path in album['songs']):
                    self._pending_playing_path_reveal = False
                    self._set_current_tab(0)
                    if not album['expanded']:
                        self._expand_album(item)
                    album = item.data(self.ALBUM_ROLE)
                    for song_row in range(row + 1, self.list_widget.count()):
                        song_item = self.list_widget.item(song_row)
                        if (
                            song_item.data(self.TYPE_ROLE) == 'song'
                            and song_item.data(self.ALBUM_REF_ROLE) == album['id']
                            and matches_path(song_item.data(self.PATH_ROLE))
                        ):
                            disc_num = song_item.data(self.DISC_ROLE) or 0
                            if (
                                (album.get("disc_count", 1) or 1) > 1
                                and disc_num > 0
                                and not album.get("expanded_discs", {}).get(
                                    disc_num, True
                                )
                            ):
                                self._set_disc_expanded(item, disc_num, True)
                            self.list_widget.setCurrentItem(song_item)
                            self.list_widget.scrollToItem(song_item)
                            return True
        self._pending_playing_path_reveal = bool(file_path)
        return False

    def get_playable_paths(self):
        return list(self._play_order)

    def get_session_paths(self):
        return list(self._session_entries)

    def _on_tab_changed(self, tab_index):
        if not self._programmatic_tab_change:
            self._pending_playing_path_reveal = False
        self.pinned_header.setVisible(
            tab_index == 0 and self._active_album_id is not None
        )

    def _update_album_item_text(self, item):
        album = item.data(self.ALBUM_ROLE)
        if not album:
            return
        details = AlbumDelegate.format_album_details(album)
        item.setText(f"{album['name']} · {details}")
        item.setSizeHint(QSize(0, 88))
        if self._active_album_id == album['id']:
            self._update_pinned_header(album)

    def _update_pinned_header(self, album):
        self.pinned_header.clear()
        item = QListWidgetItem()
        item.setData(self.TYPE_ROLE, 'album')
        item.setData(self.ALBUM_ROLE, album)
        item.setIcon(self._make_cover_icon(album.get('cover')))
        item.setSizeHint(QSize(0, 88))
        item.setToolTip("Double-click to close this album")
        self.pinned_header.addItem(item)
        self.pinned_header.setVisible(self.tabs.currentIndex() == 0)

    def _apply_active_album_filter(self):
        query = self.search_input.text().strip().casefold()
        active_album = None
        if self._active_album_id is not None:
            active_item = self._find_album_header(self._active_album_id)
            active_album = active_item.data(self.ALBUM_ROLE) if active_item else None

        matching_discs = set()
        if query and active_album is not None:
            for row in range(self.list_widget.count()):
                item = self.list_widget.item(row)
                if (
                    item.data(self.TYPE_ROLE) == 'song'
                    and item.data(self.ALBUM_REF_ROLE) == self._active_album_id
                ):
                    title = item.data(self.TITLE_ROLE) or item.text()
                    if query in str(title).casefold():
                        matching_discs.add(item.data(self.DISC_ROLE) or 0)

        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            item_type = item.data(self.TYPE_ROLE)
            album = item.data(self.ALBUM_ROLE)
            if item_type == 'song':
                album_id = item.data(self.ALBUM_REF_ROLE)
                disc_num = item.data(self.DISC_ROLE) or 0
                visible = (
                    self._active_album_id is None
                    or album_id == self._active_album_id
                )
                title = item.data(self.TITLE_ROLE) or item.text()
                if query:
                    visible = visible and (query in str(title).casefold())
                elif visible and active_album and disc_num > 0:
                    expanded_discs = active_album.get("expanded_discs", {})
                    visible = expanded_discs.get(disc_num, True)
            elif item_type == 'disc':
                album_id = item.data(self.ALBUM_REF_ROLE)
                disc_num = item.data(self.DISC_ROLE) or 0
                visible = (
                    self._active_album_id is None
                    or album_id == self._active_album_id
                )
                if query and visible:
                    visible = disc_num in matching_discs
            else:
                visible = self._active_album_id is None
                if query and album:
                    visible = visible and self._album_matches_query(album, query)
            self.list_widget.setRowHidden(row, not visible)

    def _filter_lists(self, text):
        query = (text or "").strip().casefold()
        if query and self._active_album_id is not None:
            active_item = self._find_album_header(self._active_album_id)
            album = active_item.data(self.ALBUM_ROLE) if active_item else None
            if album and not self._album_matches_query(album, query):
                self._collapse_album(active_item)
        self._apply_active_album_filter()
        for list_widget in (self.videos_list, self.singles_list):
            for row in range(list_widget.count()):
                item = list_widget.item(row)
                title = item.data(self.TITLE_ROLE) or item.text()
                list_widget.setRowHidden(
                    row, bool(query and query not in str(title).casefold())
                )

    def _album_matches_query(self, album, query):
        if (
            query in str(album.get('name', '')).casefold()
            or query in str(album.get("artist", "")).casefold()
        ):
            return True
        return any(
            query in self._get_display_title(song_path).casefold()
            or query in os.path.splitext(os.path.basename(song_path))[0].casefold()
            for song_path in album.get('songs', ())
        )

    def _collapse_pinned_album(self, _item):
        album_item = self._find_album_header(self._active_album_id)
        if album_item:
            self._collapse_album(album_item)

    def _pinned_context_menu(self, pos):
        album_item = self._find_album_header(self._active_album_id)
        if not album_item:
            return
        menu = QMenu(self.parent)
        cover_action = menu.addAction(
            high_quality_icon(
                resource_path("assets/icons/folder-music.png"), 20, 20
            ),
            "Set Cover Photo...",
        )
        menu.addSeparator()
        remove_action = menu.addAction("Remove Album")
        action = menu.exec(self.pinned_header.mapToGlobal(pos))
        if action == cover_action:
            self._set_album_cover(album_item)
        elif action == remove_action:
            self._remove_album(album_item)

    def _find_album_header(self, album_id):
        for i in range(self.list_widget.count()):
            it = self.list_widget.item(i)
            header_album = it.data(self.ALBUM_ROLE)
            if (
                it.data(self.TYPE_ROLE) == 'album'
                and header_album
                and header_album['id'] == album_id
            ):
                return it
        return None

    # ---------- rename ----------

    def _rename_album(self, item):
        """Album renaming is disabled - names come from metadata or folder name."""
        pass

    def _on_item_changed(self, item):
        """No-op since renaming is disabled."""
        pass

    # ---------- context menu ----------

    def _context_menu(self, pos, list_widget=None):
        list_widget = list_widget or self.list_widget
        item = list_widget.itemAt(pos)
        if not item:
            return

        item_type = item.data(self.TYPE_ROLE)
        if item_type == 'album':
            self._album_context_menu(item, pos, list_widget)
        elif item_type == 'disc':
            self._disc_context_menu(item, pos, list_widget)
        else:
            self._song_context_menu(item, pos, list_widget)

    def _disc_context_menu(self, item, pos, list_widget=None):
        list_widget = list_widget or self.list_widget
        info = item.data(self.DISC_INFO_ROLE) or {}
        expanded = info.get("expanded", True)
        menu = QMenu(self.parent)
        toggle_action = menu.addAction(
            "Minimize Disk" if expanded else "Expand Disk"
        )
        action = menu.exec(list_widget.mapToGlobal(pos))
        if action == toggle_action:
            self._toggle_disc(item)

    def _album_context_menu(self, item, pos, list_widget=None):
        list_widget = list_widget or self.list_widget
        menu = QMenu(self.parent)
        cover_action = menu.addAction(
            high_quality_icon(
                resource_path("assets/icons/folder-music.png"), 20, 20
            ),
            "Set Cover Photo...",
        )
        menu.addSeparator()
        remove_action = menu.addAction("Remove Album")

        action = menu.exec(list_widget.mapToGlobal(pos))

        if action == cover_action:
            self._set_album_cover(item)
        elif action == remove_action:
            self._remove_album(item)

    def _song_context_menu(self, item, pos, list_widget=None):
        list_widget = list_widget or item.listWidget() or self.list_widget
        menu = QMenu(self.parent)
        import_lrc = menu.addAction(
            high_quality_icon(
                resource_path("assets/icons/lyrics.png"), 20, 20
            ),
            "Import Lyrics...",
        )
        menu.addSeparator()
        remove_action = menu.addAction("Remove from Playlist")

        action = menu.exec(list_widget.mapToGlobal(pos))

        if action == import_lrc:
            self.parent.open_lrc_file()
        elif action == remove_action:
            if item.data(self.TYPE_ROLE) == 'song':
                self._remove_song_from_album(item)
            else:
                self._remove_single(item)

    def _set_album_cover(self, item):
        album = item.data(self.ALBUM_ROLE)
        if not album:
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self.parent, "Select Cover Photo", album['path'],
            "Images (*.jpg *.jpeg *.png *.webp *.bmp)"
        )
        if file_path:
            album['cover'] = file_path
            item.setData(self.ALBUM_ROLE, album)
            item.setIcon(self._make_cover_icon(file_path))
            self._update_album_item_text(item)
            self.parent.on_playlist_changed()

    # ---------- removal ----------

    def _remove_album(self, item):
        album = item.data(self.ALBUM_ROLE)
        if album and album.get('expanded'):
            self._collapse_album(item)
        if album:
            self._album_items.pop(album.get("group_key"), None)
            for song_path in album['songs']:
                self._forget_session_path(song_path)
                if song_path in self._play_order:
                    self._play_order.remove(song_path)
                    path_key = self._normalized_media_path(song_path)
                    self._play_order_paths.discard(path_key)
                    self._known_media_paths.discard(path_key)
                    self._media_records.pop(path_key, None)
        row = self.list_widget.row(item)
        self.list_widget.takeItem(row)
        self.parent.on_playlist_changed()

    def _remove_single(self, item):
        list_widget = item.listWidget()
        if list_widget is None:
            return
        row = list_widget.row(item)
        list_widget.takeItem(row)
        song_path = item.data(self.PATH_ROLE)
        self._forget_session_path(song_path)
        if song_path in self._play_order:
            self._play_order.remove(song_path)
        path_key = self._normalized_media_path(song_path)
        self._play_order_paths.discard(path_key)
        self._known_media_paths.discard(path_key)
        self._media_records.pop(path_key, None)
        self.parent.on_playlist_changed()

    def _remove_song_from_album(self, item):
        album_id = item.data(self.ALBUM_REF_ROLE)
        disc_num = item.data(self.DISC_ROLE) or 0
        song_path = item.data(self.PATH_ROLE)

        row = self.list_widget.row(item)
        self.list_widget.takeItem(row)
        self._forget_session_path(song_path)
        if song_path in self._play_order:
            self._play_order.remove(song_path)
        path_key = self._normalized_media_path(song_path)
        self._play_order_paths.discard(path_key)
        self._known_media_paths.discard(path_key)
        self._media_records.pop(path_key, None)

        header_item = self._find_album_header(album_id)
        if header_item:
            album = header_item.data(self.ALBUM_ROLE)
            if song_path in album['songs']:
                album['songs'].remove(song_path)
            was_expanded = bool(album.get('expanded'))
            prev_disc_count = album.get("disc_count", 1) or 1
            new_disc_count = self._recompute_album_disc_count(album)
            header_item.setData(self.ALBUM_ROLE, album)
            self._update_album_item_text(header_item)
            if was_expanded and prev_disc_count > 1 and new_disc_count <= 1:
                self._collapse_album(header_item)
                self._expand_album(header_item)
            elif was_expanded and disc_num > 0:
                remaining_on_disc = sum(
                    1
                    for path in album['songs']
                    if (
                        self._media_records.get(
                            self._normalized_media_path(path), {}
                        ).get("disc_number", 0)
                        or 0
                    )
                    == disc_num
                )
                for candidate_row in range(self.list_widget.count()):
                    candidate = self.list_widget.item(candidate_row)
                    if (
                        candidate.data(self.TYPE_ROLE) == 'disc'
                        and candidate.data(self.ALBUM_REF_ROLE) == album_id
                        and candidate.data(self.DISC_ROLE) == disc_num
                    ):
                        if remaining_on_disc == 0:
                            self.list_widget.takeItem(candidate_row)
                        else:
                            info = dict(candidate.data(self.DISC_INFO_ROLE) or {})
                            info["song_count"] = remaining_on_disc
                            candidate.setData(self.DISC_INFO_ROLE, info)
                        break

        self.parent.on_playlist_changed()

    # ---------- accessors ----------

    def get_frame(self):
        return self.frame

    def get_list(self):
        return self.list_widget

    def apply_theme(self, theme):
        """Repaint the playlist after a theme change."""
        self._theme = theme
        for list_widget in (self.list_widget, self.videos_list, self.singles_list):
            list_widget.viewport().update()

import os
import re
import cv2
from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QMenu, QFileDialog, QMessageBox,
    QStyledItemDelegate, QTabWidget, QWidget, QStyle, QStyleOptionViewItem,
    QLineEdit,
)
from PyQt6.QtCore import (
    Qt, QSize, QObject, QRunnable, QThreadPool, pyqtSignal, pyqtSlot,
)
from PyQt6.QtGui import QFont, QIcon, QPixmap, QPainter, QImage, QPalette
from core.utils import resource_path
from mutagen import File as MutagenFile
from mutagen.id3 import ID3, APIC
from mutagen.flac import FLAC
from mutagen.mp4 import MP4


class VideoThumbnailSignals(QObject):
    ready = pyqtSignal(str, QImage)


class VideoThumbnailReceiver(QObject):
    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback

    @pyqtSlot(str, QImage)
    def receive(self, file_path, image):
        self._callback(file_path, image)


class VideoThumbnailWorker(QRunnable):
    def __init__(self, file_path):
        super().__init__()
        self.file_path = file_path
        self.signals = VideoThumbnailSignals()

    def run(self):
        image = QImage()
        capture = None
        try:
            capture = cv2.VideoCapture(self.file_path)
            if capture.isOpened():
                frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
                if frame_count > 1:
                    positions = sorted({
                        int((frame_count - 1) * fraction)
                        for fraction in (0.0, 0.05, 0.2, 0.5, 0.8)
                    })
                    property_id = cv2.CAP_PROP_POS_FRAMES
                else:
                    positions = (100, 500, 1000, 3000, 5000)
                    property_id = cv2.CAP_PROP_POS_MSEC

                best_score = -1.0
                for position in positions:
                    capture.set(property_id, position)
                    success, frame = capture.read()
                    if not success:
                        continue

                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    mean, deviation = cv2.meanStdDev(gray)
                    score = float(deviation[0][0] + mean[0][0] * 0.2)
                    if score <= best_score:
                        continue

                    height, width = frame.shape[:2]
                    scale = min(320 / width, 240 / height, 1.0)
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
    def __init__(self, type_role, album_role, parent=None):
        super().__init__(parent)
        self.type_role = type_role
        self.album_role = album_role
        self.cover_cache = {}

    def _cover_pixmap(self, cover_path):
        cache_key = os.path.normcase(os.path.abspath(cover_path)) if cover_path else ""
        if cache_key in self.cover_cache:
            return self.cover_cache[cache_key]

        pixmap = QPixmap()
        if cover_path and os.path.exists(cover_path):
            pixmap = QPixmap(cover_path)

        if pixmap.isNull():
            pixmap = QIcon(resource_path("assets/icons/folder-music.png")).pixmap(72, 72)
        else:
            pixmap = pixmap.scaled(
                72,
                72,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = max(0, (pixmap.width() - 72) // 2)
            y = max(0, (pixmap.height() - 72) // 2)
            pixmap = pixmap.copy(x, y, 72, 72)

        self.cover_cache[cache_key] = pixmap
        return pixmap

    def paint(self, painter, option, index):
        item_type = index.data(self.type_role)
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

        painter.drawPixmap(cover_rect, self._cover_pixmap(album.get('cover')))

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

        count = len(album['songs'])
        song_word = "song" if count == 1 else "songs"
        meta_font = QFont(option.font)
        meta_font.setPointSize(max(meta_font.pointSize() - 1, 9))
        painter.setFont(meta_font)
        painter.setPen(palette.placeholderText().color())
        painter.drawText(text_rect.adjusted(0, 25, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, f"{count} {song_word}")

        painter.restore()

    def sizeHint(self, option, index):
        if index.data(self.type_role) == 'album':
            return QSize(0, 88)
        if index.data(self.type_role) == 'song':
            return QSize(0, 38)
        return super().sizeHint(option, index)


class MediaPreviewDelegate(QStyledItemDelegate):
    def __init__(self, preview_size, parent=None):
        super().__init__(parent)
        self.preview_size = preview_size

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
        color_role = (
            QPalette.ColorRole.HighlightedText if selected
            else QPalette.ColorRole.Text
        )
        painter.setPen(option.palette.color(color_role))
        painter.setFont(option.font)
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

    def __init__(self, parent):
        self.parent = parent
        self.frame = QFrame()
        self.frame.setObjectName("leftPanel")
        self.frame.setMinimumWidth(200)
        self.frame.setMaximumWidth(350)

        self._renaming_item = None
        self._next_album_id = 0
        self._playing_path = None
        self._theme = None
        self._active_album_id = None
        self._play_order = []
        self._session_entries = []
        self._video_thumbnail_cache = {}
        self._video_thumbnail_workers = {}
        self._thumbnail_pool = QThreadPool.globalInstance()
        self._thumbnail_receiver = VideoThumbnailReceiver(
            self._on_video_thumbnail_ready, parent
        )
        self._video_placeholder_icon = QIcon(
            resource_path("assets/icons/play.png")
        )
        self._setup()

    def _setup(self):
        layout = QVBoxLayout(self.frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("playlistHeader")
        header.setMaximumHeight(40)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 8, 12, 8)

        title = QLabel("Playlist")
        title.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        header_layout.addWidget(title)
        header_layout.addStretch()

        add_btn = QPushButton()
        add_btn.setIcon(QIcon(resource_path("assets/icons/folder-music.png")))
        add_btn.setIconSize(QSize(18, 18))
        add_btn.setFixedSize(28, 28)
        add_btn.setToolTip("Add an album folder or audio/video files")
        add_btn.setStyleSheet("QPushButton { background: transparent; border: none; }")
        add_btn.clicked.connect(self._add_files)
        header_layout.addWidget(add_btn)

        layout.addWidget(header)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("playlistSearch")
        self.search_input.setPlaceholderText("Search songs...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._filter_lists)
        layout.addWidget(self.search_input)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("playlistTabs")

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
            AlbumDelegate(self.TYPE_ROLE, self.ALBUM_ROLE, self.pinned_header)
        )
        self.pinned_header.itemDoubleClicked.connect(self._collapse_pinned_album)
        self.pinned_header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pinned_header.customContextMenuRequested.connect(self._pinned_context_menu)
        self.pinned_header.hide()

        self.list_widget = QListWidget(self.albums_page)
        self.list_widget.setObjectName("playlistWidget")
        self.list_widget.setIconSize(QSize(72, 72))
        self.list_widget.setItemDelegate(
            AlbumDelegate(self.TYPE_ROLE, self.ALBUM_ROLE, self.list_widget)
        )
        self._configure_list(self.list_widget)
        albums_layout.addWidget(self.pinned_header)
        albums_layout.addWidget(self.list_widget, 1)
        self.tabs.addTab(self.albums_page, "Albums")

        self.videos_list = QListWidget()
        self.videos_list.setObjectName("playlistVideos")
        self.videos_list.setIconSize(QSize(64, 48))
        self.videos_list.setItemDelegate(
            MediaPreviewDelegate(QSize(64, 48), self.videos_list)
        )
        self._configure_list(self.videos_list)
        self.tabs.addTab(self.videos_list, "Videos")

        self.singles_list = QListWidget()
        self.singles_list.setObjectName("playlistSingles")
        self.singles_list.setIconSize(QSize(56, 56))
        self.singles_list.setItemDelegate(
            MediaPreviewDelegate(QSize(56, 56), self.singles_list)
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
                    for tag in tags.values():
                        if tag.FrameID == 'APIC':
                            return tag.data
            
            elif file_path.lower().endswith('.flac'):
                if audio.pictures:
                    return audio.pictures[0].data
            
            elif file_path.lower().endswith(('.m4a', '.mp4')):
                if hasattr(audio, 'tags') and audio.tags:
                    covr = audio.tags.get('covr', [])
                    if covr:
                        return bytes(covr[0])
            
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

    def add_item(self, file_path):
        """Add a standalone song or video at the top level."""
        display_title = self._get_display_title(file_path)
        is_video = self._is_video_file(file_path)
        target = self.videos_list if is_video else self.singles_list
        item = QListWidgetItem(display_title)
        item.setData(self.TYPE_ROLE, 'single')
        item.setData(self.PATH_ROLE, file_path)
        item.setData(self.TITLE_ROLE, display_title)
        item.setData(self.IS_VIDEO_ROLE, is_video)
        item.setSizeHint(QSize(0, 64))
        item.setIcon(self._media_preview_icon(file_path, is_video))
        target.addItem(item)
        self.tabs.setCurrentWidget(target)
        self._play_order.append(file_path)
        self._session_entries.append(file_path)
        self.parent.on_playlist_changed()

    def add_album(self, folder_path):
        """Add a folder as an album with metadata-aware naming and cover art."""
        audio_files = []
        try:
            for root, dirs, files in os.walk(folder_path):
                for f in sorted(files):
                    if f.lower().endswith(self.AUDIO_EXTENSIONS):
                        audio_files.append(os.path.join(root, f))
        except PermissionError:
            return

        if not audio_files:
            return

        # Get album name from metadata of first song, fallback to folder name
        album_name = self._get_album_name_from_metadata(audio_files[0])
        if not album_name:
            album_name = os.path.basename(os.path.normpath(folder_path))

        # Get cover art: first try folder images, then song metadata
        cover_path = self._find_cover_image(folder_path)
        cover_data = None
        
        if not cover_path:
            # Try to get cover from first non-video song's metadata
            for song in audio_files:
                if not self._is_video_file(song):
                    cover_data = self._get_cover_from_metadata(song)
                    if cover_data:
                        import tempfile
                        temp_cover = tempfile.NamedTemporaryFile(delete=False, suffix='.jpg')
                        temp_cover.write(cover_data)
                        temp_cover.close()
                        cover_path = temp_cover.name
                        break

        self._next_album_id += 1
        album = {
            'id': self._next_album_id,
            'name': album_name,
            'path': folder_path,
            'cover': cover_path,
            'songs': audio_files,
            'expanded': False,
        }

        item = QListWidgetItem()
        item.setData(self.TYPE_ROLE, 'album')
        item.setData(self.ALBUM_ROLE, album)
        item.setIcon(self._make_cover_icon(cover_path))
        self.list_widget.addItem(item)
        self.tabs.setCurrentIndex(0)
        self._update_album_item_text(item)
        self._apply_active_album_filter()
        self._play_order.extend(audio_files)
        self._session_entries.append(folder_path)

        if not self.parent.audio.file_path:
            self.parent.load_audio(audio_files[0])

        self.parent.on_playlist_changed()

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

        pixmap = QPixmap()
        cover_data = self._get_cover_from_metadata(file_path)
        if cover_data:
            pixmap.loadFromData(cover_data)
        icon_size = QSize(56, 56)

        if pixmap.isNull():
            fallback = "assets/icons/song.png"
            return QIcon(resource_path(fallback))

        scaled = pixmap.scaled(
            icon_size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = max(0, (scaled.width() - icon_size.width()) // 2)
        y = max(0, (scaled.height() - icon_size.height()) // 2)
        return QIcon(scaled.copy(x, y, icon_size.width(), icon_size.height()))

    @pyqtSlot(str, QImage)
    def _on_video_thumbnail_ready(self, file_path, image):
        key = os.path.normcase(os.path.abspath(file_path))
        self._video_thumbnail_workers.pop(key, None)
        if image.isNull():
            self._video_thumbnail_cache[key] = self._video_placeholder_icon
            return

        icon_size = QSize(64, 48)
        pixmap = QPixmap.fromImage(image).scaled(
            icon_size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = max(0, (pixmap.width() - icon_size.width()) // 2)
        y = max(0, (pixmap.height() - icon_size.height()) // 2)
        icon = QIcon(pixmap.copy(x, y, icon_size.width(), icon_size.height()))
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
            try:
                pixmap = QPixmap(cover_path)
                if not pixmap.isNull():
                    pixmap = pixmap.scaled(
                        72,
                        72,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation
                    )
                    x = max(0, (pixmap.width() - 72) // 2)
                    y = max(0, (pixmap.height() - 72) // 2)
                    return QIcon(pixmap.copy(x, y, 72, 72))
            except Exception:
                pass
        return QIcon(resource_path("assets/icons/folder-music.png"))

    # ---------- expand / collapse ----------

    def _item_double_clicked(self, item):
        item_type = item.data(self.TYPE_ROLE)
        if item_type == 'album':
            self._toggle_album(item)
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

    def _expand_album(self, item):
        album = item.data(self.ALBUM_ROLE)
        if not album or album['expanded']:
            return
        if self._active_album_id is not None and self._active_album_id != album['id']:
            active_item = self._find_album_header(self._active_album_id)
            if active_item:
                self._collapse_album(active_item)

        row = self.list_widget.row(item)

        for i, song_path in enumerate(album['songs']):
            display_title = self._get_display_title(song_path)
            is_video = self._is_video_file(song_path)
            
            prefix = "VIDEO  " if is_video else f"{i + 1:02d}  "
            song_item = QListWidgetItem(prefix + display_title)
            song_item.setData(self.TYPE_ROLE, 'song')
            song_item.setData(self.PATH_ROLE, song_path)
            song_item.setData(self.ALBUM_REF_ROLE, album['id'])
            song_item.setData(self.TITLE_ROLE, display_title)
            song_item.setData(self.IS_VIDEO_ROLE, is_video)
            song_item.setSizeHint(QSize(0, 38))
            
            if is_video:
                song_item.setIcon(QIcon(resource_path("assets/icons/video.png")))
                
            self.list_widget.insertItem(row + 1 + i, song_item)

        album['expanded'] = True
        item.setData(self.ALBUM_ROLE, album)
        self._active_album_id = album['id']
        self.list_widget.setRowHidden(row, True)
        self._update_album_item_text(item)
        self._update_pinned_header(album)
        self._apply_active_album_filter()
        if self._playing_path in album['songs']:
            for song_row in range(row + 1, row + 1 + len(album['songs'])):
                song_item = self.list_widget.item(song_row)
                if song_item.data(self.PATH_ROLE) == self._playing_path:
                    self.list_widget.setCurrentItem(song_item)
                    self.list_widget.scrollToItem(song_item)
                    break

    def _collapse_album(self, item):
        album = item.data(self.ALBUM_ROLE)
        if not album or not album['expanded']:
            return
        was_playing_from_album = self._playing_path in album['songs']
        row = self.list_widget.row(item)
        for _ in range(len(album['songs'])):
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

    def set_playing_path(self, file_path):
        """Select and reveal the playlist row for the currently playing file."""
        self._playing_path = file_path
        if self._active_album_id is not None:
            active_item = self._find_album_header(self._active_album_id)
            active_album = active_item.data(self.ALBUM_ROLE) if active_item else None
            if not active_album or file_path not in active_album['songs']:
                if active_item:
                    self._collapse_album(active_item)

        for list_widget, tab_index in (
            (self.videos_list, 1),
            (self.singles_list, 2),
        ):
            for row in range(list_widget.count()):
                item = list_widget.item(row)
                if item.data(self.PATH_ROLE) == file_path:
                    self.tabs.setCurrentIndex(tab_index)
                    list_widget.setCurrentItem(item)
                    list_widget.scrollToItem(item)
                    return

        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            item_type = item.data(self.TYPE_ROLE)
            if item_type == 'song':
                if item.data(self.PATH_ROLE) == file_path:
                    self.tabs.setCurrentIndex(0)
                    self.list_widget.setCurrentItem(item)
                    self.list_widget.scrollToItem(item)
                    return
            elif item_type == 'album':
                album = item.data(self.ALBUM_ROLE)
                if album and file_path in album['songs']:
                    self.tabs.setCurrentIndex(0)
                    if not album['expanded']:
                        self._expand_album(item)
                    for song_row in range(row + 1, self.list_widget.count()):
                        song_item = self.list_widget.item(song_row)
                        if (
                            song_item.data(self.ALBUM_REF_ROLE) == album['id']
                            and song_item.data(self.PATH_ROLE) == file_path
                        ):
                            self.list_widget.setCurrentItem(song_item)
                            self.list_widget.scrollToItem(song_item)
                            return

    def get_playable_paths(self):
        return list(self._play_order)

    def get_session_paths(self):
        return list(self._session_entries)

    def _on_tab_changed(self, tab_index):
        self.pinned_header.setVisible(
            tab_index == 0 and self._active_album_id is not None
        )

    def _update_album_item_text(self, item):
        album = item.data(self.ALBUM_ROLE)
        if not album:
            return
        count = len(album['songs'])
        song_word = "song" if count == 1 else "songs"
        item.setText(f"{album['name']} - {count} {song_word}")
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
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            item_type = item.data(self.TYPE_ROLE)
            album = item.data(self.ALBUM_ROLE)
            if item_type == 'song':
                visible = (
                    self._active_album_id is None
                    or item.data(self.ALBUM_REF_ROLE) == self._active_album_id
                )
                title = item.data(self.TITLE_ROLE) or item.text()
            else:
                visible = self._active_album_id is None
                title = album.get('name', '') if album else item.text()
                if query and album:
                    visible = visible and self._album_matches_query(album, query)
            if query and item_type == 'song' and query not in str(title).casefold():
                visible = False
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

    @staticmethod
    def _album_matches_query(album, query):
        if query in str(album.get('name', '')).casefold():
            return True
        return any(
            query in os.path.splitext(os.path.basename(song_path))[0].casefold()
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
            QIcon(resource_path("assets/icons/folder-music.png")), "Set Cover Photo..."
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
        else:
            self._song_context_menu(item, pos, list_widget)

    def _album_context_menu(self, item, pos, list_widget=None):
        list_widget = list_widget or self.list_widget
        menu = QMenu(self.parent)
        cover_action = menu.addAction(
            QIcon(resource_path("assets/icons/folder-music.png")), "Set Cover Photo..."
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
        import_lrc = menu.addAction(QIcon(resource_path("assets/icons/lyrics.png")), "Import Lyrics...")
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
            if album['path'] in self._session_entries:
                self._session_entries.remove(album['path'])
            for song_path in album['songs']:
                if song_path in self._play_order:
                    self._play_order.remove(song_path)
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
        if song_path in self._session_entries:
            self._session_entries.remove(song_path)
        if song_path in self._play_order:
            self._play_order.remove(song_path)
        self.parent.on_playlist_changed()

    def _remove_song_from_album(self, item):
        album_id = item.data(self.ALBUM_REF_ROLE)
        song_path = item.data(self.PATH_ROLE)

        row = self.list_widget.row(item)
        self.list_widget.takeItem(row)
        if song_path in self._play_order:
            self._play_order.remove(song_path)

        header_item = self._find_album_header(album_id)
        if header_item:
            album = header_item.data(self.ALBUM_ROLE)
            if song_path in album['songs']:
                album['songs'].remove(song_path)
            header_item.setData(self.ALBUM_ROLE, album)
            self._update_album_item_text(header_item)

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
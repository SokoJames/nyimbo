import os
import re
from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QMenu, QFileDialog, QMessageBox
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QFont, QIcon, QPixmap
from core.utils import resource_path
from mutagen import File as MutagenFile
from mutagen.id3 import ID3, APIC
from mutagen.flac import FLAC
from mutagen.mp4 import MP4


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
        add_btn.setToolTip("Add folder (as album) or files (as singles)")
        add_btn.setStyleSheet("QPushButton { background: transparent; border: none; }")
        add_btn.clicked.connect(self._add_files)
        header_layout.addWidget(add_btn)

        layout.addWidget(header)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("playlistWidget")
        self.list_widget.setIconSize(QSize(48, 48))
        self.list_widget.setSpacing(2)
        self.list_widget.setMouseTracking(False)
        self.list_widget.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, False)
        
        self.list_widget.itemDoubleClicked.connect(self._item_double_clicked)
        self.list_widget.itemChanged.connect(self._on_item_changed)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._context_menu)
        self.list_widget.keyPressEvent = self._list_key_press

        self.list_widget.setAcceptDrops(True)
        self.list_widget.dragEnterEvent = self._drag_enter
        self.list_widget.dragMoveEvent = self._drag_move
        self.list_widget.dropEvent = self._handle_drop

        layout.addWidget(self.list_widget)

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

    def _list_key_press(self, event):
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            QListWidget.keyPressEvent(self.list_widget, event)
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.parent.keyPressEvent(event)
        elif event.key() == Qt.Key.Key_Space:
            self.parent.keyPressEvent(event)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            current = self.list_widget.currentItem()
            if current:
                self._item_double_clicked(current)
        else:
            QListWidget.keyPressEvent(self.list_widget, event)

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
                "Media Files (*.mp3 *.wav *.ogg *.flac *.m4a *.mp4 *.avi *.mkv *.mov *.webm);;Audio Files (*.mp3 *.wav *.ogg *.flac *.m4a);;Video Files (*.mp4 *.avi *.mkv *.mov *.webm);;All Files (*)"
            )
            for fp in file_paths:
                self.add_item(fp)
            if file_paths and not self.parent.audio.file_path:
                self.parent.load_audio(file_paths[0])

    def add_item(self, file_path):
        """Add a standalone song or video at the top level."""
        display_title = self._get_display_title(file_path)
        is_video = self._is_video_file(file_path)
        
        # Add video indicator to title
        if is_video:
            display_title = f"🎬 {display_title}"
            
        num = self._count_singles() + 1
        item = QListWidgetItem(f"{num}. {display_title}")
        item.setData(self.TYPE_ROLE, 'single')
        item.setData(self.PATH_ROLE, file_path)
        item.setData(self.TITLE_ROLE, display_title)
        item.setData(self.IS_VIDEO_ROLE, is_video)
        
        # Set video icon if available
        if is_video:
            item.setIcon(QIcon(resource_path("assets/icons/video.png")))
        
        self.list_widget.addItem(item)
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
        self._update_album_item_text(item)

        if not self.parent.audio.file_path:
            self.parent.load_audio(audio_files[0])

        self.parent.on_playlist_changed()

    def _count_singles(self):
        count = 0
        for i in range(self.list_widget.count()):
            if self.list_widget.item(i).data(self.TYPE_ROLE) == 'single':
                count += 1
        return count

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
        """Create an icon from cover art, preserving original colors."""
        if cover_path and os.path.exists(cover_path):
            try:
                pixmap = QPixmap(cover_path)
                if not pixmap.isNull():
                    icon_size = self.list_widget.iconSize()
                    pixmap = pixmap.scaled(
                        icon_size,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation
                    )
                    return QIcon(pixmap)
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
        row = self.list_widget.row(item)

        for i, song_path in enumerate(album['songs']):
            display_title = self._get_display_title(song_path)
            is_video = self._is_video_file(song_path)
            
            if is_video:
                display_title = f"🎬 {display_title}"
                
            song_item = QListWidgetItem("      " + display_title)
            song_item.setData(self.TYPE_ROLE, 'song')
            song_item.setData(self.PATH_ROLE, song_path)
            song_item.setData(self.ALBUM_REF_ROLE, album['id'])
            song_item.setData(self.TITLE_ROLE, display_title)
            song_item.setData(self.IS_VIDEO_ROLE, is_video)
            
            if is_video:
                song_item.setIcon(QIcon(resource_path("assets/icons/video.png")))
                
            self.list_widget.insertItem(row + 1 + i, song_item)

        album['expanded'] = True
        item.setData(self.ALBUM_ROLE, album)
        self._update_album_item_text(item)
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
        self._update_album_item_text(item)
        if was_playing_from_album:
            self.list_widget.setCurrentItem(item)

    def set_playing_path(self, file_path):
        """Select and reveal the playlist row for the currently playing file."""
        self._playing_path = file_path
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            item_type = item.data(self.TYPE_ROLE)
            if item_type in ('single', 'song'):
                if item.data(self.PATH_ROLE) == file_path:
                    self.list_widget.setCurrentItem(item)
                    self.list_widget.scrollToItem(item)
                    return
            elif item_type == 'album':
                album = item.data(self.ALBUM_ROLE)
                if album and file_path in album['songs']:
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

    def _update_album_item_text(self, item):
        album = item.data(self.ALBUM_ROLE)
        if not album:
            return
        arrow = "▼" if album['expanded'] else "▶"
        count = len(album['songs'])
        song_word = "song" if count == 1 else "songs"
        item.setText(f"{arrow}  {album['name']}  ({count} {song_word})")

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

    def _context_menu(self, pos):
        item = self.list_widget.itemAt(pos)
        if not item:
            return

        item_type = item.data(self.TYPE_ROLE)
        if item_type == 'album':
            self._album_context_menu(item, pos)
        else:
            self._song_context_menu(item, pos)

    def _album_context_menu(self, item, pos):
        menu = QMenu(self.parent)
        cover_action = menu.addAction(
            QIcon(resource_path("assets/icons/folder-music.png")), "Set Cover Photo..."
        )
        menu.addSeparator()
        remove_action = menu.addAction("Remove Album")

        action = menu.exec(self.list_widget.mapToGlobal(pos))

        if action == cover_action:
            self._set_album_cover(item)
        elif action == remove_action:
            self._remove_album(item)

    def _song_context_menu(self, item, pos):
        menu = QMenu(self.parent)
        import_lrc = menu.addAction(QIcon(resource_path("assets/icons/lyrics.png")), "Import Lyrics...")
        menu.addSeparator()
        remove_action = menu.addAction("Remove from Playlist")

        action = menu.exec(self.list_widget.mapToGlobal(pos))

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
            self.parent.on_playlist_changed()

    # ---------- removal ----------

    def _remove_album(self, item):
        album = item.data(self.ALBUM_ROLE)
        if album and album.get('expanded'):
            self._collapse_album(item)
        row = self.list_widget.row(item)
        self.list_widget.takeItem(row)
        self.parent.on_playlist_changed()

    def _remove_single(self, item):
        row = self.list_widget.row(item)
        self.list_widget.takeItem(row)

        counter = 1
        for i in range(self.list_widget.count()):
            it = self.list_widget.item(i)
            if it.data(self.TYPE_ROLE) == 'single':
                title = it.data(self.TITLE_ROLE)
                if title:
                    it.setText(f"{counter}. {title}")
                counter += 1
        self.parent.on_playlist_changed()

    def _remove_song_from_album(self, item):
        album_id = item.data(self.ALBUM_REF_ROLE)
        song_path = item.data(self.PATH_ROLE)

        row = self.list_widget.row(item)
        self.list_widget.takeItem(row)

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
import os
from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QMenu, QFileDialog
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QFont, QIcon, QKeyEvent
from core.utils import resource_path


class PlaylistPanel:
    AUDIO_EXTENSIONS = ('.mp3', '.wav', '.ogg', '.flac', '.m4a', '.wma')
    
    def __init__(self, parent):
        self.parent = parent
        self.frame = QFrame()
        self.frame.setObjectName("leftPanel")
        self.frame.setMinimumWidth(200)
        self.frame.setMaximumWidth(350)
        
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
        add_btn.setToolTip("Add folder or files")
        add_btn.setStyleSheet("QPushButton { background: transparent; border: none; }")
        add_btn.clicked.connect(self._add_files)
        header_layout.addWidget(add_btn)
        
        layout.addWidget(header)
        
        self.list_widget = QListWidget()
        self.list_widget.setObjectName("playlistWidget")
        self.list_widget.itemDoubleClicked.connect(self.parent.playlist_item_clicked)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._context_menu)
        self.list_widget.keyPressEvent = self._list_key_press
        layout.addWidget(self.list_widget)
    
    def _list_key_press(self, event):
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            QListWidget.keyPressEvent(self.list_widget, event)
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.parent.keyPressEvent(event)
        elif event.key() == Qt.Key.Key_Space:
            self.parent.keyPressEvent(event)
        else:
            QListWidget.keyPressEvent(self.list_widget, event)
    
    def _add_files(self):
        """Open folder dialog first. If cancelled, open file dialog."""
        folder = QFileDialog.getExistingDirectory(
            self.parent, "Select Folder (Cancel to pick files)", "",
            QFileDialog.Option.ShowDirsOnly
        )
        
        if folder:
            audio_files = []
            for root, dirs, files in os.walk(folder):
                for file in sorted(files):
                    if file.lower().endswith(self.AUDIO_EXTENSIONS):
                        audio_files.append(os.path.join(root, file))
            
            for fp in audio_files:
                self.add_item(fp)
            
            if audio_files and not self.parent.audio.file_path:
                self.parent.load_audio(audio_files[0])
        else:
            file_paths, _ = QFileDialog.getOpenFileNames(
                self.parent, "Open Audio Files", "",
                "Audio Files (*.mp3 *.wav *.ogg *.flac *.m4a);;All Files (*)"
            )
            for fp in file_paths:
                self.add_item(fp)
            if file_paths and not self.parent.audio.file_path:
                self.parent.load_audio(file_paths[0])
    
    def _context_menu(self, pos):
        item = self.list_widget.itemAt(pos)
        if not item:
            return
        
        menu = QMenu(self.parent)
        import_lrc = menu.addAction(QIcon(resource_path("assets/icons/lyrics.png")), "Import Lyrics...")
        menu.addSeparator()
        remove_action = menu.addAction("Remove from Playlist")
        
        action = menu.exec(self.list_widget.mapToGlobal(pos))
        
        if action == import_lrc:
            self.parent.open_lrc_file()
        elif action == remove_action:
            self._remove_item(item)
    
    def _remove_item(self, item):
        row = self.list_widget.row(item)
        self.list_widget.takeItem(row)
        
        for i in range(self.list_widget.count()):
            current_item = self.list_widget.item(i)
            text = current_item.text()
            if '. ' in text:
                text = text.split('. ', 1)[1]
            current_item.setText(f"{i + 1}. {text}")
        self.parent.on_playlist_changed()
    
    def add_item(self, file_path):
        file_name = os.path.basename(file_path)
        num = self.list_widget.count() + 1
        item = QListWidgetItem(f"{num}. {file_name}")
        item.setData(Qt.ItemDataRole.UserRole, file_path)
        self.list_widget.addItem(item)
        self.parent.on_playlist_changed()
    
    def get_frame(self):
        return self.frame
    
    def get_list(self):
        return self.list_widget
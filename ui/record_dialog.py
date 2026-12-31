from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QFileDialog, QMessageBox, QSpinBox
)
from PyQt6.QtCore import Qt, pyqtSlot
from PyQt6.QtGui import QFont
from core.video_recorder import VideoExportWorker


class RecordDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.recorder = parent.video_recorder
        self._export_worker = None
        self.setWindowTitle("Export Lyrics Video")
        self.setMinimumSize(420, 200)
        self.setModal(False)
        
        self._setup_ui()
        self._apply_theme()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)
        
        title = QLabel("Export Lyrics Video")
        title.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        
        info = QLabel("Recorded frames are ready for export.\nRequires FFmpeg installed on your system.")
        info.setFont(QFont("Segoe UI", 10))
        info.setWordWrap(True)
        info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(info)
        
        # Settings
        settings_layout = QHBoxLayout()
        settings_layout.setSpacing(10)
        settings_layout.addStretch()
        settings_layout.addWidget(QLabel("FPS:"))
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(15, 60)
        self.fps_spin.setValue(30)
        settings_layout.addWidget(self.fps_spin)
        settings_layout.addStretch()
        layout.addLayout(settings_layout)
        
        self.progress = QProgressBar()
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        
        self.status_label = QLabel("Ready to export")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setFont(QFont("Segoe UI", 9))
        layout.addWidget(self.status_label)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        
        self.record_btn = QPushButton("Record Again")
        self.record_btn.setObjectName("recordBtn")
        self.record_btn.clicked.connect(self._record_again)
        self.record_btn.setMinimumHeight(35)
        
        self.export_btn = QPushButton("Export Video...")
        self.export_btn.clicked.connect(self._export_video)
        self.export_btn.setMinimumHeight(35)
        
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.accept)
        self.close_btn.setMinimumHeight(35)
        
        btn_layout.addWidget(self.record_btn)
        btn_layout.addWidget(self.export_btn)
        btn_layout.addWidget(self.close_btn)
        layout.addLayout(btn_layout)
    
    def _apply_theme(self):
        if self.parent and hasattr(self.parent, 'dark_mode'):
            dark = self.parent.dark_mode
        else:
            dark = True
        
        if dark:
            bg = "#1a1a1a"
            surface = "#252525"
            text = "#e0e0e0"
            accent = "#f0f0f0"
            border = "#333333"
            input_bg = "#2d2d2d"
            record_color = "#4a4a4a"
        else:
            bg = "#f5f5f5"
            surface = "#ffffff"
            text = "#333333"
            accent = "#3f3f3f"
            border = "#d0d0d0"
            input_bg = "#ffffff"
            record_color = "#4a4a4a"
        
        self.setStyleSheet(f"""
            QDialog {{ background-color: {bg}; }}
            QLabel {{ color: {text}; background: transparent; }}
            QSpinBox {{ background-color: {input_bg}; color: {text}; border: 1px solid {border}; border-radius: 4px; padding: 4px 8px; }}
            QPushButton {{ background-color: {surface}; color: {text}; border: 1px solid {border}; border-radius: 4px; padding: 8px 16px; }}
            QPushButton:hover {{ background-color: {border}; }}
            QPushButton:disabled {{ opacity: 0.5; }}
            #recordBtn {{ background-color: {record_color}; color: white; border: none; font-weight: bold; }}
            QProgressBar {{ background-color: {input_bg}; border: 1px solid {border}; border-radius: 4px; text-align: center; }}
            QProgressBar::chunk {{ background-color: {accent}; border-radius: 3px; }}
        """)
    
    def _record_again(self):
        self.recorder.cleanup()
        self.accept()
        self.parent.header._toggle_recording()
    
    def _export_video(self):
        if self._export_worker is not None and self._export_worker.isRunning():
            return
        if (
            self.parent._video_export_worker is not None
            and self.parent._video_export_worker.isRunning()
        ):
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self, "Export Video", "nyimbo_lyrics.mp4",
            "MP4 Video (*.mp4);;All Files (*)"
        )
        if file_path:
            self.status_label.setText("Exporting in the background...")
            self.export_btn.setEnabled(False)
            self.record_btn.setEnabled(False)
            self.close_btn.setEnabled(False)
            self.progress.setRange(0, 0)
            self._export_worker = VideoExportWorker(
                self.recorder,
                file_path,
                self.parent.audio.file_path,
                self.fps_spin.value(),
                parent=self.parent,
            )
            self.parent._video_export_worker = self._export_worker
            rec_btn = getattr(self.parent.header, "record_btn", None)
        if rec_btn is not None:
            rec_btn.setEnabled(False)
            self._export_worker.export_completed.connect(
                self._on_export_completed
            )
            self._export_worker.start()

    @pyqtSlot(bool, str)
    def _on_export_completed(self, succeeded, result):
        worker = self._export_worker
        self._export_worker = None
        if worker is not None:
            worker.wait()
            worker.deleteLater()
        if self.parent._video_export_worker is worker:
            self.parent._video_export_worker = None

        self.recorder.cleanup()
        rec_btn = getattr(self.parent.header, "record_btn", None)
        if rec_btn is not None:
            rec_btn.setEnabled(True)
        self.progress.setRange(0, 100)
        self.progress.setValue(100 if succeeded else 0)
        self.export_btn.setEnabled(True)
        self.record_btn.setEnabled(True)
        self.close_btn.setEnabled(True)
        self._export_worker = None

        if succeeded:
            self.status_label.setText("Export complete!")
            QMessageBox.information(self, "Success", f"Video saved to:\n{result}")
        else:
            self.status_label.setText("Export failed")
            QMessageBox.critical(self, "Error", f"Export failed:\n{result}")

    def accept(self):
        if self._export_worker is not None and self._export_worker.isRunning():
            return
        super().accept()

    def reject(self):
        if self._export_worker is not None and self._export_worker.isRunning():
            return
        super().reject()
    
    def closeEvent(self, event):
        if self._export_worker is not None and self._export_worker.isRunning():
            event.ignore()
            return
        self.recorder.cleanup()
        event.accept()
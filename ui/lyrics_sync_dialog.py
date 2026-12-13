import os
import re

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QPlainTextEdit, QFileDialog, QMessageBox, QListWidget, QListWidgetItem,
    QToolButton, QStyle
)
from PyQt6.QtCore import Qt, QTimer, QSize, pyqtSignal
from PyQt6.QtGui import QFont, QIcon
from core.utils import high_quality_icon, resource_path


class EnterSyncList(QListWidget):
    def __init__(self, sync_callback, parent=None):
        super().__init__(parent)
        self._sync_callback = sync_callback

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._sync_callback()
            event.accept()
            return
        super().keyPressEvent(event)


class LyricsSyncDialog(QDialog):
    check_online_requested = pyqtSignal()

    def __init__(
        self,
        parent,
        audio_path,
        get_position,
        initial_content="",
        start_playback=None,
        pause_playback=None,
        is_song_done=None,
    ):
        super().__init__(parent)
        if parent:
            self.setStyleSheet(parent.styleSheet())
        self.audio_path = audio_path
        self.get_position = get_position
        self._start_playback = start_playback or parent.toggle_playback
        self._pause_playback = pause_playback or parent.toggle_playback
        self._is_song_done = is_song_done or (lambda: False)
        self.synced_lyrics = ""
        self._line_times = []
        self._sync_history = []
        self._sync_started = False
        self._song_done = False
        self._setup_ui()
        if initial_content:
            self.lyrics_edit.setPlainText(initial_content)
        self.position_timer = QTimer(self)
        self.position_timer.timeout.connect(self._update_playback_position)
        self.finished.connect(self.position_timer.stop)
        self.position_timer.start(100)

    def _request_online_lookup(self):
        self.online_status_label.setText("Checking online...")
        self.online_button.setEnabled(False)
        self.check_online_requested.emit()

    def set_online_lookup_result(self, content=None, error=None):
        self.online_button.setEnabled(True)
        if not content:
            self.online_status_label.setText(error or "No online lyrics found.")
            return

        current = self.lyrics_edit.toPlainText().strip()
        if current and current != content.strip():
            answer = QMessageBox.question(
                self,
                "Use online lyrics?",
                "Online lyrics were found. Replace and save the lyrics currently in the editor?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.online_status_label.setText("Current lyrics kept.")
                return

        self.lyrics_edit.setPlainText(content)
        self.synced_lyrics = content
        self.accept()

    def _setup_ui(self):
        self.setWindowTitle("Re-sync Lyrics")
        self.setMinimumSize(600, 500)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        heading = QLabel("Sync lyrics to this track")
        heading.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(heading)

        self.playback_label = QLabel("Playback position: 00:00.00")
        self.playback_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.playback_label)

        self.lyrics_edit = QPlainTextEdit()
        self.lyrics_edit.setPlaceholderText("Paste lyrics here, one line at a time...")
        self.lyrics_edit.textChanged.connect(self._lyrics_changed)
        self.lyrics_edit.setMinimumHeight(130)
        layout.addWidget(self.lyrics_edit, 1)

        self.line_list = EnterSyncList(self._sync_line)
        self.line_list.setMinimumHeight(150)
        self.line_list.currentRowChanged.connect(self._update_progress)
        layout.addWidget(self.line_list, 1)

        self.progress_label = QLabel("")
        self.progress_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.progress_label)

        self.online_status_label = QLabel("")
        self.online_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.online_status_label)

        controls = QHBoxLayout()
        self.import_button = QToolButton()
        self.import_button.setIcon(
            high_quality_icon(
                resource_path("assets/icons/lyrics.png"), 22, 22
            )
        )
        self.import_button.setIconSize(QSize(22, 22))
        self.import_button.setToolTip("Upload lyrics file")
        self.import_button.setAccessibleName("Upload lyrics file")
        self.import_button.clicked.connect(self._upload_lyrics)
        controls.addWidget(self.import_button)

        self.online_button = QToolButton()
        self.online_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload)
        )
        self.online_button.setToolTip("Check online lyrics again")
        self.online_button.setAccessibleName("Check online lyrics again")
        self.online_button.clicked.connect(self._request_online_lookup)
        controls.addWidget(self.online_button)

        self.start_button = QPushButton("Start Sync")
        self.start_button.setIcon(
            high_quality_icon(resource_path("assets/icons/play.png"), 20, 20)
        )
        self.start_button.clicked.connect(self._start_sync)
        controls.addWidget(self.start_button)

        self.end_button = QPushButton("End Sync")
        self.end_button.setIcon(
            high_quality_icon(resource_path("assets/icons/stop.png"), 20, 20)
        )
        self.end_button.clicked.connect(self._end_sync)
        self.end_button.setEnabled(False)
        controls.addWidget(self.end_button)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setIcon(
            high_quality_icon(resource_path("assets/icons/exit.png"), 20, 20)
        )
        self.cancel_button.clicked.connect(self.reject)
        controls.addWidget(self.cancel_button)
        controls.addStretch()
        layout.addLayout(controls)

    def _update_playback_position(self):
        position_cs = max(0, round(self.get_position() * 100))
        minutes, remainder = divmod(position_cs, 6000)
        seconds, centiseconds = divmod(remainder, 100)
        self.playback_label.setText(
            f"Playback position: {minutes:02d}:{seconds:02d}.{centiseconds:02d}"
        )
        if not self._song_done and self._is_song_done():
            self._song_done = True
            self._sync_started = False
            self._update_progress()

    def _start_sync(self):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        if not lines or self._song_done:
            return
        next_line = next(
            (i for i, time in enumerate(self._line_times) if time is None),
            None,
        )
        if next_line is None:
            return
        self._sync_started = True
        self._start_playback()
        self.line_list.setCurrentRow(next_line)
        self.line_list.setFocus()
        self._update_progress()

    @staticmethod
    def _lines_from_text(text):
        lines = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            while True:
                stripped = re.sub(
                    r'^\[(?:\d+:\d{2}(?:[.,]\d{1,3})?|[a-z]+:[^\]]*)\]\s*',
                    '',
                    line,
                    count=1,
                    flags=re.IGNORECASE,
                )
                if stripped == line:
                    break
                line = stripped
            line = re.sub(r'<\d+:\d{2}(?:[.,]\d{1,3})?>', '', line)
            if line:
                lines.append(line)
        return lines

    def _upload_lyrics(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Upload Lyrics",
            os.path.dirname(self.audio_path),
            "Lyrics Files (*.txt *.lrc);;All Files (*)",
        )
        if not file_path:
            return
        try:
            with open(file_path, "r", encoding="utf-8-sig") as lyrics_file:
                self.lyrics_edit.setPlainText(lyrics_file.read())
        except (OSError, UnicodeError) as exc:
            QMessageBox.warning(self, "Could not read lyrics", str(exc))

    def _lyrics_changed(self):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        if not self._sync_history:
            self._line_times = [None] * len(lines)
            self._refresh_line_list(lines)

        self._update_progress()

    def _refresh_line_list(self, lines):
        current_row = self.line_list.currentRow()
        self.line_list.blockSignals(True)
        self.line_list.clear()
        for index, line in enumerate(lines):
            position_cs = self._line_times[index] if index < len(self._line_times) else None
            if position_cs is None:
                status = ""
            else:
                minutes, remainder = divmod(position_cs, 6000)
                seconds, centiseconds = divmod(remainder, 100)
                status = f"{minutes:02d}:{seconds:02d}.{centiseconds:02d}"
            item = QListWidgetItem(f"{index + 1:02d}   {status:<9}   {line}")
            item.setData(Qt.ItemDataRole.UserRole, index)
            self.line_list.addItem(item)
        if lines:
            self.line_list.setCurrentRow(min(max(current_row, 0), len(lines) - 1))
        self.line_list.blockSignals(False)

    def _update_progress(self, _row=None):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        total = len(lines)
        synced = sum(position is not None for position in self._line_times)
        selected = self.line_list.currentRow()

        self.lyrics_edit.setEnabled(not self._sync_started and not self._sync_history)
        self.import_button.setEnabled(not self._sync_started and not self._sync_history)
        self.online_button.setEnabled(
            not self._sync_started and not self._sync_history
        )
        completed = synced == total and total > 0
        self.start_button.setText("Syncing..." if self._sync_started else "Start Sync")
        self.start_button.setEnabled(
            not self._sync_started and not self._song_done and not completed and total > 0
        )
        self.end_button.setEnabled(self._sync_started or synced > 0)

        if self._song_done:
            self.progress_label.setText(
                f"Song ended · {synced}/{total} synced"
            )
        elif completed:
            self.progress_label.setText(f"All {total} lines synced")
        elif total == 0:
            self.progress_label.setText("")
        elif selected >= 0:
            self.progress_label.setText(f"{selected + 1}/{total}")

    def _sync_line(self):
        if not self._sync_started or self._song_done:
            return
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        line_index = self.line_list.currentRow()
        if line_index < 0 or line_index >= len(lines):
            return

        position_cs = max(0, round(self.get_position() * 100))
        previous_time = self._line_times[line_index]
        earlier_times = [t for t in self._line_times[:line_index] if t is not None]
        later_times = [t for t in self._line_times[line_index + 1:] if t is not None]
        if earlier_times and position_cs < max(earlier_times):
            QMessageBox.warning(
                self, "Sync position moved backwards",
                "Sync this line after the previous lyric line, or undo that timing first.",
            )
            return
        if later_times and position_cs > min(later_times):
            QMessageBox.warning(
                self, "Sync position is too late",
                "Sync this line before the next lyric line, or undo that timing first.",
            )
            return
        self._sync_history.append((line_index, previous_time))
        self._line_times[line_index] = position_cs
        self._refresh_line_list(lines)
        all_synced = all(time is not None for time in self._line_times)
        if all_synced:
            self._sync_started = False
            self._pause_playback()
        next_index = next(
            (i for i, time in enumerate(self._line_times) if time is None),
            line_index,
        )
        self.line_list.setCurrentRow(next_index)
        self._update_progress()

    def _end_sync(self):
        lines = self._lines_from_text(self.lyrics_edit.toPlainText())
        synced_count = sum(position is not None for position in self._line_times)
        if self._sync_started:
            self._pause_playback()
        self._sync_started = False
        self._update_progress()
        if not lines or synced_count == 0:
            QMessageBox.information(
                self, "No synced lines", "Timestamp at least one lyric line before ending sync."
            )
            return
        answer = QMessageBox.question(
            self,
            "Save synced lyrics?",
            f"Save {synced_count} of {len(lines)} synced lines to this song?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.reject()
            return
        self.synced_lyrics = self._build_lrc(lines)
        self.accept()

    def _build_lrc(self, lines):
        lrc_lines = []
        for position_cs, text in zip(self._line_times, lines):
            if position_cs is None:
                continue
            minutes, remainder = divmod(position_cs, 6000)
            seconds, centiseconds = divmod(remainder, 100)
            lrc_lines.append(f"[{minutes:02d}:{seconds:02d}.{centiseconds:02d}]{text}")
        return "\n".join(lrc_lines)

class LyricsTimingDialog(QDialog):
    def __init__(self, parent, timing_offset, on_change):
        super().__init__(parent)
        if parent:
            self.setStyleSheet(parent.styleSheet())
        self.timing_offset = float(timing_offset)
        self._initial_offset = float(timing_offset)
        self._on_change = on_change
        self.resync_requested = False
        self.setWindowTitle("Adjust Lyrics Timing")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        heading = QLabel("Adjust lyric timing")
        heading.setFont(QFont("Segoe UI", 15, QFont.Weight.Bold))
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(heading)

        instructions = QLabel(
            "Use the timing buttons while the song plays. Changes preview immediately."
        )
        instructions.setWordWrap(True)
        instructions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(instructions)

        self.offset_label = QLabel()
        self.offset_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.offset_label.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        layout.addWidget(self.offset_label)

        fine_buttons = QHBoxLayout()
        earlier_fine = QPushButton("Earlier 0.1 s")
        earlier_fine.clicked.connect(lambda: self._adjust(100))
        fine_buttons.addWidget(earlier_fine)
        later_fine = QPushButton("Later 0.1 s")
        later_fine.clicked.connect(lambda: self._adjust(-100))
        fine_buttons.addWidget(later_fine)
        layout.addLayout(fine_buttons)

        coarse_buttons = QHBoxLayout()
        earlier_coarse = QPushButton("Earlier 0.5 s")
        earlier_coarse.clicked.connect(lambda: self._adjust(500))
        coarse_buttons.addWidget(earlier_coarse)
        later_coarse = QPushButton("Later 0.5 s")
        later_coarse.clicked.connect(lambda: self._adjust(-500))
        coarse_buttons.addWidget(later_coarse)
        layout.addLayout(coarse_buttons)

        actions = QHBoxLayout()
        resync_button = QPushButton("Re-sync lines...")
        resync_button.clicked.connect(self._request_resync)
        actions.addWidget(resync_button)
        reset_button = QPushButton("Reset")
        reset_button.clicked.connect(self._reset)
        actions.addWidget(reset_button)
        actions.addStretch()
        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        actions.addWidget(cancel_button)
        done_button = QPushButton("Done")
        done_button.clicked.connect(self.accept)
        actions.addWidget(done_button)
        layout.addLayout(actions)
        self._update_label()

    def _adjust(self, amount_ms):
        self.timing_offset += amount_ms
        self._on_change(self.timing_offset)
        self._update_label()

    def _reset(self):
        self.timing_offset = 0.0
        self._on_change(self.timing_offset)
        self._update_label()

    def _request_resync(self):
        self.resync_requested = True
        self.accept()

    def _update_label(self):
        lyric_shift_ms = -self.timing_offset
        direction = "later" if lyric_shift_ms > 0 else "earlier"
        self.offset_label.setText(
            f"Lyrics: {abs(int(lyric_shift_ms))} ms {direction}"
            if lyric_shift_ms
            else "Lyrics timing: aligned"
        )

    def reject(self):
        self._on_change(self._initial_offset)
        super().reject()

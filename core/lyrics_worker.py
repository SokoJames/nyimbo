from PyQt6.QtCore import QThread, pyqtSignal


class LyricsFetchWorker(QThread):
    """Runs the online lyrics search/download off the UI thread.

    Only ever holds a reference to the one lyrics string it fetched (never
    the whole history of a session), and is discarded once consumed - kept
    deliberately lightweight/short-lived for memory efficiency.
    """
    finished = pyqtSignal(str, object, str, str)  # file_path, content_or_None, artist, title

    def __init__(self, lyrics_engine, file_path: str, artist: str, title: str):
        super().__init__()
        self.lyrics_engine = lyrics_engine
        self.file_path = file_path
        self.artist = artist
        self.title = title

    def run(self):
        content = self.lyrics_engine.download_lrc(self.file_path, self.artist, self.title)
        self.finished.emit(self.file_path, content, self.artist, self.title)

from PyQt6.QtCore import QThread


class LyricsFetchWorker(QThread):
    """Runs the online lyrics search/download off the UI thread.

    Only ever holds a reference to the one lyrics string it fetched (never
    the whole history of a session), and is discarded once consumed - kept
    deliberately lightweight/short-lived for memory efficiency.
    """
    def __init__(
        self,
        lyrics_engine,
        file_path: str,
        artist: str,
        title: str,
        manual: bool = False,
        force: bool = False,
        persist: bool = True,
        sync_dialog=None,
    ):
        super().__init__()
        self.lyrics_engine = lyrics_engine
        self.file_path = file_path
        self.artist = artist
        self.title = title
        self.manual = manual
        self.force = force
        self.persist = persist
        self.sync_dialog = sync_dialog
        self.content = None
        self.error = None

    def run(self):
        try:
            if self.force or not self.persist:
                self.content = self.lyrics_engine.download_lrc(
                    self.file_path,
                    self.artist,
                    self.title,
                    force=self.force,
                    persist=self.persist,
                )
            else:
                self.content = self.lyrics_engine.download_lrc(
                    self.file_path, self.artist, self.title
                )
        except Exception as exc:
            self.error = exc

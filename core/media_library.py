import ctypes
import os
import re
import threading

from mutagen import File as MutagenFile, MutagenError
from PyQt6.QtCore import QObject, QRunnable, pyqtSignal


AUDIO_EXTENSIONS = (".mp3", ".wav", ".ogg", ".flac", ".m4a", ".wma")
VIDEO_EXTENSIONS = (".mp4", ".avi", ".mkv", ".mov", ".webm", ".flv", ".wmv")
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS + VIDEO_EXTENSIONS
SKIPPED_DIRECTORY_NAMES = {
    "$recycle.bin",
    "appdata",
    "cache",
    "caches",
    "node_modules",
    "program files",
    "program files (x86)",
    "programdata",
    "recovery",
    "system volume information",
    "windows",
    "windows.old",
    "windowsapps",
    "__pycache__",
}
UNKNOWN_METADATA_VALUES = {
    "",
    "unknown",
    "unknown title",
    "unknown artist",
    "unknown album",
}
_ALBUM_DISC_SUFFIX_RE = re.compile(
    r"^(?P<base>.+?)\s*(?:"
    r"[\(\[]\s*(?:disc|disk|cd)\s*[-_#.:]?\s*(?P<disc_paren>\d+)(?:\s*/\s*\d+)?\s*[\)\]]"
    r"|(?:[-,:]\s*|\s+)(?:disc|disk|cd)\s*[-_#.:]?\s*(?P<disc_plain>\d+)(?:\s*/\s*\d+)?"
    r")\s*$",
    re.IGNORECASE,
)
_FOLDER_DISC_RE = re.compile(
    r"^(?:disc|disk|cd)\s*[-_#.:]?\s*(\d+)(?:\s*[-_:].*)?$",
    re.IGNORECASE,
)
_FILENAME_DISC_TRACK_RE = re.compile(r"^(\d{1,2})[-._](\d{2,})\b")


class MediaLibraryScanSignals(QObject):
    progress = pyqtSignal(int)
    completed = pyqtSignal(object, int)
    failed = pyqtSignal(str)


def fixed_drive_roots():
    if os.name == "nt":
        get_logical_drives = ctypes.windll.kernel32.GetLogicalDrives
        get_logical_drives.restype = ctypes.c_uint
        drive_mask = get_logical_drives()
        drive_type = ctypes.windll.kernel32.GetDriveTypeW
        drive_type.argtypes = [ctypes.c_wchar_p]
        drive_type.restype = ctypes.c_uint
        return [
            f"{chr(ord('A') + index)}:\\"
            for index in range(26)
            if drive_mask & (1 << index)
            and drive_type(f"{chr(ord('A') + index)}:\\") == 3
        ]

    return [os.path.expanduser("~")]


def _first_tag(tags, *names):
    if not tags:
        return ""
    for name in names:
        value = tags.get(name)
        if isinstance(value, (list, tuple)):
            value = value[0] if value else ""
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _track_number(value):
    match = re.match(r"\s*(\d+)", str(value or ""))
    return int(match.group(1)) if match else 0


def split_album_disc_name(album_name):
    """Strip a trailing '(Disc 1)' / '- Disk 2' / 'CD 2' suffix and return (base, disc)."""
    text = (album_name or "").strip()
    if not text:
        return "", 0
    match = _ALBUM_DISC_SUFFIX_RE.match(text)
    if not match:
        return text, 0
    disc_value = match.group("disc_paren") or match.group("disc_plain")
    base = (match.group("base") or "").strip()
    if not base:
        return text, 0
    return base, int(disc_value)


def detect_disc_number_from_path(file_path):
    """Detect a disc number from parent folders (e.g. 'Disc 1', 'Disk 2', 'CD 1')."""
    current = os.path.dirname(os.path.abspath(file_path))
    for _ in range(2):
        folder_name = os.path.basename(current).strip()
        if folder_name:
            match = _FOLDER_DISC_RE.match(folder_name)
            if match:
                return int(match.group(1))
        parent = os.path.dirname(current)
        if not parent or parent == current:
            break
        current = parent
    return 0


def _disc_track_from_filename(stem):
    match = _FILENAME_DISC_TRACK_RE.match((stem or "").strip())
    if not match:
        return 0, 0
    return int(match.group(1)), int(match.group(2))


def _is_meaningful_tag(value):
    return (value or "").strip().casefold() not in UNKNOWN_METADATA_VALUES


def read_media_record(file_path):
    path = os.path.abspath(file_path)
    extension = os.path.splitext(path)[1].lower()
    stem = os.path.splitext(os.path.basename(path))[0]
    title = stem
    record = {
        "path": path,
        "title": title,
        "artist": "",
        "album": "",
        "album_artist": "",
        "track_number": 0,
        "disc_number": 0,
        "is_video": extension in VIDEO_EXTENSIONS,
        "has_proper_metadata": False,
    }

    if record["is_video"] or extension not in AUDIO_EXTENSIONS:
        return record

    try:
        media = MutagenFile(path, easy=True)
    except (OSError, MutagenError, ValueError, TypeError):
        return record
    tags = media.tags if media is not None else None
    title_tag = _first_tag(tags, "title")
    artist_tag = _first_tag(tags, "artist")
    raw_album_tag = _first_tag(tags, "album")
    album_artist_tag = _first_tag(
        tags, "albumartist", "album artist", "album_artist"
    )

    album_name, album_disc = split_album_disc_name(raw_album_tag)
    track_number = _track_number(_first_tag(tags, "tracknumber", "track"))
    disc_number = _track_number(_first_tag(tags, "discnumber", "disc"))
    if disc_number <= 0 and album_disc > 0:
        disc_number = album_disc
    if disc_number <= 0:
        disc_number = detect_disc_number_from_path(path)
    if disc_number <= 0:
        file_disc, file_track = _disc_track_from_filename(stem)
        if file_disc > 0:
            disc_number = file_disc
            if track_number <= 0:
                track_number = file_track

    effective_artist = album_artist_tag or artist_tag
    record["title"] = title_tag or title
    record["artist"] = artist_tag
    record["album"] = album_name
    record["album_artist"] = effective_artist
    record["track_number"] = track_number
    record["disc_number"] = disc_number
    record["has_proper_metadata"] = (
        _is_meaningful_tag(title_tag) and _is_meaningful_tag(effective_artist)
    )
    return record


def group_media_records(records):
    albums = {}
    singles = []
    videos = []

    for record in records:
        if record.get("is_video"):
            videos.append(record)
            continue

        album_name = (record.get("album") or "").strip()
        if not album_name:
            singles.append(record)
            continue

        album_artist = (
            record.get("album_artist") or record.get("artist") or ""
        ).strip()
        key = (album_artist.casefold(), album_name.casefold())
        album = albums.get(key)
        if album is None:
            album = {
                "name": album_name,
                "artist": album_artist,
                "songs": [],
            }
            albums[key] = album
        album["songs"].append(record)

    for album in albums.values():
        album["songs"].sort(
            key=lambda record: (
                record.get("disc_number", 0) or 0,
                record.get("track_number", 0) or 0,
                (record.get("title") or "").casefold(),
                (record.get("path") or "").casefold(),
            )
        )

    return (
        sorted(
            albums.values(),
            key=lambda album: (
                album["artist"].casefold(),
                album["name"].casefold(),
            ),
        ),
        sorted(singles, key=lambda record: record["title"].casefold()),
        sorted(videos, key=lambda record: record["title"].casefold()),
    )


def scan_media_roots(
    roots,
    cancel_event=None,
    progress_callback=None,
    include_videos=True,
    require_metadata=False,
):
    cancel_event = cancel_event or threading.Event()
    records = []
    skipped_directories = []
    seen_paths = set()

    def on_walk_error(error):
        skipped_directories.append(getattr(error, "filename", "") or "")

    for root in roots:
        if cancel_event.is_set():
            break
        if not os.path.isdir(root):
            skipped_directories.append(root)
            continue

        for current_root, directories, filenames in os.walk(
            root, onerror=on_walk_error
        ):
            if cancel_event.is_set():
                break
            directories[:] = sorted(
                name
                for name in directories
                if name.casefold() not in SKIPPED_DIRECTORY_NAMES
                and not name.startswith(".")
            )
            for filename in sorted(filenames):
                if cancel_event.is_set():
                    break
                extension = os.path.splitext(filename)[1].lower()
                if extension not in MEDIA_EXTENSIONS:
                    continue
                is_video = extension in VIDEO_EXTENSIONS
                if is_video and not include_videos:
                    continue
                path = os.path.abspath(os.path.join(current_root, filename))
                normalized_path = os.path.normcase(path)
                if normalized_path in seen_paths:
                    continue
                seen_paths.add(normalized_path)
                try:
                    record = read_media_record(path)
                except (OSError, MutagenError, ValueError, TypeError):
                    record = {
                        "path": path,
                        "title": os.path.splitext(filename)[0],
                        "artist": "",
                        "album": "",
                        "album_artist": "",
                        "track_number": 0,
                        "disc_number": 0,
                        "is_video": is_video,
                        "has_proper_metadata": False,
                    }
                if require_metadata and not record.get("has_proper_metadata"):
                    continue
                records.append(record)
                if progress_callback and len(records) % 100 == 0:
                    progress_callback(len(records))

    albums, singles, videos = group_media_records(records)
    records = [
        record
        for album in albums
        for record in album["songs"]
    ] + singles + videos
    return records, skipped_directories


class MediaLibraryScanWorker(QRunnable):
    def __init__(self, roots=None, include_videos=False, require_metadata=True):
        super().__init__()
        self.roots = roots if roots is not None else fixed_drive_roots()
        self.include_videos = include_videos
        self.require_metadata = require_metadata
        self.cancel_event = threading.Event()
        self.signals = MediaLibraryScanSignals()

    def cancel(self):
        self.cancel_event.set()

    def run(self):
        try:
            records, skipped = scan_media_roots(
                self.roots,
                self.cancel_event,
                self.signals.progress.emit,
                include_videos=self.include_videos,
                require_metadata=self.require_metadata,
            )
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        if not self.cancel_event.is_set():
            self.signals.completed.emit(records, len(skipped))

import ctypes
import json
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
    "$windows.~bt",
    "$windows.~ws",
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "appdata",
    "build",
    "cache",
    "caches",
    "dist",
    "drivers",
    "env",
    "epic games",
    "inetpub",
    "msocache",
    "node_modules",
    "onedrivetemp",
    "perflogs",
    "program files",
    "program files (x86)",
    "programdata",
    "recovery",
    "site-packages",
    "steamlibrary",
    "system volume information",
    "target",
    "venv",
    "windows",
    "windows.old",
    "windowsapps",
    "winsxs",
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
    batch_ready = pyqtSignal(object)
    completed = pyqtSignal(object, int)
    failed = pyqtSignal(str)


def _media_cache_path():
    base = os.path.join(os.path.expanduser("~"), ".config", "nyimbo")
    return os.path.join(base, "media_library_cache.json")


def load_media_library_cache():
    """Load cached {norm_path: {mtime_ns, size, record}} entries from disk."""
    path = _media_cache_path()
    try:
        if not os.path.isfile(path):
            return {}
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            return {}
        return data
    except (OSError, json.JSONDecodeError, ValueError):
        return {}


def save_media_library_cache(cache):
    """Persist scanned media metadata so subsequent launches load instantly."""
    path = _media_cache_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp_path = path + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(cache, handle)
        os.replace(temp_path, path)
    except OSError:
        pass


def fixed_drive_roots():
    if os.name == "nt":
        get_logical_drives = ctypes.windll.kernel32.GetLogicalDrives
        get_logical_drives.restype = ctypes.c_uint
        drive_mask = get_logical_drives()
        drive_type = ctypes.windll.kernel32.GetDriveTypeW
        drive_type.argtypes = [ctypes.c_wchar_p]
        drive_type.restype = ctypes.c_uint
        drives = [
            f"{chr(ord('A') + index)}:\\"
            for index in range(26)
            if drive_mask & (1 << index)
            and drive_type(f"{chr(ord('A') + index)}:\\") == 3
        ]
        # Scan common user media folders first so songs appear quickly before
        # walking the rest of the drive.
        home = os.path.expanduser("~")
        preferred = [
            os.path.join(home, name)
            for name in ("Music", "Downloads", "Videos", "Desktop", "Documents")
            if os.path.isdir(os.path.join(home, name))
        ]
        for drive in drives:
            for name in ("Music", "Songs", "Audio", "Media"):
                candidate = os.path.join(drive, name)
                if os.path.isdir(candidate):
                    preferred.append(candidate)
        ordered = []
        seen = set()
        for path in preferred + drives:
            key = os.path.normcase(os.path.abspath(path))
            if key not in seen:
                seen.add(key)
                ordered.append(path)
        return ordered

    return [os.path.expanduser("~")]


def _cover_cache_dir():
    base = os.path.join(os.path.expanduser("~"), ".config", "nyimbo", "cover_cache")
    try:
        os.makedirs(base, exist_ok=True)
    except OSError:
        pass
    return base


def _detect_image_ext(data):
    if not data:
        return ".jpg"
    head = bytes(data[:12])
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return ".webp"
    if head.startswith(b"BM"):
        return ".bmp"
    return ".jpg"


def _find_folder_cover(folder_path):
    if not folder_path or not os.path.isdir(folder_path):
        return None
    image_exts = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
    preferred_names = ("cover", "folder", "album", "front")
    try:
        entries = os.listdir(folder_path)
    except (OSError, PermissionError):
        return None
    candidates = [e for e in entries if e.lower().endswith(image_exts)]
    if not candidates:
        return None
    for preferred in preferred_names:
        for candidate in candidates:
            if os.path.splitext(candidate)[0].lower() == preferred:
                return os.path.join(folder_path, candidate)
    return os.path.join(folder_path, sorted(candidates)[0])


def _extract_embedded_cover_bytes(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    if ext in VIDEO_EXTENSIONS:
        return None
    try:
        media = MutagenFile(file_path)
        if media is None:
            return None
        if ext in (".mp3", ".wav"):
            tags = media.tags
            if tags:
                apics = [
                    tag for tag in tags.values()
                    if getattr(tag, "FrameID", None) == "APIC" and getattr(tag, "data", None)
                ]
                if apics:
                    apics.sort(
                        key=lambda tag: (getattr(tag, "type", 0) == 3, len(tag.data)),
                        reverse=True,
                    )
                    return bytes(apics[0].data)
        elif ext == ".flac":
            pics = getattr(media, "pictures", None)
            if pics:
                best = max(
                    pics,
                    key=lambda p: (getattr(p, "type", 0) == 3, len(p.data)),
                )
                return bytes(best.data)
        elif ext in (".m4a", ".mp4"):
            tags = media.tags
            if tags:
                covr = tags.get("covr", [])
                if covr:
                    return bytes(max(covr, key=lambda item: len(bytes(item))))
        elif ext == ".ogg":
            tags = media.tags
            if tags:
                blocks = tags.get("metadata_block_picture", [])
                if blocks:
                    import base64
                    import struct
                    for encoded in blocks:
                        try:
                            raw = base64.b64decode(encoded)
                            pos = 4
                            mime_len = struct.unpack(">I", raw[pos:pos + 4])[0]
                            pos += 4 + mime_len
                            desc_len = struct.unpack(">I", raw[pos:pos + 4])[0]
                            pos += 4 + desc_len + 16
                            pic_len = struct.unpack(">I", raw[pos:pos + 4])[0]
                            pos += 4
                            pic_data = raw[pos:pos + pic_len]
                            if pic_data:
                                return pic_data
                        except Exception:
                            continue
    except Exception:
        return None
    return None


def update_media_library_cache_entry(file_path, record=None):
    """Update or insert one track's metadata entry in the persistent library cache."""
    if not file_path or not os.path.isfile(file_path):
        return None
    abs_path = os.path.abspath(file_path)
    rec = record if record is not None else read_media_record(abs_path)
    try:
        st = os.stat(abs_path)
        cache = load_media_library_cache()
        norm_key = os.path.normcase(abs_path)
        cache[norm_key] = {
            "mtime_ns": getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)),
            "size": st.st_size,
            "record": rec,
        }
        save_media_library_cache(cache)
    except OSError:
        pass
    return rec


def invalidate_album_cover_cache(song_paths, album_key=""):
    """Remove any cached extracted cover image for an album so edits show immediately."""
    import hashlib

    cache_dir = _cover_cache_dir()
    digest_src = album_key or "|".join((song_paths or ())[:3])
    if not digest_src:
        return
    cache_stem = hashlib.sha1(digest_src.encode("utf-8", errors="ignore")).hexdigest()
    for ext in (".jpg", ".png", ".webp", ".bmp"):
        cached_path = os.path.join(cache_dir, cache_stem + ext)
        try:
            if os.path.isfile(cached_path):
                os.remove(cached_path)
        except OSError:
            pass


def extract_and_cache_album_cover(song_paths, album_key=""):
    """Resolve an album cover (folder image or embedded tag) with disk caching."""
    import hashlib

    if not song_paths:
        return None

    # 1. Check loose cover files in song folders (and parent for multi-disc)
    checked_dirs = set()
    for path in song_paths[:5]:
        song_dir = os.path.dirname(path)
        for candidate_dir in (
            song_dir,
            os.path.dirname(song_dir) if detect_disc_number_from_path(path) > 0 else "",
        ):
            if not candidate_dir:
                continue
            norm_dir = os.path.normcase(os.path.abspath(candidate_dir))
            if norm_dir in checked_dirs:
                continue
            checked_dirs.add(norm_dir)
            found = _find_folder_cover(candidate_dir)
            if found:
                return found

    # 2. Check persistent extracted-cover cache
    cache_dir = _cover_cache_dir()
    digest_src = album_key or "|".join(song_paths[:3])
    cache_stem = hashlib.sha1(digest_src.encode("utf-8", errors="ignore")).hexdigest()
    for ext in (".jpg", ".png", ".webp", ".bmp"):
        cached_path = os.path.join(cache_dir, cache_stem + ext)
        if os.path.isfile(cached_path) and os.path.getsize(cached_path) > 0:
            return cached_path

    # 3. Extract embedded art from the first few tracks that have one
    for path in song_paths[:5]:
        data = _extract_embedded_cover_bytes(path)
        if not data:
            continue
        ext = _detect_image_ext(data)
        out_path = os.path.join(cache_dir, cache_stem + ext)
        try:
            temp_path = out_path + ".tmp"
            with open(temp_path, "wb") as handle:
                handle.write(data)
            os.replace(temp_path, out_path)
            return out_path
        except OSError:
            continue
    return None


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
    title_tag = _first_tag(tags, "title", "TIT2")
    artist_tag = _first_tag(tags, "artist", "TPE1")
    raw_album_tag = _first_tag(tags, "album", "TALB")
    album_artist_tag = _first_tag(
        tags, "albumartist", "album artist", "album_artist", "TPE2"
    )

    album_name, album_disc = split_album_disc_name(raw_album_tag)
    track_number = _track_number(_first_tag(tags, "tracknumber", "track", "TRCK"))
    disc_number = _track_number(_first_tag(tags, "discnumber", "disc", "TPOS"))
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
    batch_callback=None,
    cache=None,
    use_cache=False,
    batch_size=30,
):
    cancel_event = cancel_event or threading.Event()
    records = []
    batch = []
    skipped_directories = []
    seen_paths = set()
    active_cache = cache if isinstance(cache, dict) else (
        load_media_library_cache() if use_cache else None
    )
    updated_cache = {} if active_cache is not None else None
    cache_dirty = False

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

                record = None
                stat_sig = None
                if active_cache is not None:
                    try:
                        st = os.stat(path)
                        stat_sig = (int(st.st_mtime_ns), int(st.st_size))
                    except OSError:
                        stat_sig = None
                    cached = active_cache.get(normalized_path)
                    if (
                        stat_sig is not None
                        and isinstance(cached, dict)
                        and cached.get("mtime_ns") == stat_sig[0]
                        and cached.get("size") == stat_sig[1]
                        and isinstance(cached.get("record"), dict)
                    ):
                        record = dict(cached["record"])
                        record["path"] = path

                if record is None:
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
                    if updated_cache is not None and stat_sig is not None:
                        cache_dirty = True

                if updated_cache is not None and stat_sig is not None:
                    updated_cache[normalized_path] = {
                        "mtime_ns": stat_sig[0],
                        "size": stat_sig[1],
                        "record": record,
                    }

                if require_metadata and not record.get("has_proper_metadata"):
                    continue
                records.append(record)
                if batch_callback is not None:
                    batch.append(record)
                    if len(batch) >= batch_size:
                        batch_callback(batch)
                        batch = []
                if progress_callback and len(records) % 100 == 0:
                    progress_callback(len(records))

    if batch_callback is not None and batch and not cancel_event.is_set():
        batch_callback(batch)

    if (
        use_cache
        and updated_cache is not None
        and not cancel_event.is_set()
        and (cache_dirty or len(updated_cache) != len(active_cache))
    ):
        save_media_library_cache(updated_cache)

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
            cache = load_media_library_cache()
            if cache and not self.cancel_event.is_set():
                cached_records = []
                for entry in cache.values():
                    if not isinstance(entry, dict):
                        continue
                    record = entry.get("record")
                    if not isinstance(record, dict):
                        continue
                    path = record.get("path") or ""
                    if not path:
                        continue
                    if record.get("is_video") and not self.include_videos:
                        continue
                    if self.require_metadata and not record.get("has_proper_metadata"):
                        continue
                    if os.path.isfile(path):
                        cached_records.append(record)
                if cached_records:
                    self.signals.batch_ready.emit(cached_records)

            records, skipped = scan_media_roots(
                self.roots,
                self.cancel_event,
                self.signals.progress.emit,
                include_videos=self.include_videos,
                require_metadata=self.require_metadata,
                batch_callback=self.signals.batch_ready.emit,
                cache=cache,
                use_cache=True,
            )
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        if not self._is_cancelled():
            self.signals.completed.emit(records, len(skipped))

    def _is_cancelled(self):
        return self.cancel_event.is_set()

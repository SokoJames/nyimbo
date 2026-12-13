import re
import os
import json
import shutil
import subprocess
import tempfile
from collections import OrderedDict
from typing import List, Tuple, Optional
import urllib.request
import urllib.parse
import urllib.error

from core.utils import get_app_version


class LyricsLookupFailed(Exception):
    """Raised when lrclib couldn't be reached at all (timeout/DNS/no
    connection) - as opposed to lrclib responding but genuinely having no
    match. This distinction matters because only a genuine "no match" should
    ever be permanently cached; a network hiccup should be retried later."""
    pass


class LyricsEngine:
    # Bounded LRU of "artist|title -> confirmed not on lrclib" so we don't
    # re-hit the network for a track we already know has no result. Capped
    # size keeps this a few KB at most, on disk and in memory.
    CACHE_MAX_ENTRIES = 300
    VIDEO_EXTENSIONS = {".mp4", ".avi", ".mkv", ".mov", ".webm", ".flv", ".wmv"}
    AVI_LYRICS_MARKER = "\n[NYIMBO LYRICS]\n"

    def __init__(self):
        self.lyrics: List[Tuple[float, str]] = []
        self.word_timings: List[List[Tuple[float, int]]] = []
        self.current_index = -1
        self.timing_offset = 0
        self._not_found_cache: "OrderedDict[str, bool]" = OrderedDict()
        self._cache_path = self._get_cache_path()
        self._load_not_found_cache()
        # Last reason a lookup didn't return lyrics - surfaced in the UI so
        # "it's not working" can be diagnosed from what's actually happening
        # (network error vs. genuinely no match) instead of guessing.
        self.last_error: Optional[str] = None
        self.last_persistence_error: Optional[str] = None

    @staticmethod
    def _get_cache_path() -> str:
        base = os.path.join(os.path.expanduser("~"), ".config", "nyimbo")
        try:
            os.makedirs(base, exist_ok=True)
        except OSError as e:
            print(f"Could not create cache directory: {e}")
        return os.path.join(base, "lyrics_not_found_cache.json")

    def _load_not_found_cache(self):
        try:
            if os.path.exists(self._cache_path):
                with open(self._cache_path, 'r', encoding='utf-8') as f:
                    keys = json.load(f)
                for key in keys[-self.CACHE_MAX_ENTRIES:]:
                    self._not_found_cache[key] = True
        except (OSError, json.JSONDecodeError) as e:
            print(f"Could not load lyrics cache: {e}")

    def _save_not_found_cache(self):
        try:
            with open(self._cache_path, 'w', encoding='utf-8') as f:
                json.dump(list(self._not_found_cache.keys()), f)
        except OSError as e:
            print(f"Could not save lyrics cache: {e}")

    @staticmethod
    def _cache_key(artist: str, title: str) -> str:
        return f"{(artist or '').strip().lower()}|{(title or '').strip().lower()}"

    def _is_known_not_found(self, artist: str, title: str) -> bool:
        return self._cache_key(artist, title) in self._not_found_cache

    def _remember_not_found(self, artist: str, title: str):
        key = self._cache_key(artist, title)
        self._not_found_cache[key] = True
        self._not_found_cache.move_to_end(key)
        while len(self._not_found_cache) > self.CACHE_MAX_ENTRIES:
            self._not_found_cache.popitem(last=False)  # evict oldest
        self._save_not_found_cache()

    def _forget_not_found(self, artist: str, title: str):
        key = self._cache_key(artist, title)
        if self._not_found_cache.pop(key, None) is not None:
            self._save_not_found_cache()

    def find_or_extract_lyrics(
        self, audio_path: str, allow_subprocess: bool = True
    ) -> Optional[str]:
        """Prefer embedded lyrics, with legacy sidecars as a read-only fallback."""
        embedded = self.extract_embedded_lyrics(
            audio_path, allow_subprocess=allow_subprocess
        )
        if embedded:
            return embedded

        base = os.path.splitext(audio_path)[0]
        for ext in ['.lrc', '.txt']:
            if os.path.exists(base + ext):
                with open(base + ext, 'r', encoding='utf-8-sig') as f:
                    return f.read()
        return None
    
    def download_lrc(
        self,
        audio_path: str,
        artist: str,
        title: str,
        force: bool = False,
        persist: bool = True,
    ) -> Optional[str]:
        """Download lyrics and optionally persist them beside/in the media."""
        self.last_error = None
        self.last_persistence_error = None
        if not force and self._is_known_not_found(artist, title):
            self.last_error = f"lrclib has no cached match for '{artist} - {title}'"
            return None
        try:
            lrc_content = self._search_lrclib(artist, title)
        except LyricsLookupFailed as e:
            # Couldn't reach lrclib this time - leave it uncached so the
            # next attempt (e.g. once connectivity is back) tries again.
            self.last_error = str(e)
            return None
        if lrc_content:
            self._forget_not_found(artist, title)
            if persist and not self.save_lyrics(audio_path, lrc_content):
                self.last_error = self.last_persistence_error
            return lrc_content
        self.last_error = f"lrclib has no lyrics for '{artist} - {title}'"
        self._remember_not_found(artist, title)
        return None
    
    def load_from_string(self, content: str) -> bool:
        """Load lyrics from a string."""
        self.lyrics = []
        self.word_timings = []
        has_timestamps = bool(re.search(r'\[\d+:\d+', content))
        if has_timestamps:
            return self._parse_timed_lrc(content)
        else:
            return self._parse_plain_text(content)
    
    def embed_lyrics(self, audio_path: str, lyrics_content: str) -> bool:
        """Embed lyrics into supported audio or video containers."""
        self.last_persistence_error = None
        try:
            ext = os.path.splitext(audio_path)[1].lower()
            if ext == '.mp3':
                return self._embed_mp3(audio_path, lyrics_content)
            elif ext == '.flac':
                return self._embed_flac(audio_path, lyrics_content)
            elif ext == '.m4a':
                return self._embed_m4a(audio_path, lyrics_content)
            elif ext == '.ogg':
                return self._embed_ogg(audio_path, lyrics_content)
            elif ext == '.wav':
                return self._embed_wav(audio_path, lyrics_content)
            elif ext in self.VIDEO_EXTENSIONS:
                return self._embed_video(audio_path, lyrics_content)
            self.last_persistence_error = (
                f"Embedding lyrics is not supported for {ext or 'this'} media format."
            )
            return False
        except Exception as e:
            print(f"Error embedding lyrics: {e}")
            self.last_persistence_error = f"Could not embed lyrics: {e}"
            return False

    def save_lyrics(self, audio_path: str, lyrics_content: str) -> bool:
        """Save lyrics only in the media file; never create a sidecar."""
        self.last_persistence_error = None
        return self.embed_lyrics(audio_path, lyrics_content)
    
    def _embed_mp3(self, audio_path: str, lyrics_content: str) -> bool:
        from mutagen.mp3 import MP3
        from mutagen.id3 import ID3, USLT
        audio = MP3(audio_path, ID3=ID3)
        if not audio.tags:
            audio.tags = ID3()
        audio.tags.delall('USLT')
        audio.tags.add(USLT(encoding=3, lang='eng', desc='', text=lyrics_content))
        audio.save()
        return True
    
    def _embed_flac(self, audio_path: str, lyrics_content: str) -> bool:
        from mutagen.flac import FLAC
        audio = FLAC(audio_path)
        audio['lyrics'] = lyrics_content
        audio.save()
        return True
    
    def _embed_m4a(self, audio_path: str, lyrics_content: str) -> bool:
        from mutagen.mp4 import MP4
        audio = MP4(audio_path)
        if not audio.tags:
            from mutagen.mp4 import MP4Tags
            audio.tags = MP4Tags()
        audio.tags['\xa9lyr'] = lyrics_content
        audio.save()
        return True

    def _embed_video(self, video_path: str, lyrics_content: str) -> bool:
        extension = os.path.splitext(video_path)[1].lower()
        if extension in {".mp4", ".mov"}:
            try:
                return self._embed_m4a(video_path, lyrics_content)
            except Exception:
                pass

        ffmpeg = self._get_ffmpeg_executable()
        directory = os.path.dirname(os.path.abspath(video_path))
        tag_name = "lyrics"
        metadata_value = lyrics_content
        if extension == ".avi":
            existing_comment = self._extract_ffmetadata_tag(
                video_path, {"comment"}, ffmpeg
            ) or ""
            existing_comment = existing_comment.split(
                self.AVI_LYRICS_MARKER, 1
            )[0].rstrip()
            tag_name = "comment"
            metadata_value = (
                existing_comment + self.AVI_LYRICS_MARKER + lyrics_content
            )

        descriptor, temp_path = tempfile.mkstemp(
            prefix=".nyimbo-lyrics-",
            suffix=extension,
            dir=directory,
        )
        os.close(descriptor)
        try:
            result = subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    video_path,
                    "-map",
                    "0",
                    "-c",
                    "copy",
                    "-metadata",
                    tag_name + "=" + metadata_value,
                    temp_path,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode:
                raise RuntimeError(
                    result.stderr.strip() or "FFmpeg could not update this video."
                )

            embedded = self._extract_ffmetadata_lyrics(temp_path, ffmpeg)
            if self._normalize_lyric_text(embedded) != self._normalize_lyric_text(
                lyrics_content
            ):
                raise RuntimeError(
                    "This video format did not retain the embedded lyrics metadata."
                )

            os.replace(temp_path, video_path)
            return True
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    @staticmethod
    def _get_ffmpeg_executable() -> str:
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, OSError, RuntimeError) as exc:
            ffmpeg = shutil.which("ffmpeg")
            if ffmpeg:
                return ffmpeg
            raise RuntimeError(
                "FFmpeg is required to embed lyrics into this video format."
            ) from exc

    @staticmethod
    def _normalize_lyric_text(content: Optional[str]) -> str:
        return (content or "").replace("\r\n", "\n").replace("\r", "\n")

    @staticmethod
    def _unescape_ffmetadata_value(value: str) -> str:
        result = []
        index = 0
        while index < len(value):
            if value[index] == "\\" and index + 1 < len(value):
                escaped = value[index + 1]
                result.append("\n" if escaped == "n" else escaped)
                index += 2
            else:
                result.append(value[index])
                index += 1
        return "".join(result)

    @classmethod
    def _parse_ffmetadata_tag(
        cls, metadata: str, tag_names: set
    ) -> Optional[str]:
        pending_key = None
        pending_value = ""
        continued = False

        def finish_value(key, value):
            if key and key.casefold() in tag_names:
                return cls._unescape_ffmetadata_value(value)
            return None

        for line in metadata.splitlines()[1:]:
            if continued:
                pending_value += line
            else:
                result = finish_value(pending_key, pending_value)
                if result is not None:
                    return result
                if "=" not in line:
                    pending_key = None
                    pending_value = ""
                    continue
                pending_key, pending_value = line.split("=", 1)

            trailing_slashes = len(pending_value) - len(pending_value.rstrip("\\"))
            if trailing_slashes % 2:
                pending_value = pending_value[:-1] + "\n"
                continued = True
            else:
                continued = False

        return finish_value(pending_key, pending_value)

    @classmethod
    def _extract_ffmetadata_tag(
        cls, media_path: str, tag_names: set, ffmpeg: Optional[str] = None
    ) -> Optional[str]:
        ffmpeg = ffmpeg or cls._get_ffmpeg_executable()
        result = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-i",
                media_path,
                "-f",
                "ffmetadata",
                "-",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return cls._parse_ffmetadata_tag(result.stdout, tag_names)

    @classmethod
    def _extract_ffmetadata_lyrics(
        cls, media_path: str, ffmpeg: Optional[str] = None
    ) -> Optional[str]:
        extension = os.path.splitext(media_path)[1].lower()
        if extension == ".avi":
            comment = cls._extract_ffmetadata_tag(
                media_path, {"comment"}, ffmpeg
            )
            if comment and cls.AVI_LYRICS_MARKER in comment:
                return comment.split(cls.AVI_LYRICS_MARKER, 1)[1]
            return None
        return cls._extract_ffmetadata_tag(
            media_path, {"lyrics", "wm/lyrics"}, ffmpeg
        )

    def _embed_ogg(self, audio_path: str, lyrics_content: str) -> bool:
        from mutagen.oggvorbis import OggVorbis
        audio = OggVorbis(audio_path)
        audio["lyrics"] = lyrics_content
        audio.save()
        return True

    def _embed_wav(self, audio_path: str, lyrics_content: str) -> bool:
        from mutagen.wave import WAVE
        from mutagen.id3 import USLT
        audio = WAVE(audio_path)
        if audio.tags is None:
            audio.add_tags()
        audio.tags.delall("USLT")
        audio.tags.add(USLT(encoding=3, lang="eng", desc="", text=lyrics_content))
        audio.save()
        return True
    
    def extract_embedded_lyrics(
        self, audio_path: str, allow_subprocess: bool = True
    ) -> Optional[str]:
        """Extract embedded lyrics from audio file."""
        try:
            ext = os.path.splitext(audio_path)[1].lower()
            if ext in {'.mp3', '.wav'}:
                from mutagen.id3 import USLT
                if ext == '.mp3':
                    from mutagen.mp3 import MP3
                    audio = MP3(audio_path)
                else:
                    from mutagen.wave import WAVE
                    audio = WAVE(audio_path)
                if audio.tags:
                    for tag in audio.tags.getall("USLT"):
                        if isinstance(tag, USLT) and tag.text.strip():
                            return tag.text
            elif ext == '.flac':
                from mutagen.flac import FLAC
                audio = FLAC(audio_path)
                lyrics = audio.get('lyrics', [''])[0]
                return lyrics if lyrics else None
            elif ext == '.ogg':
                from mutagen.oggvorbis import OggVorbis
                audio = OggVorbis(audio_path)
                lyrics = audio.get('lyrics', [''])[0]
                return lyrics if lyrics else None
            elif ext == '.m4a':
                from mutagen.mp4 import MP4
                audio = MP4(audio_path)
                if audio.tags and '\xa9lyr' in audio.tags:
                    return audio.tags['\xa9lyr'][0]
            elif ext in self.VIDEO_EXTENSIONS:
                if ext in {".mp4", ".mov"}:
                    try:
                        from mutagen.mp4 import MP4
                        audio = MP4(audio_path)
                        if audio.tags and "\xa9lyr" in audio.tags:
                            return audio.tags["\xa9lyr"][0]
                    except Exception as e:
                        print(f"Error reading MP4 lyrics: {e}")
                if allow_subprocess:
                    return self._extract_ffmetadata_lyrics(audio_path)
                return None
        except Exception as e:
            print(f"Error extracting lyrics: {e}")
        return None
    
    def _search_lrclib(self, artist: str, title: str) -> str:
        # Tracks whether we ever actually got a response from lrclib. If we
        # never do (both calls fail to even reach the server), the caller
        # must NOT treat that as "confirmed no lyrics" - see LyricsLookupFailed.
        reached_server = False

        try:
            # NOTE: lrclib's /api/get requires album_name + duration in
            # addition to artist/track to return a match - without them it
            # reliably 400s. We don't have those here, so this call almost
            # never succeeds; it's kept only as a cheap first attempt and we
            # always fall through to /api/search below regardless.
            params = urllib.parse.urlencode({'artist_name': artist, 'track_name': title})
            url = f"https://lrclib.net/api/get?{params}"
            req = urllib.request.Request(url, headers={'User-Agent': f'Nyimbo/{get_app_version()}', 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=10) as response:
                reached_server = True
                data = json.loads(response.read().decode())
                if data.get('syncedLyrics'):
                    return data['syncedLyrics']
                if data.get('plainLyrics'):
                    return data['plainLyrics']
        except urllib.error.HTTPError as e:
            reached_server = True  # server responded (even if 400/404/other) - it's up
            if e.code != 404:
                print(f"HTTP error: {e.code}")
        except Exception as e:
            print(f"Direct get error: {e}")

        try:
            params = urllib.parse.urlencode({'q': f"{artist} {title}"})
            url = f"https://lrclib.net/api/search?{params}"
            req = urllib.request.Request(url, headers={'User-Agent': f'Nyimbo/{get_app_version()}', 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=10) as response:
                reached_server = True
                results = json.loads(response.read().decode())
                if results:
                    def is_exact(r):
                        return (r.get('artistName', '').lower() == artist.lower() and
                                r.get('trackName', '').lower() == title.lower())
                    # Preference order: exact match+synced, exact match+plain,
                    # any result+synced, any result+plain. Previously this only
                    # ever looked at syncedLyrics, so any track that only has
                    # plain (unsynced) lyrics on lrclib - which is a lot of
                    # them - was reported as "no lyrics found" even though
                    # lyrics did exist.
                    for want_exact in (True, False):
                        for want_key in ('syncedLyrics', 'plainLyrics'):
                            for result in results:
                                if want_exact and not is_exact(result):
                                    continue
                                if result.get(want_key):
                                    return result[want_key]
        except urllib.error.HTTPError as e:
            reached_server = True

            print(f"HTTP error: {e.code}")
        except Exception as e:
            print(f"Search error: {e}")

        if not reached_server:
            raise LyricsLookupFailed(f"Could not reach lrclib.net for '{artist} - {title}'")
        return ""
    
    def guess_artist_title(self, file_path: str) -> tuple:
        name = os.path.splitext(os.path.basename(file_path))[0]
        for s in ['(Official Music Video)', '(Official Video)', '[Official Video]',
                   '(Lyrics)', '(Audio)', '(HD)', '(HQ)', 'Official Video',
                   'Music Video', '(Official)', '[]', '()', '(Lyric Video)',
                   '(Visualizer)', '(Official Audio)', '[Music Video]']:
            name = name.replace(s, '')
        if ' - ' in name:
            parts = name.split(' - ', 1)
            return parts[0].strip(), parts[1].strip()
        if '-' in name:
            parts = name.split('-', 1)
            return parts[0].strip(), parts[1].strip()
        return '', name.strip()
    
    def _parse_timed_lrc(self, content: str) -> bool:
        entries = []
        inline_time_pattern = re.compile(
            r'<(\d+):(\d{2})(?:[.,](\d{1,3}))?>'
        )
        word_pattern = re.compile(r"\w+(?:['’]\w+)*", re.UNICODE)
        for line in content.split('\n'):
            matches = re.findall(r'\[(\d+):(\d+)(?:\.(\d+))?\](.*)', line)
            for m in matches:
                mins, secs = int(m[0]), int(m[1])
                fraction = (m[2] or "").ljust(3, "0")[:3]
                time_ms = (mins * 60 + secs) * 1000 + int(fraction)
                raw_text = m[3]
                clean_parts = []
                marker_positions = []
                cursor = 0
                clean_length = 0
                for marker in inline_time_pattern.finditer(raw_text):
                    segment = raw_text[cursor:marker.start()]
                    clean_parts.append(segment)
                    clean_length += len(segment)
                    marker_fraction = (marker.group(3) or "").ljust(3, "0")[:3]
                    marker_time = (
                        int(marker.group(1)) * 60
                        + int(marker.group(2))
                    ) * 1000 + int(marker_fraction)
                    marker_positions.append((clean_length, marker_time))
                    cursor = marker.end()
                clean_parts.append(raw_text[cursor:])
                unstripped_text = "".join(clean_parts)
                leading_space = len(unstripped_text) - len(
                    unstripped_text.lstrip()
                )
                text = unstripped_text.strip()
                if text:
                    words = list(word_pattern.finditer(text))
                    word_times = []
                    for marker_position, marker_time in marker_positions:
                        marker_position -= leading_space
                        word_index = next(
                            (
                                index for index, word in enumerate(words)
                                if word.start() >= marker_position
                            ),
                            None,
                        )
                        if word_index is not None:
                            word_times.append((marker_time, word_index))
                    entries.append((time_ms, text, word_times))
        entries.sort(key=lambda entry: (entry[0], entry[1]))
        self.lyrics = [(time_ms, text) for time_ms, text, _ in entries]
        self.word_timings = [word_times for _, _, word_times in entries]
        return len(self.lyrics) > 0
    
    def _parse_plain_text(self, content: str) -> bool:
        lines = []
        for line in content.split('\n'):
            line = line.strip()
            if line and not (line.startswith('[') and line.endswith(']') and len(line) < 20):
                lines.append(line)
        if not lines:
            return False
        for i, line in enumerate(lines):
            self.lyrics.append((i * 4000, line))
            self.word_timings.append([])
        return len(self.lyrics) > 0
    
    def adjust_timing(self, offset_ms: float):
        self.timing_offset += offset_ms
    
    def get_current_lyric(self, time_ms: float) -> Tuple[Optional[str], int]:
        if not self.lyrics:
            return None, -1
        adjusted_time = time_ms + self.timing_offset
        idx = -1
        for i, (t, _) in enumerate(self.lyrics):
            if adjusted_time >= t:
                idx = i
        if idx >= 0:
            self.current_index = idx
            return self.lyrics[idx][1], idx
        return None, -1

    def get_current_word_index(self, time_ms: float, lyric_index: int) -> int:
        if lyric_index < 0 or lyric_index >= len(self.word_timings):
            return -1
        adjusted_time = time_ms + self.timing_offset
        current_word = -1
        for word_time, word_index in self.word_timings[lyric_index]:
            if adjusted_time < word_time:
                break
            current_word = word_index
        return current_word

    def has_word_timing(self) -> bool:
        return any(self.word_timings)
    
    def get_previous(self, index: int) -> Optional[str]:
        if 0 < index < len(self.lyrics):
            return self.lyrics[index - 1][1]
        return None
    
    def get_next(self, index: int) -> Optional[str]:
        if 0 <= index < len(self.lyrics) - 1:
            return self.lyrics[index + 1][1]
        return None
    
    def has_lyrics(self) -> bool:
        return len(self.lyrics) > 0
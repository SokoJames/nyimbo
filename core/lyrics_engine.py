import re
import os
import json
from collections import OrderedDict
from typing import List, Tuple, Optional
import urllib.request
import urllib.parse
import urllib.error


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

    def __init__(self):
        self.lyrics: List[Tuple[float, str]] = []
        self.current_index = -1
        self.timing_offset = 0
        self._not_found_cache: "OrderedDict[str, bool]" = OrderedDict()
        self._cache_path = self._get_cache_path()
        self._load_not_found_cache()
        # Last reason a lookup didn't return lyrics - surfaced in the UI so
        # "it's not working" can be diagnosed from what's actually happening
        # (network error vs. genuinely no match) instead of guessing.
        self.last_error: Optional[str] = None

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

    def find_or_extract_lyrics(self, audio_path: str) -> Optional[str]:
        """Find LRC file or extract embedded lyrics. Returns content string or None."""
        # Check for external LRC first
        base = os.path.splitext(audio_path)[0]
        for ext in ['.lrc', '.txt']:
            if os.path.exists(base + ext):
                with open(base + ext, 'r', encoding='utf-8') as f:
                    return f.read()
        
        # Check for embedded lyrics
        return self.extract_embedded_lyrics(audio_path)
    
    def download_lrc(self, audio_path: str, artist: str, title: str) -> Optional[str]:
        """Download synced LRC and embed it in the audio file."""
        if self._is_known_not_found(artist, title):
            return None
        self.last_error = None
        try:
            lrc_content = self._search_lrclib(artist, title)
        except LyricsLookupFailed as e:
            # Couldn't reach lrclib this time - leave it uncached so the
            # next attempt (e.g. once connectivity is back) tries again.
            self.last_error = str(e)
            return None
        if lrc_content:
            # Embed directly in audio file
            self.embed_lyrics(audio_path, lrc_content)
            return lrc_content
        self.last_error = f"lrclib has no lyrics for '{artist} - {title}'"
        self._remember_not_found(artist, title)
        return None
    
    def load_from_string(self, content: str) -> bool:
        """Load lyrics from a string."""
        self.lyrics = []
        has_timestamps = bool(re.search(r'\[\d+:\d+', content))
        if has_timestamps:
            return self._parse_timed_lrc(content)
        else:
            return self._parse_plain_text(content)
    
    def embed_lyrics(self, audio_path: str, lyrics_content: str) -> bool:
        """Embed lyrics directly into the audio file metadata."""
        try:
            ext = os.path.splitext(audio_path)[1].lower()
            if ext == '.mp3':
                return self._embed_mp3(audio_path, lyrics_content)
            elif ext == '.flac':
                return self._embed_flac(audio_path, lyrics_content)
            elif ext == '.m4a':
                return self._embed_m4a(audio_path, lyrics_content)
            return False
        except Exception as e:
            print(f"Error embedding lyrics: {e}")
            return False
    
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
    
    def extract_embedded_lyrics(self, audio_path: str) -> Optional[str]:
        """Extract embedded lyrics from audio file."""
        try:
            ext = os.path.splitext(audio_path)[1].lower()
            if ext == '.mp3':
                from mutagen.mp3 import MP3
                from mutagen.id3 import ID3
                audio = MP3(audio_path, ID3=ID3)
                if audio.tags:
                    for tag in audio.tags.values():
                        if hasattr(tag, 'text'):
                            text = tag.text
                            if text and ('[' in text and ']' in text):
                                return text
            elif ext == '.flac':
                from mutagen.flac import FLAC
                audio = FLAC(audio_path)
                lyrics = audio.get('lyrics', [''])[0]
                return lyrics if lyrics else None
            elif ext == '.m4a':
                from mutagen.mp4 import MP4
                audio = MP4(audio_path)
                if audio.tags and '\xa9lyr' in audio.tags:
                    return audio.tags['\xa9lyr'][0]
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
            req = urllib.request.Request(url, headers={'User-Agent': 'LyricsPlayer/2.0', 'Accept': 'application/json'})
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
            req = urllib.request.Request(url, headers={'User-Agent': 'LyricsPlayer/2.0', 'Accept': 'application/json'})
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
        for line in content.split('\n'):
            matches = re.findall(r'\[(\d+):(\d+)(?:\.(\d+))?\](.*)', line)
            for m in matches:
                mins, secs = int(m[0]), int(m[1])
                centi = int(m[2]) if m[2] else 0
                time_ms = (mins * 60 + secs) * 1000 + centi * 10
                text = m[3].strip()
                if text:
                    self.lyrics.append((time_ms, text))
        self.lyrics.sort()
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
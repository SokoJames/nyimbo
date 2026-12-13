import os
import json
import urllib.request
import urllib.parse
import urllib.error

from core.utils import get_app_version


class LRCDownloader:
    """Downloads synced lyrics from lrclib.net and embeds them in media."""
    
    BASE_URL = "https://lrclib.net/api"
    
    @staticmethod
    def search_and_download(audio_path: str, artist: str = "", title: str = "") -> bool:
        """
        Search for synced lyrics and embed them in the media file.
        Returns True only when embedded persistence succeeds.
        """
        if not artist or not title:
            artist, title = LRCDownloader._guess_artist_title(audio_path)
        
        if not artist or not title:
            return False
        
        lrc_content = LRCDownloader._direct_get(artist, title)
        
        if not lrc_content:
            lrc_content = LRCDownloader._search(artist, title)
        
        if lrc_content:
            from core.lyrics_engine import LyricsEngine
            engine = LyricsEngine()
            if engine.save_lyrics(audio_path, lrc_content):
                print("Downloaded lyrics were embedded in the media file.")
                return True
            print(engine.last_persistence_error or "Could not embed downloaded lyrics.")
            return False
        
        print(f"No synced lyrics found for: {artist} - {title}")
        return False
    
    @staticmethod
    def _direct_get(artist: str, title: str) -> str:
        """Try direct API get."""
        try:
            params = urllib.parse.urlencode({
                'artist_name': artist,
                'track_name': title
            })
            url = f"{LRCDownloader.BASE_URL}/get?{params}"
            
            req = urllib.request.Request(url, headers={
                'User-Agent': f'Nyimbo/{get_app_version()}',
                'Accept': 'application/json'
            })
            
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode())
                
                if 'syncedLyrics' in data and data['syncedLyrics']:
                    return data['syncedLyrics']
                    
        except urllib.error.HTTPError as e:
            if e.code == 404:
                pass
        except Exception as e:
            print(f"Direct get error: {e}")
        
        return ""
    
    @staticmethod
    def _search(artist: str, title: str) -> str:
        """Search API for lyrics."""
        try:
            params = urllib.parse.urlencode({
                'q': f"{artist} {title}"
            })
            url = f"{LRCDownloader.BASE_URL}/search?{params}"
            
            req = urllib.request.Request(url, headers={
                'User-Agent': f'Nyimbo/{get_app_version()}',
                'Accept': 'application/json'
            })
            
            with urllib.request.urlopen(req, timeout=10) as response:
                results = json.loads(response.read().decode())
                
                if results:
                    for result in results:
                        result_artist = result.get('artistName', '').lower()
                        result_title = result.get('trackName', '').lower()
                        
                        if (result_artist == artist.lower() and 
                            result_title == title.lower() and
                            'syncedLyrics' in result and 
                            result['syncedLyrics']):
                            return result['syncedLyrics']
                    
                    for result in results:
                        if 'syncedLyrics' in result and result['syncedLyrics']:
                            return result['syncedLyrics']
                            
        except Exception as e:
            print(f"Search error: {e}")
        
        return ""
    
    @staticmethod
    def _guess_artist_title(file_path: str) -> tuple:
        """Guess artist and title from filename."""
        name = os.path.splitext(os.path.basename(file_path))[0]
        
        for suffix in [
            '(Official Music Video)', '(Official Video)', '[Official Video]',
            '(Lyrics)', '(Audio)', '(HD)', '(HQ)', 'Official Video',
            'Music Video', '(Official)', '[]', '()', '(Lyric Video)',
            '(Visualizer)', '(Official Audio)', '[Music Video]'
        ]:
            name = name.replace(suffix, '')
        
        if ' - ' in name:
            parts = name.split(' - ', 1)
            return parts[0].strip(), parts[1].strip()
        
        if '-' in name:
            parts = name.split('-', 1)
            return parts[0].strip(), parts[1].strip()
        
        return '', name.strip()
    
    @staticmethod
    def is_lyrics_available(audio_path: str) -> bool:
        """Check for embedded lyrics, including legacy sidecars."""
        from core.lyrics_engine import LyricsEngine
        return bool(LyricsEngine().find_or_extract_lyrics(audio_path))
    
    @staticmethod
    def get_lyrics_path(audio_path: str):
        """Lyrics are embedded; legacy callers should not expect a sidecar."""
        return None
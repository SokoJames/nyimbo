import os
import json
import urllib.request
import urllib.parse
import urllib.error


class LRCDownloader:
    """Downloads synced LRC files from lrclib.net and merges them with audio."""
    
    BASE_URL = "https://lrclib.net/api"
    
    @staticmethod
    def search_and_download(audio_path: str, artist: str = "", title: str = "") -> bool:
        """
        Search for synced lyrics and save them next to the audio file.
        Returns True if lyrics were downloaded and saved.
        """
        if not artist or not title:
            artist, title = LRCDownloader._guess_artist_title(audio_path)
        
        if not artist or not title:
            return False
        
        lrc_content = LRCDownloader._direct_get(artist, title)
        
        if not lrc_content:
            lrc_content = LRCDownloader._search(artist, title)
        
        if lrc_content:
            base = os.path.splitext(audio_path)[0]
            lrc_path = base + '.lrc'
            
            with open(lrc_path, 'w', encoding='utf-8') as f:
                f.write(lrc_content)
            
            print(f"Downloaded synced lyrics to: {lrc_path}")
            return True
        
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
                'User-Agent': 'LyricsPlayer/2.0',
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
                'User-Agent': 'LyricsPlayer/2.0',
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
        """Check if LRC file exists for the audio file."""
        base = os.path.splitext(audio_path)[0]
        return os.path.exists(base + '.lrc')
    
    @staticmethod
    def get_lyrics_path(audio_path: str) -> str:
        """Get the expected LRC file path for an audio file."""
        return os.path.splitext(audio_path)[0] + '.lrc'
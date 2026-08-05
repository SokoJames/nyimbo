import json
import os
import wave
import subprocess
from vosk import Model, KaldiRecognizer

class SyncEngine:
    def __init__(self):
        self.model = None
        self.model_path = os.path.expanduser("~/.vosk/vosk-model-small-en-us-0.15")
    
    def _download_model(self):
        """Download lightweight Vosk model (40MB)"""
        if os.path.exists(self.model_path):
            return True
        
        os.makedirs(os.path.dirname(self.model_path), exist_ok=True)
        
        url = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
        zip_path = self.model_path + ".zip"
        
        try:
            import urllib.request
            self.status_callback("Downloading speech model (40MB)...")
            urllib.request.urlretrieve(url, zip_path)
            
            import zipfile
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(os.path.dirname(self.model_path))
            
            os.remove(zip_path)
            return True
        except Exception as e:
            print(f"Download error: {e}")
            return False
    
    def transcribe_with_timestamps(self, audio_path: str, lyrics_path: str, status_callback=None):
        """Use Vosk to get word timestamps, then match to lyrics"""
        self.status_callback = status_callback or print
        
        if not self._download_model():
            return None
        
        if self.model is None:
            self.model = Model(self.model_path)
        
        # Read lyrics
        with open(lyrics_path, 'r', encoding='utf-8') as f:
            lyrics_text = f.read()
        
        lyrics_lines = []
        for line in lyrics_text.split('\n'):
            line = line.strip()
            if line and not (line.startswith('[') and line.endswith(']') and len(line) < 20):
                lyrics_lines.append(line)
        
        if not lyrics_lines:
            return None
        
        # Convert audio to wav if needed
        wav_path = self._convert_to_wav(audio_path)
        if not wav_path:
            return None
        
        # Transcribe
        self.status_callback("Transcribing audio...")
        words = self._transcribe_wav(wav_path)
        
        if not words:
            return None
        
        # Match
        self.status_callback("Matching lyrics...")
        synced = self._match_lyrics(lyrics_lines, words)
        
        # Cleanup
        if wav_path != audio_path:
            os.remove(wav_path)
        
        if synced:
            base = os.path.splitext(audio_path)[0]
            with open(base + '.trained', 'w', encoding='utf-8') as f:
                json.dump({'lyrics': synced}, f, indent=2)
        
        return synced
    
    def _convert_to_wav(self, audio_path):
        """Convert audio to WAV format"""
        if audio_path.endswith('.wav'):
            return audio_path
        
        wav_path = audio_path + ".temp.wav"
        
        try:
            subprocess.run([
                'ffmpeg', '-i', audio_path,
                '-ar', '16000', '-ac', '1',
                '-sample_fmt', 's16', wav_path,
                '-y', '-loglevel', 'quiet'
            ], check=True)
            return wav_path
        except:
            # Try pydub fallback
            try:
                from pydub import AudioSegment
                audio = AudioSegment.from_file(audio_path)
                audio = audio.set_channels(1).set_frame_rate(16000)
                audio.export(wav_path, format='wav')
                return wav_path
            except:
                return None
    
    def _transcribe_wav(self, wav_path):
        """Transcribe WAV file and return word timestamps"""
        words = []
        
        try:
            wf = wave.open(wav_path, "rb")
            
            rec = KaldiRecognizer(self.model, wf.getframerate())
            rec.SetWords(True)
            
            while True:
                data = wf.readframes(4000)
                if len(data) == 0:
                    break
                rec.AcceptWaveform(data)
            
            result = json.loads(rec.FinalResult())
            
            if 'result' in result:
                for word_info in result['result']:
                    words.append({
                        'text': word_info['word'].strip().lower(),
                        'start': word_info['start'] * 1000,
                        'end': word_info['end'] * 1000
                    })
            
            wf.close()
            
        except Exception as e:
            print(f"Transcription error: {e}")
        
        return words
    
    def _match_lyrics(self, lyrics_lines, words):
        """Match lyrics lines to transcribed words"""
        synced = []
        
        for line in lyrics_lines:
            line_words = line.lower().split()
            match = self._find_best_match(line_words, words)
            
            if match:
                synced.append((match['start'], line))
            elif synced:
                # If no match, use previous timing + offset
                prev_time = synced[-1][0]
                synced.append((prev_time + 4000, line))
        
        return synced if synced else None
    
    def _find_best_match(self, line_words, all_words):
        """Find best matching word sequence"""
        if not line_words or not all_words:
            return None
        
        first_word = line_words[0]
        last_word = line_words[-1]
        
        best_match = None
        best_score = 0
        
        for i in range(len(all_words)):
            if all_words[i]['text'] == first_word:
                matches = 0
                for j in range(min(len(line_words), len(all_words) - i)):
                    if all_words[i + j]['text'] == line_words[j]:
                        matches += 1
                
                score = matches / len(line_words)
                
                if score > best_score and score > 0.3:
                    best_score = score
                    end_idx = min(i + len(line_words) - 1, len(all_words) - 1)
                    best_match = {
                        'start': all_words[i]['start'],
                        'end': all_words[end_idx]['end']
                    }
        
        return best_match
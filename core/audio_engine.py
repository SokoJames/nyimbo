import time
import pygame

class AudioEngine:
    def __init__(self):
        pygame.mixer.init()
        self.file_path = None
        self.duration = 0.0
        self.is_playing = False
        self.start_time = 0.0
        self.pause_position = 0.0
        self.volume = 0.8

    def load(self, file_path: str) -> bool:
        try:
            pygame.mixer.music.load(file_path)
            try:
                from mutagen import File as MutagenFile
                audio = MutagenFile(file_path)
                if audio and hasattr(audio, 'info') and hasattr(audio.info, 'length'):
                    self.duration = audio.info.length
                else:
                    self.duration = 0
            except:
                try:
                    sound = pygame.mixer.Sound(file_path)
                    self.duration = sound.get_length()
                except:
                    self.duration = 0
            self.file_path = file_path
            self.stop()
            return True
        except:
            return False

    def play(self):
        if self.file_path:
            pygame.mixer.music.play()
            self.is_playing = True
            self.start_time = time.time()
            self.pause_position = 0.0

    def pause(self):
        if self.is_playing:
            self.pause_position += time.time() - self.start_time
            pygame.mixer.music.pause()
            self.is_playing = False

    def resume(self):
        if not self.is_playing and self.file_path:
            pygame.mixer.music.unpause()
            self.is_playing = True
            self.start_time = time.time()

    def stop(self):
        pygame.mixer.music.stop()
        self.is_playing = False
        self.pause_position = 0.0

    def seek(self, position: float):
        if self.file_path:
            position = max(0.0, min(position, self.duration))
            pygame.mixer.music.stop()
            pygame.mixer.music.play(start=position)
            self.start_time = time.time()
            self.pause_position = position
            self.is_playing = True

    def get_position(self) -> float:
        if self.is_playing:
            pos = self.pause_position + (time.time() - self.start_time)
            return min(pos, self.duration) if self.duration else pos
        return self.pause_position

    def set_volume(self, vol: float):
        self.volume = max(0.0, min(1.0, vol))
        pygame.mixer.music.set_volume(self.volume)

    def cleanup(self):
        self.stop()
        pygame.mixer.quit()
import os
import numpy as np
from PyQt6.QtCore import QTimer


class VideoRecorder:
    def __init__(self, parent):
        self.parent = parent
        self.recording = False
        self.frame_count = 0
        self.frames = []
        self.capture_timer = None
        
    def start_recording(self):
        if self.recording:
            return False
        
        self.recording = True
        self.frame_count = 0
        self.frames = []
        
        self.capture_timer = QTimer()
        self.capture_timer.timeout.connect(self._capture_frame)
        self.capture_timer.start(33)
        
        return True
    
    def _capture_frame(self):
        try:
            dashboard = self.parent.dashboard
            right_panel = dashboard.frame
            pixmap = right_panel.grab()
            
            image = pixmap.toImage()
            
            width = image.width()
            height = image.height()
            if width % 2 != 0:
                width -= 1
            if height % 2 != 0:
                height -= 1
            
            image = image.scaled(width, height)
            
            buffer = image.bits()
            buffer.setsize(image.height() * image.bytesPerLine())
            arr = np.array(buffer).reshape((height, image.bytesPerLine() // 4, 4))
            
            # QImage 32-bit = BGRA in memory
            # Take first 3 channels (B,G,R) for OpenCV BGR format
            frame = arr[:, :, :3].copy()
            
            self.frames.append(frame)
            self.frame_count += 1
            
        except Exception as e:
            print(f"Frame capture error: {e}")
    
    def stop_recording(self):
        if not self.recording:
            return None
        
        self.recording = False
        if self.capture_timer:
            self.capture_timer.stop()
            self.capture_timer = None
        
        return len(self.frames)
    
    def export_video(self, output_path, audio_path=None, fps=30):
        try:
            import cv2
            
            if not self.frames:
                return None
            
            height, width = self.frames[0].shape[:2]
            
            fourcc = cv2.VideoWriter_fourcc(*'mp4v')
            out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))
            
            for frame in self.frames:
                out.write(frame)
            
            out.release()
            return output_path
            
        except Exception as e:
            print(f"Export error: {e}")
            return None
    
    def cleanup(self):
        self.frames = []
    
    def get_duration(self) -> float:
        return self.frame_count / 30.0 if self.frame_count > 0 else 0
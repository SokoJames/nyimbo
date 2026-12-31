import os
import subprocess
import tempfile
import time
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import imageio_ffmpeg
import numpy as np
from PyQt6.QtWidgets import QApplication

from core.video_recorder import VideoRecorder
from ui.main_window import MainWindow


class ObsStyleRecordingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_live_muxed_recording_saves_instantly_with_video_and_audio(self):
        with tempfile.TemporaryDirectory() as td:
            wav_path = os.path.join(td, "tone.wav")
            sr = 44100
            t = np.linspace(0, 2.0, sr * 2, endpoint=False)
            pcm = (np.sin(2 * np.pi * 440 * t) * 16000).astype(np.int16)
            stereo = np.stack([pcm, pcm], axis=1)
            with wave.open(wav_path, "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(stereo.tobytes())

            temp_mp4 = os.path.join(td, "temp_rec.mp4")
            final_mp4 = os.path.join(td, "final_song.mp4")

            recorder = VideoRecorder(
                output_path=temp_mp4, fps=15, width=320, height=180
            )
            recorder.template_id = "bars"
            recorder.audio_file_path = wav_path
            recorder.title = "Test Track"
            recorder.artist = "Test Artist"

            self.assertTrue(recorder.start(), recorder.last_error)
            self.assertTrue(recorder._audio_muxed_live)

            for i in range(15):
                recorder.write_frame(
                    "Line", "", "", position_seconds=i / 15.0, beat_level=0.5
                )

            self.assertTrue(recorder.stop())
            self.assertTrue(recorder.finish_recording())

            t0 = time.perf_counter()
            saved = recorder.save_recording(final_mp4)
            elapsed = time.perf_counter() - t0

            self.assertEqual(saved, final_mp4)
            self.assertTrue(os.path.isfile(final_mp4))
            self.assertFalse(os.path.exists(temp_mp4))
            self.assertLess(elapsed, 0.5)

            probe = subprocess.run(
                [imageio_ffmpeg.get_ffmpeg_exe(), "-i", final_mp4],
                capture_output=True,
                text=True,
            )
            self.assertIn("Video: h264", probe.stderr)
            self.assertIn("Audio: aac", probe.stderr)

    def test_begin_video_export_finishes_immediately_without_background_worker(self):
        saved_calls = []

        def fake_save(path):
            saved_calls.append(path)
            return path

        completed = []
        state = SimpleNamespace(
            _video_export_worker=None,
            video_recorder=SimpleNamespace(
                _audio_muxed_live=True,
                save_recording=fake_save,
            ),
            header=SimpleNamespace(
                record_btn=Mock(),
                icon=Mock(),
            ),
            audio=SimpleNamespace(file_path="song.mp3"),
            _reset_record_button=Mock(),
            _on_video_export_completed=lambda ok, res: completed.append((ok, res)),
        )

        ok = MainWindow._begin_video_export(state, "out.mp4", "My Song")
        self.assertTrue(ok)
        self.assertEqual(saved_calls, ["out.mp4"])
        self.assertEqual(completed, [(True, "out.mp4")])
        self.assertIsNone(state._video_export_worker)
        state.header.record_btn.setEnabled.assert_not_called()

    def test_edit_icon_hosts_eq_and_record_and_switches_to_red_stop_when_recording(self):
        win = MainWindow()
        try:
            self.assertFalse(hasattr(win.header, "equalizer_btn"))
            self.assertFalse(hasattr(win.header, "record_btn"))

            # Idle state shows edit tooltip
            self.assertEqual(
                win.dashboard.stage_edit_button.toolTip(),
                "Lyrics & template options",
            )

            # Recording active switches icon, tooltip, and starts heartbeat pulse timer
            win.dashboard.set_recording_state(True)
            self.assertEqual(
                win.dashboard.stage_edit_button.toolTip(), "Stop recording"
            )
            self.assertEqual(
                win.dashboard.timing_edit_button.toolTip(), "Stop recording"
            )
            self.assertTrue(win.dashboard.stage_edit_button._pulse_timer.isActive())

            # Pressing edit icon while recording directly stops recording instead of opening menu
            stopped = []
            opened_menu = []
            win.video_recorder.is_recording = True
            win.toggle_recording = lambda: stopped.append(True)
            win.show_lyrics_options_menu = lambda anchor: opened_menu.append(anchor)
            win.on_lyrics_edit_button_clicked(win.dashboard.stage_edit_button)
            self.assertEqual(stopped, [True])
            self.assertEqual(opened_menu, [])

            # When not recording, pulse timer stops and pressing opens the options menu
            win.video_recorder.is_recording = False
            win.dashboard.set_recording_state(False)
            self.assertFalse(win.dashboard.stage_edit_button._pulse_timer.isActive())
            self.assertEqual(
                win.dashboard.stage_edit_button.toolTip(),
                "Lyrics & template options",
            )
            win.on_lyrics_edit_button_clicked(win.dashboard.stage_edit_button)
            self.assertEqual(len(opened_menu), 1)
        finally:
            win.close()
            win.deleteLater()

    def test_start_recording_uses_active_template_directly_and_connected_accounts_and_volume(self):
        win = MainWindow()
        try:
            # Connected Accounts menu owns YouTube; player bar has no youtube_btn
            self.assertFalse(hasattr(win.header, "youtube_btn"))
            self.assertEqual(win.connected_accounts_menu.title(), "Connected Accounts")
            self.assertEqual(win.youtube_account_menu.title(), "YouTube")
            win._populate_youtube_menu()
            labels = [a.text() for a in win.youtube_account_menu.actions() if a.text()]
            self.assertTrue(any("YouTube" in t for t in labels))

            # Animated volume control sits beside transport and toggles mute/unmute cleanly
            vc = win.header.volume_control
            vc.volume_slider.setValue(65)
            self.assertEqual(vc.volume_pct.text(), "65%")
            vc._toggle_mute()
            self.assertEqual(vc.volume_slider.value(), 0)
            self.assertEqual(vc.volume_pct.text(), "0%")
            vc._toggle_mute()
            self.assertEqual(vc.volume_slider.value(), 65)

            # Starting recording immediately records active dashboard template without reopening picker
            started_templates = []
            picker_opened = []
            win.audio.file_path = "dummy.mp3"
            win._dashboard_template_id = "polaroid"
            win.start_video_recording = lambda tid: started_templates.append(tid)
            win.show_video_templates = lambda: picker_opened.append(True)
            win.toggle_recording()
            self.assertEqual(started_templates, ["polaroid"])
            self.assertEqual(picker_opened, [])
        finally:
            win.close()
            win.deleteLater()


if __name__ == "__main__":
    unittest.main()

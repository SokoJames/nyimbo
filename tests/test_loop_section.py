import os
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QApplication

from ui.dashboard_panel import SpectrumProgressSlider
from ui.loop_section_dialog import (
    LoopSectionDialog,
    format_segment_length,
    format_timestamp,
    parse_timestamp,
)
from ui.main_window import MainWindow


class TimestampParserTests(unittest.TestCase):
    def test_parse_valid_timestamps(self):
        self.assertEqual(parse_timestamp("1:43"), 103.0)
        self.assertEqual(parse_timestamp("01:43"), 103.0)
        self.assertEqual(parse_timestamp("2:30"), 150.0)
        self.assertAlmostEqual(parse_timestamp("1:43.5"), 103.5)
        self.assertEqual(parse_timestamp("1:02:03"), 3723.0)
        self.assertEqual(parse_timestamp("90"), 90.0)
        self.assertAlmostEqual(parse_timestamp("0:00"), 0.0)

    def test_parse_invalid_timestamps(self):
        for bad in ("", "   ", "-5", "1:60", "1:75", "1:60:00", "abc", "1:2:3:4", ":30", "1:"):
            self.assertIsNone(parse_timestamp(bad), f"Expected None for {bad!r}")

    def test_format_timestamp_and_segment_length(self):
        self.assertEqual(format_timestamp(103), "01:43")
        self.assertEqual(format_timestamp(150), "02:30")
        self.assertEqual(format_timestamp(3723), "1:02:03")
        self.assertEqual(format_segment_length(47), "47s")
        self.assertEqual(format_segment_length(120), "2m")
        self.assertEqual(format_segment_length(125), "2m 05s")


class LoopSectionUiAndPlaybackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_spectrum_slider_paints_with_and_without_loop_range(self):
        slider = SpectrumProgressSlider(Qt.Orientation.Horizontal)
        slider.resize(400, 26)
        slider.setRange(0, 1000)
        slider.setValue(500)
        slider.set_duration(240.0)
        slider.set_spectrum([0.4] * 48)

        # Partial marker (only A set)
        slider.set_loop_range(0.25, None)
        self.assertAlmostEqual(slider._loop_start_ratio, 0.25)
        self.assertIsNone(slider._loop_end_ratio)
        pix1 = QPixmap(slider.size())
        slider.render(pix1)
        self.assertFalse(pix1.isNull())

        # Full A-B range
        slider.set_loop_range(0.35, 0.65)
        self.assertAlmostEqual(slider._loop_start_ratio, 0.35)
        self.assertAlmostEqual(slider._loop_end_ratio, 0.65)
        pix2 = QPixmap(slider.size())
        slider.render(pix2)
        self.assertFalse(pix2.isNull())

        # Clear range
        slider.clear_loop_range()
        self.assertIsNone(slider._loop_start_ratio)
        self.assertIsNone(slider._loop_end_ratio)

    def test_waveform_envelope_persists_while_paused_without_playhead_line(self):
        import numpy as np
        from core.audio_engine import AudioEngine

        engine = AudioEngine()
        sr = 44100
        t = np.linspace(0, 2.0, sr * 2, endpoint=False, dtype=np.float32)
        # Quiet intro then loud chorus
        amp = np.where(t < 1.0, 0.15, 0.9)
        mono = (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        engine._samples = np.stack([mono, mono], axis=1)
        engine._samplerate = sr
        engine.duration = 2.0

        env = engine.get_waveform_envelope(bins=48)
        self.assertIsNotNone(env)
        self.assertEqual(len(env), 48)
        self.assertLess(sum(env[:16]) / 16, sum(env[32:]) / 16)

        slider = SpectrumProgressSlider(Qt.Orientation.Horizontal)
        slider.resize(500, 32)
        slider.setRange(0, 1000)
        slider.setValue(350)
        slider.set_waveform(env)
        slider.clear_spectrum()  # Paused state
        sampled = slider._sample_waveform(60)
        self.assertGreater(max(sampled), 0.7)
        pix = QPixmap(slider.size())
        slider.render(pix)
        self.assertFalse(pix.isNull())

    def test_spectrum_slider_drag_handles_and_shift_swipe(self):
        from PyQt6.QtCore import QEvent, QPointF
        from PyQt6.QtGui import QMouseEvent

        slider = SpectrumProgressSlider(Qt.Orientation.Horizontal)
        slider.resize(416, 26)  # track_rect width = 400 (left=8, right=408)
        slider.setRange(0, 1000)
        slider.set_duration(200.0)
        slider.set_loop_range(0.25, 0.75)

        changed = []
        finished = []
        slider.loopRangeChanged.connect(lambda a, b, p: changed.append((a, b, p)))
        slider.loopRangeFinished.connect(lambda a, b, m: finished.append((a, b, m)))

        def send_mouse(ev_type, x, mods=Qt.KeyboardModifier.NoModifier):
            pt = QPointF(x, 13.0)
            ev = QMouseEvent(
                ev_type,
                pt,
                pt,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton if ev_type != QEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton,
                mods,
            )
            if ev_type == QEvent.Type.MouseButtonPress:
                slider.mousePressEvent(ev)
            elif ev_type == QEvent.Type.MouseMove:
                slider.mouseMoveEvent(ev)
            elif ev_type == QEvent.Type.MouseButtonRelease:
                slider.mouseReleaseEvent(ev)

        # Drag A handle from 0.25 (x=108) to 0.50 (x=208)
        start_x = slider._ratio_to_x(0.25)
        target_a_x = slider._ratio_to_x(0.50)
        send_mouse(QEvent.Type.MouseButtonPress, start_x)
        send_mouse(QEvent.Type.MouseMove, target_a_x)
        send_mouse(QEvent.Type.MouseButtonRelease, target_a_x)

        self.assertAlmostEqual(slider._loop_start_ratio, 0.50, places=2)
        self.assertAlmostEqual(slider._loop_end_ratio, 0.75, places=2)
        self.assertTrue(len(changed) >= 1)
        # Dragging A emits preview_ratio == start_ratio
        self.assertAlmostEqual(changed[-1][2], changed[-1][0], places=3)
        self.assertEqual(finished[-1][2], "start")

        # Drag B handle to 0.85 and confirm preview_ratio == end_ratio
        end_x = slider._ratio_to_x(0.75)
        target_b_x = slider._ratio_to_x(0.85)
        send_mouse(QEvent.Type.MouseButtonPress, end_x)
        send_mouse(QEvent.Type.MouseMove, target_b_x)
        send_mouse(QEvent.Type.MouseButtonRelease, target_b_x)
        self.assertAlmostEqual(slider._loop_end_ratio, 0.85, places=2)
        self.assertAlmostEqual(changed[-1][2], changed[-1][1], places=3)
        self.assertEqual(finished[-1][2], "end")

        # Drag B handle past A (should clamp >= A + min_gap)
        end_x = slider._ratio_to_x(0.85)
        before_a_x = slider._ratio_to_x(0.20)
        send_mouse(QEvent.Type.MouseButtonPress, end_x)
        send_mouse(QEvent.Type.MouseMove, before_a_x)
        send_mouse(QEvent.Type.MouseButtonRelease, before_a_x)
        self.assertGreater(slider._loop_end_ratio, slider._loop_start_ratio)
        self.assertEqual(finished[-1][2], "end")

        # Shift+Drag right-to-left swipe selects [0.30, 0.60]
        send_mouse(QEvent.Type.MouseButtonPress, slider._ratio_to_x(0.60), Qt.KeyboardModifier.ShiftModifier)
        send_mouse(QEvent.Type.MouseMove, slider._ratio_to_x(0.30), Qt.KeyboardModifier.ShiftModifier)
        send_mouse(QEvent.Type.MouseButtonRelease, slider._ratio_to_x(0.30), Qt.KeyboardModifier.ShiftModifier)
        self.assertAlmostEqual(slider._loop_start_ratio, 0.30, places=2)
        self.assertAlmostEqual(slider._loop_end_ratio, 0.60, places=2)
        self.assertEqual(finished[-1][2], "swipe")

        # Double-clicking timeline away from handles emits loopToggleRequested
        toggled = []
        slider.loopToggleRequested.connect(lambda r: toggled.append(r))
        pt_mid = QPointF(slider._ratio_to_x(0.80), 13.0)
        dbl = QMouseEvent(
            QEvent.Type.MouseButtonDblClick,
            pt_mid,
            pt_mid,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        slider.mouseDoubleClickEvent(dbl)
        self.assertEqual(len(toggled), 1)
        self.assertAlmostEqual(toggled[0], 0.80, places=2)

    def test_main_window_toggle_and_timeline_drag_callbacks(self):
        win = MainWindow()
        try:
            # Player bar stays clean with no extra A-B button or pill
            self.assertFalse(hasattr(win.header, "loop_section_btn"))
            self.assertFalse(hasattr(win.dashboard, "loop_badge"))

            win._current_media_path = "dummy.mp3"
            win._audio_loaded = True
            win.audio.duration = 240.0
            win.audio.is_playing = False
            win.audio.get_position = lambda: 103.0

            # Double-clicking timeline at 103s adds loop starting at 103s
            win.on_timeline_loop_toggle(103.0 / 240.0)
            self.assertAlmostEqual(win._loop_start, 103.0)
            self.assertAlmostEqual(win._loop_end, 133.0)

            # Dragging B handle to 150s updates loop end and scrubs preview to B
            win._last_loop_preview_seek = 0.0
            win.on_timeline_loop_changed(103.0 / 240.0, 150.0 / 240.0, 150.0 / 240.0)
            self.assertTrue(win._loop_adjusting)
            self.assertAlmostEqual(win._loop_end, 150.0)
            self.assertAlmostEqual(win.seek_pending, 150.0, places=1)

            # Dragging A handle to 100s scrubs preview to A
            win._last_loop_preview_seek = 0.0
            win.on_timeline_loop_changed(100.0 / 240.0, 150.0 / 240.0, 100.0 / 240.0)
            self.assertAlmostEqual(win.seek_pending, 100.0, places=1)

            # Finishing handle drag clears _loop_adjusting and starts playback at A
            win.on_timeline_loop_finished(100.0 / 240.0, 150.0 / 240.0, "end")
            self.assertFalse(win._loop_adjusting)
            self.assertAlmostEqual(win._loop_start, 100.0)
            self.assertAlmostEqual(win.seek_pending, 100.0)

            # Second double-click on timeline removes loop cleanly
            win.on_timeline_loop_toggle(0.5)
            self.assertIsNone(win._loop_start)
            self.assertIsNone(win._loop_end)
        finally:
            win.close()
            win.deleteLater()

    def test_loop_section_dialog_validates_and_accepts(self):
        current_pos = [103.0]
        dlg = LoopSectionDialog(
            track_title="Test Song",
            duration=240.0,
            get_current_position=lambda: current_pos[0],
            dark_mode=True,
        )
        self.assertFalse(dlg.apply_btn.isEnabled())
        self.assertFalse(dlg.clear_btn.isEnabled())

        # Fill A via Now button (1:43) and type B (2:30)
        dlg.start_now_btn.click()
        self.assertEqual(dlg.start_input.text(), "01:43")
        dlg.end_input.setText("2:30")
        self.assertTrue(dlg.apply_btn.isEnabled())
        self.assertIn("47s", dlg.summary_label.text())

        # Invalid B <= A disables Apply
        dlg.end_input.setText("1:00")
        self.assertFalse(dlg.apply_btn.isEnabled())
        self.assertIn("after start", dlg.summary_label.text().lower())

        # Restore valid range and apply
        dlg.end_input.setText("2:30")
        dlg._on_apply()
        self.assertEqual(dlg.result(), LoopSectionDialog.DialogCode.Accepted)
        self.assertAlmostEqual(dlg.start_seconds, 103.0)
        self.assertAlmostEqual(dlg.end_seconds, 150.0)
        self.assertFalse(dlg.clear_requested)

    def test_loop_section_dialog_clear_button(self):
        dlg = LoopSectionDialog(
            track_title="Test Song",
            duration=240.0,
            initial_start=103.0,
            initial_end=150.0,
            dark_mode=False,
        )
        self.assertTrue(dlg.clear_btn.isEnabled())
        self.assertEqual(dlg.start_input.text(), "01:43")
        self.assertEqual(dlg.end_input.text(), "02:30")

        dlg.clear_btn.click()
        self.assertEqual(dlg.result(), LoopSectionDialog.DialogCode.Accepted)
        self.assertTrue(dlg.clear_requested)
        self.assertIsNone(dlg.start_seconds)
        self.assertIsNone(dlg.end_seconds)

    def test_update_playback_loops_from_b_back_to_a(self):
        audio = MagicMock()
        audio.is_playing = True
        audio.duration = 240.0
        audio.get_position.return_value = 150.02
        audio.is_busy.return_value = True
        audio.get_visualizer_data.return_value = ([0.0] * 48, 0.0)

        slider = SpectrumProgressSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 1000)

        state = SimpleNamespace(
            _is_video_mode=False,
            _audio_loaded=True,
            audio=audio,
            video_engine=MagicMock(),
            _loop_start=103.0,
            _loop_end=150.0,
            video_recorder=SimpleNamespace(is_recording=False),
            _is_ui_actively_visible=lambda: True,
            _floating_video_window=None,
            _last_total_time_text="",
            _last_current_time_text="",
            _last_slider_value=-1,
            dashboard=SimpleNamespace(
                progress_slider=slider,
                template_stage=MagicMock(),
                total_time=MagicMock(),
                current_time=MagicMock(),
            ),
            lyrics_engine=SimpleNamespace(has_lyrics=lambda: False),
            floating_lyrics=SimpleNamespace(isVisible=lambda: False),
            _on_song_finished=MagicMock(),
        )

        MainWindow.update_playback(state)
        audio.seek.assert_called_once_with(103.0)
        state._on_song_finished.assert_not_called()

        # While actively adjusting B handle, playback should NOT bounce back to A
        audio.seek.reset_mock()
        state._loop_adjusting = True
        MainWindow.update_playback(state)
        audio.seek.assert_not_called()

    def test_on_song_finished_wraps_to_loop_start_when_active(self):
        audio = MagicMock()
        timer = MagicMock()
        state = SimpleNamespace(
            _lyrics_sync_active=False,
            _song_finish_guard=False,
            _loop_start=103.0,
            _loop_end=240.0,
            _is_video_mode=False,
            _audio_loaded=True,
            repeat_mode=0,
            timer=timer,
            floating_lyrics=MagicMock(),
            video_recorder=SimpleNamespace(is_recording=False),
            audio=audio,
            video_engine=MagicMock(),
            _advance_to_next=MagicMock(),
        )

        MainWindow._on_song_finished(state)
        audio.seek.assert_called_once_with(103.0)
        timer.start.assert_called_once()
        state._advance_to_next.assert_not_called()
        self.assertFalse(state._song_finish_guard)

    def test_main_window_set_and_clear_loop_section(self):
        win = MainWindow()
        try:
            win._current_media_path = "dummy.mp3"
            win._audio_loaded = True
            win.audio.duration = 240.0
            win.audio.is_playing = False
            win.audio.get_position = lambda: 20.0

            ok = win.set_loop_section(103.0, 150.0, jump_to_start=True, start_playback=False)
            self.assertTrue(ok)
            self.assertAlmostEqual(win._loop_start, 103.0)
            self.assertAlmostEqual(win._loop_end, 150.0)
            self.assertAlmostEqual(win.seek_pending, 103.0)
            self.assertAlmostEqual(
                win.dashboard.progress_slider._loop_start_ratio, 103.0 / 240.0
            )
            self.assertAlmostEqual(
                win.dashboard.progress_slider._loop_end_ratio, 150.0 / 240.0
            )
            self.assertTrue(win.clear_loop_action.isEnabled())

            # Stop playback auto-clears the section loop
            win.stop_playback()
            self.assertIsNone(win._loop_start)
            self.assertIsNone(win._loop_end)
            self.assertIsNone(win.dashboard.progress_slider._loop_start_ratio)
            self.assertFalse(win.clear_loop_action.isEnabled())
        finally:
            win.close()
            win.deleteLater()

    def test_slider_click_while_paused_does_not_desync_play_button(self):
        win = MainWindow()
        try:
            win._current_media_path = "dummy.mp3"
            win._audio_loaded = True
            win.audio.file_path = "dummy.mp3"
            win.audio.duration = 240.0
            win.audio.is_playing = False
            win.audio.seek = MagicMock()

            # Clicking timeline while paused keeps audio paused with seek_pending set
            win.on_slider_moved(500)
            win.on_slider_released()
            win.audio.seek.assert_not_called()
            self.assertFalse(win.audio.is_playing)
            self.assertAlmostEqual(win.seek_pending, 120.0)

            # Starting loop from paused state invokes toggle_playback so play icon & timer sync
            win.toggle_playback = MagicMock()
            win.on_timeline_loop_toggle(120.0 / 240.0)
            win.toggle_playback.assert_called_once()
        finally:
            win.close()
            win.deleteLater()

    def test_cover_art_click_triggers_metadata_and_floating_timestamp_has_no_box(self):
        win = MainWindow()
        try:
            self.assertFalse(hasattr(win.header, "view_info_btn"))
            called = []
            win.show_metadata_panel = lambda: called.append("meta")
            win.dashboard.cover_label.clicked.emit()
            self.assertEqual(called, ["meta"])

            # Floating timestamp shows fixed-format MM:SS – MM:SS with zero QToolTip
            win.resize(1000, 600)
            win.show()
            slider = win.dashboard.progress_slider
            slider.set_duration(240.0)
            slider.set_loop_range(0.4, 0.6)
            slider._show_loop_tooltip(slider._ratio_to_x(0.4), active_handle="start")
            self.assertIsNotNone(slider._floating_time)
            self.assertTrue(slider._floating_time.isVisible())
            self.assertEqual(slider._floating_time._text, "01:36 – 02:24")
            w1 = slider._floating_time.width()

            slider.set_loop_range(0.42, 0.68)
            slider._show_loop_tooltip(slider._ratio_to_x(0.68), active_handle="end")
            self.assertEqual(slider._floating_time._text, "01:41 – 02:43")
            self.assertEqual(slider._floating_time.width(), w1)

            slider._hide_floating_text()
            self.assertFalse(slider._floating_time.isVisible())

            # Top-right View Lyrics button is hidden on Lyrics/Video and shown on secondary pages
            self.assertFalse(hasattr(win.header, "view_lyrics_btn"))
            win.content_stack.setCurrentIndex(0)
            self.assertTrue(win.dashboard.view_lyrics_btn.isHidden())
            for page_idx in (2, 3, 4, 5):  # Metadata, About, Equalizer, Templates
                win.content_stack.setCurrentIndex(page_idx)
                self.assertFalse(win.dashboard.view_lyrics_btn.isHidden())
            win.dashboard.view_lyrics_btn.click()
            self.assertEqual(win.content_stack.currentIndex(), 0)
            self.assertTrue(win.dashboard.view_lyrics_btn.isHidden())
        finally:
            win.close()
            win.deleteLater()


if __name__ == "__main__":
    unittest.main()

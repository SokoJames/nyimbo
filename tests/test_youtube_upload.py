import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

import config.youtube as youtube_config
from core.youtube_uploader import YouTubeUploadWorker
from ui.main_window import MainWindow
from ui.youtube_upload_dialog import YouTubeUploadDialog


class YouTubeUploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_upload_uses_selected_privacy_and_reports_video_url(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video_file:
            worker = YouTubeUploadWorker(
                "client.json",
                "token.json",
                video_file.name,
                "A title",
                "A description",
                "unlisted",
            )
            with patch("googleapiclient.discovery.build") as video_service:
                with patch(
                    "googleapiclient.http.MediaFileUpload"
                ) as media_upload:
                    request = (
                        video_service.return_value
                        .videos.return_value.insert.return_value
                    )
                    request.next_chunk.return_value = (
                        None,
                        {"id": "video-id"},
                    )
                    completed = []
                    worker.signals.completed.connect(completed.append)

                    worker._upload_video(object())

            insert = video_service.return_value.videos.return_value.insert
            self.assertEqual(
                insert.call_args.kwargs["body"]["status"]["privacyStatus"],
                "unlisted",
            )
            self.assertEqual(
                insert.call_args.kwargs["body"]["snippet"]["title"],
                "A title",
            )
            media_upload.assert_called_once()
            self.assertEqual(
                media_upload.call_args.kwargs["mimetype"],
                "video/mp4",
            )
            self.assertEqual(
                completed,
                ["https://www.youtube.com/watch?v=video-id"],
            )

    def test_upload_rejects_non_video_files(self):
        with tempfile.NamedTemporaryFile(suffix=".txt") as video_file:
            worker = YouTubeUploadWorker(
                "client.json",
                "token.json",
                video_file.name,
                "A title",
            )
            with self.assertRaisesRegex(ValueError, "video file"):
                worker._upload_video(object())

    def test_upload_rejects_missing_title(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video_file:
            worker = YouTubeUploadWorker(
                "client.json",
                "token.json",
                video_file.name,
                "",
            )
            with self.assertRaisesRegex(ValueError, "title is required"):
                worker._upload_video(object())

    def test_upload_dialog_defaults_to_private_and_uses_video_filename(self):
        dialog = YouTubeUploadDialog(r"C:\Music\sample video.mp4")

        title, description, visibility = dialog.upload_details()

        self.assertEqual(title, "sample video")
        self.assertEqual(description, "")
        self.assertEqual(visibility, "private")

    def test_bundled_oauth_client_json_skips_user_file_picker(self):
        with tempfile.NamedTemporaryFile(suffix=".json") as client_file:
            window = SimpleNamespace(settings=Mock())
            window.settings.value.return_value = ""
            with patch(
                "ui.main_window.resource_path",
                return_value=client_file.name,
            ):
                path = MainWindow._ensure_youtube_client_secrets(window)

        self.assertEqual(path, client_file.name)

    def test_placeholder_defaults_return_none_until_configured(self):
        self.assertIsNone(youtube_config.get_youtube_api_key())
        self.assertIsNone(youtube_config.get_youtube_oauth_client_config())

        with patch.object(youtube_config, "YOUTUBE_DATA_API_V3_KEY", "AIzaSyTestKey"):
            self.assertEqual(youtube_config.get_youtube_api_key(), "AIzaSyTestKey")

        with (
            patch.object(
                youtube_config,
                "YOUTUBE_OAUTH_CLIENT_ID",
                "123-abc.apps.googleusercontent.com",
            ),
            patch.object(youtube_config, "YOUTUBE_OAUTH_CLIENT_SECRET", "secret-123"),
        ):
            client_cfg = youtube_config.get_youtube_oauth_client_config()
            self.assertEqual(
                client_cfg["installed"]["client_id"],
                "123-abc.apps.googleusercontent.com",
            )
            self.assertEqual(client_cfg["installed"]["client_secret"], "secret-123")

    def test_placeholder_oauth_json_is_detected(self):
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", encoding="utf-8", delete=False
        ) as temp_file:
            json.dump(
                {
                    "installed": {
                        "client_id": "YOUR_YOUTUBE_OAUTH_CLIENT_ID.apps.googleusercontent.com",
                        "client_secret": "YOUR_YOUTUBE_OAUTH_CLIENT_SECRET",
                    }
                },
                temp_file,
            )
            temp_path = temp_file.name

        try:
            self.assertTrue(youtube_config.is_placeholder_oauth_client_json(temp_path))
        finally:
            os.remove(temp_path)

    def test_connect_channel_fetches_channel_title_and_passes_api_key_if_set(self):
        worker = YouTubeUploadWorker(
            client_secrets_path=None,
            token_path="token.json",
            video_path=None,
            client_config={"installed": {"client_id": "id", "client_secret": "sec"}},
            api_key="test-api-key",
            force_reauth=True,
        )
        completed = []
        worker.signals.completed.connect(completed.append)

        with (
            patch.object(worker, "_authorized_credentials", return_value=object()),
            patch("googleapiclient.discovery.build") as youtube_build,
        ):
            youtube_build.return_value.channels.return_value.list.return_value.execute.return_value = {
                "items": [{"id": "UC123", "snippet": {"title": "Nyimbo Official"}}]
            }
            worker.run()

        self.assertEqual(youtube_build.call_args.kwargs["developerKey"], "test-api-key")
        self.assertEqual(worker.connected_channel_id, "UC123")
        self.assertEqual(worker.connected_channel_title, "Nyimbo Official")
        self.assertEqual(completed, ["Connected YouTube channel: Nyimbo Official"])

    def test_connect_channel_fails_when_google_account_has_no_channel(self):
        worker = YouTubeUploadWorker(
            client_secrets_path=None,
            token_path="token.json",
            video_path=None,
            client_config={"installed": {"client_id": "id", "client_secret": "sec"}},
        )
        failed = []
        worker.signals.failed.connect(failed.append)

        with (
            patch.object(worker, "_authorized_credentials", return_value=object()),
            patch("googleapiclient.discovery.build") as youtube_build,
        ):
            youtube_build.return_value.channels.return_value.list.return_value.execute.return_value = {
                "items": []
            }
            worker.run()

        self.assertEqual(len(failed), 1)
        self.assertIn("No YouTube channel", failed[0])

    def test_resolve_youtube_auth_uses_python_placeholder_config_when_filled(self):
        window = SimpleNamespace(
            settings=Mock(),
            _ensure_youtube_client_secrets=Mock(return_value="should-not-be-called"),
        )
        sample_cfg = {"installed": {"client_id": "id", "client_secret": "sec"}}
        with patch("ui.main_window.get_youtube_oauth_client_config", return_value=sample_cfg):
            secrets_path, client_config = MainWindow._resolve_youtube_auth(window)

        self.assertIsNone(secrets_path)
        self.assertEqual(client_config, sample_cfg)
        window._ensure_youtube_client_secrets.assert_not_called()

    def test_missing_oauth_client_does_not_prompt_user_for_setup(self):
        window = SimpleNamespace(settings=Mock())
        window.settings.value.return_value = ""
        with (
            patch("ui.main_window.resource_path", return_value="nonexistent.json"),
            patch("ui.main_window.QMessageBox.warning") as warning_box,
            patch("ui.main_window.QFileDialog.getOpenFileName") as file_dialog,
        ):
            path = MainWindow._ensure_youtube_client_secrets(window)

        self.assertIsNone(path)
        warning_box.assert_called_once()
        file_dialog.assert_not_called()

    def test_youtube_menu_only_has_connect_and_disconnect_actions(self):
        from PyQt6.QtCore import QPoint, QRect
        from PyQt6.QtWidgets import QMenu, QWidget

        host = QWidget()
        btn = Mock()
        btn.rect.return_value = QRect(0, 0, 20, 20)
        btn.mapToGlobal.return_value = QPoint(0, 0)
        host._youtube_token_path = "nonexistent_token.json"
        host._youtube_worker = None
        host.settings = Mock()
        host.header = SimpleNamespace(youtube_btn=btn)
        host.connect_youtube_account = Mock()
        host.disconnect_youtube_account = Mock()
        captured_actions = []

        def fake_exec(menu_self, _pos):
            captured_actions.extend(
                action.text() for action in menu_self.actions() if action.text()
            )

        with patch.object(QMenu, "exec", fake_exec):
            MainWindow.show_youtube_menu(host)

        self.assertEqual(
            captured_actions,
            ["Connect YouTube channel...", "Disconnect channel"],
        )

    def test_prompt_after_recording_exports_directly_when_youtube_not_connected(self):
        from PyQt6.QtWidgets import QWidget

        host = QWidget()
        host._youtube_token_path = "nonexistent_token.json"
        host._reset_record_button = Mock()
        host._default_video_export_path = Mock(return_value="song.mp4")
        host._begin_video_export = Mock(return_value=True)
        host.video_recorder = Mock()
        host.statusBar = Mock()

        with patch(
            "ui.main_window.QFileDialog.getSaveFileName",
            return_value=("chosen.mp4", "MP4 Video (*.mp4)"),
        ):
            MainWindow._prompt_after_recording(host, "My Song")

        host._begin_video_export.assert_called_once_with(
            "chosen.mp4", "My Song", automatic=False
        )

    def test_prompt_after_recording_uploads_directly_when_youtube_connected(self):
        from PyQt6.QtWidgets import QDialog, QMessageBox, QWidget

        with tempfile.NamedTemporaryFile(suffix=".json") as token_file:
            host = QWidget()
            host._youtube_token_path = token_file.name
            host._pending_youtube_upload = None
            host._reset_record_button = Mock()
            host._default_video_export_path = Mock(return_value="My Song.mp4")
            host._resolve_youtube_auth = Mock(return_value=("client.json", None))
            host._begin_video_export = Mock(return_value=True)
            host._start_youtube_worker = Mock()
            host._video_export_worker = None
            host._video_export_title = "My Song"
            host._video_export_automatic = False
            host._video_export_progress_dialog = None
            host.video_recorder = Mock()
            host.header = SimpleNamespace(record_btn=Mock())
            host.statusBar = Mock()

            selected = {"button": None}

            def choose_upload(box_self):
                for button in box_self.buttons():
                    if button.text() == "Upload to YouTube":
                        selected["button"] = button
                        break
                return 0

            with (
                patch.object(QMessageBox, "exec", choose_upload),
                patch.object(
                    QMessageBox,
                    "clickedButton",
                    lambda _box_self: selected["button"],
                ),
                patch.object(
                    YouTubeUploadDialog,
                    "exec",
                    return_value=QDialog.DialogCode.Accepted,
                ),
                patch.object(
                    YouTubeUploadDialog,
                    "upload_details",
                    return_value=("My Song", "Lyrics video", "unlisted"),
                ),
            ):
                MainWindow._prompt_after_recording(host, "My Song")

            self.assertIsNotNone(host._pending_youtube_upload)
            temp_path = host._pending_youtube_upload["temp_video_path"]
            host._begin_video_export.assert_called_once_with(
                temp_path, "My Song", automatic=False
            )

            MainWindow._on_video_export_completed(host, True, temp_path)

            host._start_youtube_worker.assert_called_once_with(
                "client.json",
                action="upload",
                video_path=temp_path,
                title="My Song",
                description="Lyrics video",
                visibility="unlisted",
                client_config=None,
                cleanup_video_path=temp_path,
            )
            if os.path.exists(temp_path):
                os.remove(temp_path)


if __name__ == "__main__":
    unittest.main()

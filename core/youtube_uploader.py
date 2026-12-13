import mimetypes
import os
import tempfile

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from config.youtube import get_youtube_api_key, is_placeholder_oauth_client_json


YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
YOUTUBE_READONLY_SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
YOUTUBE_SCOPES = [YOUTUBE_UPLOAD_SCOPE, YOUTUBE_READONLY_SCOPE]


class YouTubeUploadSignals(QObject):
    progress = pyqtSignal(int)
    completed = pyqtSignal(str)
    failed = pyqtSignal(str)


class YouTubeUploadWorker(QRunnable):
    def __init__(
        self,
        client_secrets_path,
        token_path,
        video_path=None,
        title="",
        description="",
        visibility="private",
        client_config=None,
        api_key=None,
        force_reauth=False,
    ):
        super().__init__()
        self.client_secrets_path = client_secrets_path
        self.token_path = token_path
        self.video_path = video_path
        self.title = title
        self.description = description
        self.visibility = visibility
        self.client_config = client_config
        self.api_key = get_youtube_api_key() if api_key is None else api_key
        self.force_reauth = force_reauth
        self.connected_channel_id = ""
        self.connected_channel_title = ""
        self.signals = YouTubeUploadSignals()

    def run(self):
        try:
            credentials = self._authorized_credentials()
            if not self.video_path:
                channel = self._fetch_connected_channel(credentials)
                self.connected_channel_id = channel["id"]
                self.connected_channel_title = channel["title"]
                self.signals.completed.emit(
                    f"Connected YouTube channel: {channel['title']}"
                )
                return
            self._upload_video(credentials)
        except Exception as exc:
            self.signals.failed.emit(str(exc))

    def _authorized_credentials(self):
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow

        if self.client_config is None and (
            not self.client_secrets_path
            or not os.path.isfile(self.client_secrets_path)
            or is_placeholder_oauth_client_json(self.client_secrets_path)
        ):
            raise FileNotFoundError(
                "YouTube integration is not configured in this build of Nyimbo."
            )

        credentials = None
        if not self.force_reauth and os.path.isfile(self.token_path):
            credentials = Credentials.from_authorized_user_file(self.token_path)
            if not credentials.has_scopes(YOUTUBE_SCOPES):
                credentials = None
            elif credentials.expired and credentials.refresh_token:
                credentials.refresh(Request())

        if credentials is None or not credentials.valid:
            if self.client_config is not None:
                flow = InstalledAppFlow.from_client_config(
                    self.client_config,
                    YOUTUBE_SCOPES,
                )
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.client_secrets_path,
                    YOUTUBE_SCOPES,
                )
            if self.force_reauth:
                credentials = flow.run_local_server(
                    port=0,
                    prompt="select_account consent",
                )
            else:
                credentials = flow.run_local_server(port=0)

        self._save_credentials(credentials)
        return credentials

    def _build_youtube_service(self, credentials):
        from googleapiclient.discovery import build

        build_kwargs = {
            "credentials": credentials,
            "cache_discovery": False,
        }
        if self.api_key:
            build_kwargs["developerKey"] = self.api_key
        return build("youtube", "v3", **build_kwargs)

    def _fetch_connected_channel(self, credentials):
        youtube = self._build_youtube_service(credentials)
        response = youtube.channels().list(part="snippet", mine=True).execute()
        items = response.get("items") or []
        if not items:
            raise RuntimeError(
                "No YouTube channel was found for this Google account. "
                "Create a YouTube channel at youtube.com and try again."
            )
        channel = items[0]
        snippet = channel.get("snippet") or {}
        return {
            "id": channel.get("id", ""),
            "title": snippet.get("title") or "YouTube Channel",
        }

    def _save_credentials(self, credentials):
        token_directory = os.path.dirname(self.token_path)
        os.makedirs(token_directory, exist_ok=True)
        descriptor, temporary_path = tempfile.mkstemp(
            prefix=".nyimbo-youtube-",
            suffix=".json",
            dir=token_directory,
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as token_file:
                token_file.write(credentials.to_json())
            os.replace(temporary_path, self.token_path)
        finally:
            if os.path.exists(temporary_path):
                os.remove(temporary_path)

    def _upload_video(self, credentials):
        from googleapiclient.http import MediaFileUpload

        if not os.path.isfile(self.video_path):
            raise FileNotFoundError(
                f"The video file no longer exists: {self.video_path}"
            )
        mime_type, _ = mimetypes.guess_type(self.video_path)
        if not mime_type or not mime_type.startswith("video/"):
            raise ValueError("Choose a video file in a supported format.")
        if not self.title.strip():
            raise ValueError("A YouTube video title is required.")
        if len(self.title) > 100:
            raise ValueError("YouTube video titles must be 100 characters or fewer.")
        if len(self.description) > 5000:
            raise ValueError(
                "YouTube video descriptions must be 5000 characters or fewer."
            )
        if self.visibility not in {"private", "unlisted", "public"}:
            raise ValueError("Choose a valid YouTube video visibility.")

        youtube = self._build_youtube_service(credentials)
        request = youtube.videos().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": self.title.strip(),
                    "description": self.description,
                    "categoryId": "10",
                },
                "status": {"privacyStatus": self.visibility},
            },
            media_body=MediaFileUpload(
                self.video_path,
                mimetype=mime_type,
                chunksize=8 * 1024 * 1024,
                resumable=True,
            ),
        )

        response = None
        while response is None:
            status, response = request.next_chunk()
            if status is not None:
                self.signals.progress.emit(
                    min(100, max(0, int(status.progress() * 100)))
                )

        video_id = response.get("id")
        if not video_id:
            raise RuntimeError("YouTube completed the upload without a video ID.")
        self.signals.progress.emit(100)
        self.signals.completed.emit(
            f"https://www.youtube.com/watch?v={video_id}"
        )

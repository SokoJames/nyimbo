"""Placeholders and helpers for YouTube Data API v3 & Google OAuth 2.0 Client Auth.

Replace the placeholder values below with your Google Cloud Console
credentials before distributing Nyimbo, OR save your downloaded Desktop
OAuth JSON file at ``config/youtube_oauth_client.json``.
"""

import json
import os

# ---------------------------------------------------------------------------
# 1. YouTube Data API v3 API Key Placeholder
# ---------------------------------------------------------------------------
# Optional for OAuth-authenticated calls (channel lookup & video upload use
# OAuth 2.0 credentials), or used when calling YouTube Data API v3 with an API key.
YOUTUBE_DATA_API_V3_KEY = "YOUR_YOUTUBE_DATA_API_V3_KEY"

# ---------------------------------------------------------------------------
# 2. Google OAuth 2.0 Desktop Client Auth Placeholders
# ---------------------------------------------------------------------------
# Create an OAuth 2.0 Client ID (Application type: Desktop app) in
# Google Cloud Console -> APIs & Services -> Credentials, with YouTube Data API v3 enabled.
YOUTUBE_OAUTH_PROJECT_ID = "YOUR_GOOGLE_CLOUD_PROJECT_ID"
YOUTUBE_OAUTH_CLIENT_ID = "YOUR_YOUTUBE_OAUTH_CLIENT_ID.apps.googleusercontent.com"
YOUTUBE_OAUTH_CLIENT_SECRET = "YOUR_YOUTUBE_OAUTH_CLIENT_SECRET"

YOUTUBE_OAUTH_AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
YOUTUBE_OAUTH_TOKEN_URI = "https://oauth2.googleapis.com/token"
YOUTUBE_OAUTH_CERT_URL = "https://www.googleapis.com/oauth2/v1/certs"
YOUTUBE_OAUTH_REDIRECT_URIS = ["http://localhost"]

# Relative path to an optional downloaded Google Cloud Desktop OAuth JSON file.
YOUTUBE_OAUTH_CLIENT_JSON_PATH = os.path.join("config", "youtube_oauth_client.json")


def is_placeholder_value(value: str) -> bool:
    """Return True if a credential value is blank or still uses a placeholder."""
    text = (value or "").strip()
    return not text or text.startswith("YOUR_")


def get_youtube_api_key():
    """Return the configured YouTube Data API v3 key, or None if unset."""
    if is_placeholder_value(YOUTUBE_DATA_API_V3_KEY):
        return None
    return YOUTUBE_DATA_API_V3_KEY.strip()


def get_youtube_oauth_client_config():
    """Return a Google OAuth 'installed' client dict if placeholders were filled."""
    if is_placeholder_value(YOUTUBE_OAUTH_CLIENT_ID) or is_placeholder_value(
        YOUTUBE_OAUTH_CLIENT_SECRET
    ):
        return None

    installed = {
        "client_id": YOUTUBE_OAUTH_CLIENT_ID.strip(),
        "client_secret": YOUTUBE_OAUTH_CLIENT_SECRET.strip(),
        "auth_uri": YOUTUBE_OAUTH_AUTH_URI,
        "token_uri": YOUTUBE_OAUTH_TOKEN_URI,
        "auth_provider_x509_cert_url": YOUTUBE_OAUTH_CERT_URL,
        "redirect_uris": list(YOUTUBE_OAUTH_REDIRECT_URIS),
    }
    if not is_placeholder_value(YOUTUBE_OAUTH_PROJECT_ID):
        installed["project_id"] = YOUTUBE_OAUTH_PROJECT_ID.strip()
    return {"installed": installed}


def is_placeholder_oauth_client_json(path: str) -> bool:
    """Return True if a JSON file exists and explicitly contains placeholder IDs."""
    if not path or not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = handle.read().strip()
        if not raw:
            return False
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError):
        return False

    section = data.get("installed") or data.get("web") or {}
    client_id = section.get("client_id", "")
    client_secret = section.get("client_secret", "")
    return is_placeholder_value(client_id) or is_placeholder_value(client_secret)

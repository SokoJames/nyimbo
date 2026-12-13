import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

from PyQt6.QtCore import QThread, pyqtSignal

from core.utils import get_app_version

GITHUB_RELEASES_API_URL = (
    "https://api.github.com/repos/SokoJames/nyimbo/releases/latest"
)
GITHUB_RELEASES_PAGE_URL = "https://github.com/SokoJames/nyimbo/releases"


def parse_version(version_str: str):
    """Parse semantic version strings like 'v1.2.3' or '1.2.3-beta.1' for comparison."""
    text = (version_str or "").strip().lstrip("vV")
    if not text:
        return (0,), (1, ())

    main_part, _, pre_part = text.partition("-")
    numbers = []
    for segment in main_part.split("."):
        match = re.match(r"(\d+)", segment)
        numbers.append(int(match.group(1)) if match else 0)
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()

    # Stable releases sort higher than pre-releases (1 > 0)
    if not pre_part:
        return tuple(numbers), (1, ())

    pre_tokens = []
    for token in re.split(r"[.\-_]", pre_part):
        if token.isdigit():
            pre_tokens.append((0, int(token)))
        elif token:
            pre_tokens.append((1, token.casefold()))
    return tuple(numbers), (0, tuple(pre_tokens))


def is_newer_version(latest: str, current: str) -> bool:
    """Return True when latest represents a strictly newer version than current."""
    latest_nums, latest_pre = parse_version(latest)
    current_nums, current_pre = parse_version(current)

    max_len = max(len(latest_nums), len(current_nums))
    padded_latest = latest_nums + (0,) * (max_len - len(latest_nums))
    padded_current = current_nums + (0,) * (max_len - len(current_nums))

    if padded_latest != padded_current:
        return padded_latest > padded_current
    return latest_pre > current_pre


def _normalized_arch(machine: str = None) -> str:
    raw = (machine or platform.machine() or "").strip().lower()
    if raw in ("amd64", "x86_64", "x64"):
        return "x64"
    if raw in ("arm64", "aarch64"):
        return "arm64"
    if raw in ("x86", "i386", "i686"):
        return "x86"
    return raw


def is_installed_windows_app() -> bool:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    app_dir = os.path.dirname(os.path.abspath(sys.executable))
    return any(
        name.lower().startswith("unins") and name.lower().endswith(".exe")
        for name in os.listdir(app_dir)
    )


def select_release_asset(
    assets: list,
    platform_name: str = None,
    machine: str = None,
    installed_windows: bool = None,
):
    """Pick the best downloadable asset for the current OS and architecture."""
    if not assets:
        return None

    plat = platform_name or sys.platform
    arch = _normalized_arch(machine)
    if installed_windows is None:
        installed_windows = is_installed_windows_app()

    normalized = []
    for asset in assets:
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or asset.get("url") or "")
        if not name or not url.startswith("https://"):
            continue
        normalized.append(
            {
                "name": name,
                "url": url,
                "size": int(asset.get("size") or 0),
                "digest": str(asset.get("digest") or ""),
            }
        )

    if not normalized:
        return None

    def score_windows(item):
        lower = item["name"].lower()
        is_exe = lower.endswith(".exe")
        is_zip = lower.endswith(".zip") and "portable" in lower
        if not (is_exe or is_zip):
            return -1
        score = 10
        if arch and arch in lower:
            score += 20
        elif any(other in lower for other in ("x64", "arm64", "x86") if other != arch):
            return -1
        if installed_windows:
            score += 5 if is_exe else 1
        elif getattr(sys, "frozen", False):
            score += 5 if is_zip else 3
        else:
            score += 5 if is_exe else 2
        return score

    def score_linux(item):
        lower = item["name"].lower()
        if lower.endswith(".deb"):
            if arch and ("amd64" if arch == "x64" else arch) in lower:
                return 30
            return 20
        if lower.endswith(".tar.gz") or lower.endswith(".appimage"):
            return 10
        return -1

    scorer = score_windows if plat == "win32" else score_linux
    ranked = sorted(
        ((scorer(item), item) for item in normalized),
        key=lambda pair: pair[0],
        reverse=True,
    )
    best_score, best_item = ranked[0]
    return best_item if best_score > 0 else None


def fetch_latest_release(
    api_url: str = GITHUB_RELEASES_API_URL,
    timeout: int = 10,
) -> dict:
    """Query GitHub Releases API for the latest published release."""
    request = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Nyimbo/{get_app_version()}",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))

    tag_name = str(payload.get("tag_name") or "").strip()
    version = tag_name.lstrip("vV") or str(payload.get("name") or "").strip().lstrip("vV")
    return {
        "version": version,
        "tag_name": tag_name,
        "name": str(payload.get("name") or tag_name or version).strip(),
        "body": str(payload.get("body") or "").strip(),
        "html_url": str(payload.get("html_url") or GITHUB_RELEASES_PAGE_URL).strip(),
        "assets": list(payload.get("assets") or []),
    }


def download_release_asset(
    url: str,
    filename: str,
    dest_dir: str = None,
    progress_callback=None,
    cancel_event: threading.Event = None,
    expected_sha256: str = "",
    timeout: int = 30,
) -> str:
    """Download a release asset to disk, verifying integrity if a digest is provided."""
    if not url.startswith("https://"):
        raise ValueError("Update URL must use HTTPS.")

    target_dir = dest_dir or tempfile.gettempdir()
    os.makedirs(target_dir, exist_ok=True)
    safe_name = os.path.basename(filename) or "nyimbo-update"
    final_path = os.path.join(target_dir, safe_name)
    staging_path = final_path + ".partial"

    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/octet-stream",
            "User-Agent": f"Nyimbo/{get_app_version()}",
        },
    )
    hasher = hashlib.sha256()
    expected_hex = ""
    if expected_sha256:
        expected_hex = expected_sha256.split(":", 1)[-1].strip().lower()

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            total = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            with open(staging_path, "wb") as handle:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError("Update download canceled.")
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    handle.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if progress_callback is not None:
                        progress_callback(downloaded, total)

        if not os.path.isfile(staging_path) or os.path.getsize(staging_path) == 0:
            raise RuntimeError("Downloaded update file is empty.")

        if expected_hex and hasher.hexdigest().lower() != expected_hex:
            raise RuntimeError("Downloaded update failed SHA-256 verification.")

        os.replace(staging_path, final_path)
        return final_path
    except Exception:
        if os.path.exists(staging_path):
            try:
                os.remove(staging_path)
            except OSError:
                pass
        raise


def launch_downloaded_update(downloaded_path: str) -> tuple[bool, bool]:
    """
    Launch a downloaded installer or reveal an archive/package for installation.
    Returns (launched, should_quit_app).
    """
    path = os.path.abspath(downloaded_path)
    if not os.path.isfile(path):
        return False, False

    if sys.platform == "win32" and path.lower().endswith(".exe"):
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
        subprocess.Popen(
            [path, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"],
            creationflags=creationflags,
            close_fds=True,
        )
        return True, True

    if sys.platform == "win32":
        subprocess.Popen(["explorer", f"/select,{path}"])
        return True, False

    return False, False


class UpdateCheckWorker(QThread):
    check_finished = pyqtSignal(bool, object, str)

    def __init__(
        self,
        current_version: str = None,
        manual: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.current_version = current_version or get_app_version()
        self.manual = bool(manual)

    def run(self):
        try:
            release = fetch_latest_release()
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            self.check_finished.emit(self.manual, None, str(exc))
            return

        if release and is_newer_version(release["version"], self.current_version):
            self.check_finished.emit(self.manual, release, "")
        else:
            self.check_finished.emit(self.manual, None, "")


class UpdateDownloadWorker(QThread):
    download_progress = pyqtSignal(int, int)
    download_finished = pyqtSignal(bool, str)

    def __init__(
        self,
        url: str,
        filename: str,
        expected_sha256: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.url = url
        self.filename = filename
        self.expected_sha256 = expected_sha256
        self.cancel_event = threading.Event()

    def cancel(self):
        self.cancel_event.set()

    def run(self):
        try:
            path = download_release_asset(
                self.url,
                self.filename,
                progress_callback=self.download_progress.emit,
                cancel_event=self.cancel_event,
                expected_sha256=self.expected_sha256,
            )
            self.download_finished.emit(True, path)
        except Exception as exc:
            self.download_finished.emit(False, str(exc))

"""Google Drive files.

Authentication modes (``sources.gdrive.auth``):

* ``public``          - "anyone with the link" files, no credentials.
* ``api_key``         - Drive API with an API key (public files; avoids the
                        large-file warning page).
* ``service_account`` - a service-account JSON key; share the file or folder
                        with the service account's email.
* ``oauth``           - your own Google account; run ``reelscribe auth gdrive``
                        once to create the token file.
* ``auto`` (default)  - the first of oauth token, service account, API key,
                        public that is configured.
"""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path
from typing import Dict, Optional

from ..errors import MissingDependencyError, SourceError
from ..http import download, probe_size, request_json, safe_filename
from ..media import probe_duration
from ..models import MediaFile
from .base import Source, StreamInfo

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
DRIVE_HOST = re.compile(r"^https?://(?:drive|docs)\.google\.com/|^https?://drive\.usercontent\.google\.com/", re.I)
ID_PATTERNS = [
    re.compile(r"/file/d/([\w-]{20,})"),
    re.compile(r"[?&]id=([\w-]{20,})"),
    re.compile(r"^([\w-]{20,})$"),
]
API = "https://www.googleapis.com/drive/v3/files/"


def parse_drive_id(uri: str) -> Optional[str]:
    for pattern in ID_PATTERNS:
        match = pattern.search(uri.strip())
        if match:
            return match.group(1)
    return None


class GoogleDriveSource(Source):
    name = "gdrive"
    priority = 10

    @classmethod
    def matches(cls, uri: str) -> bool:
        return bool(DRIVE_HOST.match(uri)) and parse_drive_id(uri) is not None

    def cache_key(self, uri: str) -> str:
        return f"gdrive:{parse_drive_id(uri) or uri}"

    # -- auth ------------------------------------------------------------
    def _mode(self) -> str:
        mode = (self.config.get("auth") or "auto").lower()
        if mode != "auto":
            return mode
        token = self.config.get("oauth_token_file")
        if token and Path(token).expanduser().exists():
            return "oauth"
        sa = self.config.get("service_account_file")
        if sa and Path(sa).expanduser().exists():
            return "service_account"
        if self.config.get("api_key"):
            return "api_key"
        return "public"

    def _bearer_token(self, mode: str) -> str:
        try:
            from google.auth.transport.requests import Request
        except ImportError:
            raise MissingDependencyError("google-auth", "gdrive")
        if mode == "service_account":
            from google.oauth2 import service_account

            path = Path(str(self.config.get("service_account_file"))).expanduser()
            creds = service_account.Credentials.from_service_account_file(str(path), scopes=SCOPES)
        else:
            from google.oauth2.credentials import Credentials

            path = Path(str(self.config.get("oauth_token_file"))).expanduser()
            if not path.exists():
                raise SourceError(
                    f"No Google OAuth token at {path}. Run `reelscribe auth gdrive` first."
                )
            creds = Credentials.from_authorized_user_file(str(path), SCOPES)
        creds.refresh(Request())
        if mode == "oauth":
            path.write_text(creds.to_json(), encoding="utf-8")
        return creds.token

    # -- fetch -----------------------------------------------------------
    def _resolve(self, uri: str) -> tuple[str, str, Dict[str, str], Optional[str], Optional[str], Optional[int]]:
        """Return (file id, download url, headers, title, mime type, size)."""
        file_id = parse_drive_id(uri)
        if not file_id:
            raise SourceError(f"Not a Google Drive link: {uri}")
        mode = self._mode()
        title: Optional[str] = None
        mime: Optional[str] = None
        size: Optional[int] = None

        if mode == "public":
            url = (
                "https://drive.usercontent.google.com/download?"
                + urllib.parse.urlencode({"id": file_id, "export": "download", "confirm": "t"})
            )
            headers: Dict[str, str] = {}
        else:
            params = {"supportsAllDrives": "true"}
            headers = {}
            if mode == "api_key":
                params["key"] = str(self.config.get("api_key"))
            elif mode in ("service_account", "oauth"):
                headers["Authorization"] = f"Bearer {self._bearer_token(mode)}"
            else:
                raise SourceError(f"Unknown sources.gdrive.auth mode: {mode}")
            meta = request_json(
                API + file_id + "?"
                + urllib.parse.urlencode({**params, "fields": "name,mimeType,size"}),
                headers=headers,
            )
            title = meta.get("name")
            mime = meta.get("mimeType")
            size = int(meta["size"]) if meta.get("size") else None
            url = API + file_id + "?" + urllib.parse.urlencode({**params, "alt": "media"})
        return file_id, url, headers, title, mime, size

    def fetch(self, uri: str, dest_dir: Path) -> MediaFile:
        mode = self._mode()
        file_id, url, headers, title, mime, _ = self._resolve(uri)
        try:
            path, content_type = download(
                url, dest_dir, headers=headers,
                filename=safe_filename(title) if title else f"{file_id}.video",
                progress=self.progress,
            )
        except SourceError as exc:
            if mode == "public":
                raise SourceError(
                    f"{exc} Share the file as 'Anyone with the link', or configure "
                    "sources.gdrive.auth (oauth, service_account or api_key)."
                )
            raise
        return MediaFile(
            path=path,
            source=f"https://drive.google.com/file/d/{file_id}/view",
            title=Path(title).stem if title else path.stem,
            mime_type=mime or content_type,
            duration=probe_duration(path),
            metadata={"drive_id": file_id, "auth": mode},
        )


    def stream_info(self, uri: str) -> Optional[StreamInfo]:
        file_id, url, headers, title, _, size = self._resolve(uri)
        return StreamInfo(
            url=url,
            headers=headers,
            title=Path(title).stem if title else None,
            size=size if size is not None else probe_size(url, headers),
            metadata={"drive_id": file_id, "auth": self._mode(),
                      "source": f"https://drive.google.com/file/d/{file_id}/view"},
        )


def run_oauth_flow(client_secrets: Path, token_file: Path) -> Path:
    """Open a browser to authorize read-only Drive access and save the token."""
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        raise MissingDependencyError("google-auth-oauthlib", "gdrive")
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secrets), SCOPES)
    creds = flow.run_local_server(port=0)
    token_file = token_file.expanduser()
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(creds.to_json(), encoding="utf-8")
    try:
        token_file.chmod(0o600)
    except OSError:
        pass
    return token_file

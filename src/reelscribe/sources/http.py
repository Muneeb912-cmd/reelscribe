"""Direct media URLs (S3, CDNs, any server that returns the file itself)."""

from __future__ import annotations

import mimetypes
import re
import urllib.parse
from pathlib import Path
from typing import Optional

from ..http import download, probe_size
from ..media import probe_duration
from ..models import MediaFile
from .base import Source, StreamInfo


class HttpSource(Source):
    name = "http"
    priority = 1000  # last resort: more specific sources go first

    @classmethod
    def matches(cls, uri: str) -> bool:
        return bool(re.match(r"https?://", uri))

    def fetch(self, uri: str, dest_dir: Path) -> MediaFile:
        headers = dict(self.config.get("headers") or {})
        name = Path(urllib.parse.urlsplit(uri).path).name or None
        path, content_type = download(uri, dest_dir, headers=headers, filename=name,
                                      progress=self.progress)
        return MediaFile(
            path=path,
            source=uri,
            title=path.stem,
            mime_type=content_type or mimetypes.guess_type(path.name)[0],
            duration=probe_duration(path),
        )

    def stream_info(self, uri: str) -> Optional[StreamInfo]:
        headers = dict(self.config.get("headers") or {})
        title = Path(urllib.parse.urlsplit(uri).path).stem or None
        return StreamInfo(url=uri, headers=headers, title=title, size=probe_size(uri, headers))

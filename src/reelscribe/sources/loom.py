"""Loom recordings.

Loom has no public download API, so this source uses the same endpoint the
Loom web player uses to get a video file for a share link. It works for
videos whose link setting lets anyone with the link watch. For private
videos, set ``sources.loom.cookie`` (or ``LOOM_COOKIE``) to the ``Cookie``
header of a browser session that can watch the video.

Only process recordings you own or have permission to use.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Optional

from ..errors import SourceError
from ..http import download, probe_size, request_json, safe_filename
from ..media import download_stream, probe_duration
from ..models import MediaFile
from .base import Source, StreamInfo

LOOM_ID = re.compile(r"(?:loom\.com/(?:share|embed|v|i)/)?(?:[\w-]*-)?([0-9a-f]{32})(?:[/?#]|$)")
LOOM_HOST = re.compile(r"^https?://(?:www\.)?loom\.com/", re.I)
API = "https://www.loom.com/api/campaigns/sessions/{id}/{kind}"


def parse_loom_id(uri: str) -> Optional[str]:
    match = LOOM_ID.search(uri.strip())
    return match.group(1) if match else None


class LoomSource(Source):
    name = "loom"
    priority = 10

    @classmethod
    def matches(cls, uri: str) -> bool:
        return bool(LOOM_HOST.match(uri)) and parse_loom_id(uri) is not None

    def cache_key(self, uri: str) -> str:
        return f"loom:{parse_loom_id(uri) or uri}"

    def _headers(self) -> Dict[str, str]:
        headers = {"Origin": "https://www.loom.com", "Referer": "https://www.loom.com/"}
        cookie = self.config.get("cookie")
        if cookie:
            headers["Cookie"] = cookie
        return headers

    def _metadata(self, video_id: str) -> Dict[str, Any]:
        try:
            data = request_json(
                "https://www.loom.com/v1/oembed?url=https://www.loom.com/share/" + video_id
            )
            return data if isinstance(data, dict) else {}
        except SourceError:
            return {}

    def _media_url(self, video_id: str) -> str:
        last_error: Optional[Exception] = None
        for kind in ("transcoded-url", "raw-url"):
            try:
                data = request_json(API.format(id=video_id, kind=kind), method="POST",
                                    headers=self._headers(), body={})
            except SourceError as exc:
                last_error = exc
                continue
            url = data.get("url") if isinstance(data, dict) else None
            if url:
                return url
        raise SourceError(
            f"Could not get a download link for Loom video {video_id}. Make sure the link "
            "is viewable by anyone with it, or set LOOM_COOKIE for private videos."
            + (f" ({last_error})" if last_error else "")
        )

    def fetch(self, uri: str, dest_dir: Path) -> MediaFile:
        video_id = parse_loom_id(uri)
        if not video_id:
            raise SourceError(f"Not a Loom link: {uri}")
        meta = self._metadata(video_id)
        title = meta.get("title") or f"loom-{video_id}"
        url = self._media_url(video_id)
        base = safe_filename(title, default=video_id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        if ".m3u8" in url.split("?")[0] or ".mpd" in url.split("?")[0]:
            path = download_stream(url, dest_dir / f"{base}.mp4")
            content_type = "video/mp4"
        else:
            ext = Path(url.split("?")[0]).suffix or ".mp4"
            path, content_type = download(url, dest_dir, filename=f"{base}{ext}",
                                          progress=self.progress)
        return MediaFile(
            path=path,
            source=f"https://www.loom.com/share/{video_id}",
            title=title,
            mime_type=content_type or "video/mp4",
            duration=probe_duration(path) or meta.get("duration"),
            metadata={"loom_id": video_id, "author": meta.get("author_name")},
        )

    def stream_info(self, uri: str) -> Optional[StreamInfo]:
        video_id = parse_loom_id(uri)
        if not video_id:
            return None
        meta = self._metadata(video_id)
        url = self._media_url(video_id)
        is_stream = any(ext in url.split("?")[0] for ext in (".m3u8", ".mpd"))
        return StreamInfo(
            url=url,
            title=meta.get("title") or f"loom-{video_id}",
            size=None if is_stream else probe_size(url),
            metadata={"loom_id": video_id, "author": meta.get("author_name"),
                      "source": f"https://www.loom.com/share/{video_id}"},
        )

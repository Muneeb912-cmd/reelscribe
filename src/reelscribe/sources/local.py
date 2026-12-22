"""Videos already on disk."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from ..errors import SourceError
from ..media import probe_duration
from ..models import MediaFile
from .base import Source


class LocalSource(Source):
    name = "local"
    priority = 90

    @classmethod
    def matches(cls, uri: str) -> bool:
        if uri.startswith("file://"):
            return True
        return "://" not in uri and Path(uri).expanduser().exists()

    @staticmethod
    def _path(uri: str) -> Path:
        if uri.startswith("file://"):
            uri = uri[len("file://"):]
        return Path(uri).expanduser().resolve()

    def cache_key(self, uri: str) -> str:
        path = self._path(uri)
        try:
            stat = path.stat()
            return f"local:{path}:{stat.st_size}:{int(stat.st_mtime)}"
        except OSError:
            return f"local:{path}"

    def fetch(self, uri: str, dest_dir: Path) -> MediaFile:
        path = self._path(uri)
        if not path.is_file():
            raise SourceError(f"File not found: {path}")
        return MediaFile(
            path=path,
            source=str(path),
            title=path.stem,
            mime_type=mimetypes.guess_type(path.name)[0],
            duration=probe_duration(path),
        )

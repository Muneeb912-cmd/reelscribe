"""Base class and resolution logic for sources."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from ..errors import SourceError
from ..models import MediaFile


@dataclass
class StreamInfo:
    """A direct media URL that ffmpeg can read without downloading the whole file."""

    url: str
    headers: Dict[str, str] = field(default_factory=dict)
    title: Optional[str] = None
    size: Optional[int] = None  # bytes, when known
    metadata: Dict[str, Any] = field(default_factory=dict)


class Source(ABC):
    """Fetches a video identified by a URI (URL, path or ``scheme:id``) to local disk.

    Subclasses set ``name``, ``priority`` (lower is tried first when guessing)
    and implement :meth:`matches` and :meth:`fetch`. ``config`` is the
    ``sources.<name>`` section of the settings.
    """

    name: str = ""
    priority: int = 100

    def __init__(self, config: Dict[str, Any]) -> None:
        self.config = config
        self.progress: Callable[[str], None] = lambda message: None

    @classmethod
    @abstractmethod
    def matches(cls, uri: str) -> bool:
        """Return True if this source can handle ``uri``."""

    def cache_key(self, uri: str) -> str:
        """A stable identifier used to cache downloads and transcripts."""
        return f"{self.name}:{uri}"

    @abstractmethod
    def fetch(self, uri: str, dest_dir: Path) -> MediaFile:
        """Download or locate the media and return it as a local file."""

    def stream_info(self, uri: str) -> Optional[StreamInfo]:
        """Return a direct URL for streaming, or None if this source cannot stream.

        When a remote video is large, the pipeline asks ffmpeg to read only
        the audio track from this URL instead of downloading the video.
        """
        return None


def resolve_source(uri: str, settings: Any) -> Tuple[Source, str]:
    """Pick the source for ``uri``. An explicit ``name:`` prefix wins over guessing."""
    from .. import registry

    prefix, sep, rest = uri.partition(":")
    if sep and prefix in registry.sources.names() and not rest.startswith("//"):
        cls = registry.sources.get(prefix)
        return cls(settings.source(prefix)), rest

    candidates = []
    for name in registry.sources.names():
        cls = registry.sources.get(name)
        candidates.append((getattr(cls, "priority", 100), name, cls))
    for _, name, cls in sorted(candidates, key=lambda c: (c[0], c[1])):
        if cls.matches(uri):
            return cls(settings.source(name)), uri
    raise SourceError(
        f"No source can handle {uri!r}. Pass a Loom or Google Drive link, an http(s) URL "
        "or a path to a local file."
    )

"""Base class and shared helpers for transcribers."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..errors import MediaError
from ..media import AUDIO_EXTENSIONS, extract_audio, ffmpeg_available, split_audio
from ..models import MediaFile, Segment, Transcript
from ..retry import with_retries


class Transcriber(ABC):
    """Turns a :class:`MediaFile` into a :class:`Transcript`.

    ``settings`` is the full :class:`~reelscribe.config.Settings`; providers
    read their own section with ``settings.provider(name)``.
    """

    name: str = ""

    def __init__(self, settings: Any, model: Optional[str] = None,
                 provider_name: Optional[str] = None) -> None:
        if provider_name:
            self.name = provider_name  # an alias such as "groq" with type: openai
        self.settings = settings
        self.config: Dict[str, Any] = settings.provider(self.name)
        self.model = model or self.default_model()

    def default_model(self) -> str:
        return str(self.config.get("transcription_model") or self.config.get("model") or "default")

    @property
    def concurrency(self) -> int:
        return max(1, int(self.settings.get("concurrency", 4)))

    @abstractmethod
    def transcribe(self, media: MediaFile, workdir: Path, language: Optional[str] = None) -> Transcript:
        """Transcribe ``media``. ``workdir`` is a scratch folder for audio chunks."""

    # -- helpers for subclasses -----------------------------------------
    def audio_chunks(
        self,
        media: MediaFile,
        workdir: Path,
        chunk_seconds: Optional[int] = None,
        max_direct_bytes: Optional[int] = None,
    ) -> List[Tuple[Path, float]]:
        """Extract mono MP3 audio and split it into chunks.

        Without ffmpeg, an audio file that is already small enough is sent as is.
        """
        media_cfg = self.settings.get("media", {}) or {}
        chunk_seconds = int(chunk_seconds or media_cfg.get("chunk_seconds", 600))
        if not ffmpeg_available():
            small = max_direct_bytes is None or media.path.stat().st_size <= max_direct_bytes
            if media.path.suffix.lower() in AUDIO_EXTENSIONS | {".mp4"} and small:
                return [(media.path, 0.0)]
            raise MediaError(
                "ffmpeg is needed to extract and split the audio of this file. "
                "Install it (macOS: brew install ffmpeg) and try again."
            )
        audio = extract_audio(
            media.path, workdir,
            bitrate=str(media_cfg.get("audio_bitrate", "64k")),
            sample_rate=int(media_cfg.get("sample_rate", 16000)),
        )
        return split_audio(audio, workdir / "chunks", chunk_seconds)

    def map_chunks(
        self,
        chunks: List[Tuple[Path, float]],
        fn: Callable[[Path, float], List[Segment]],
    ) -> List[Segment]:
        """Run ``fn`` on each chunk in parallel (with retries) and merge in order."""

        def run(item: Tuple[Path, float]) -> List[Segment]:
            path, offset = item
            return with_retries(lambda: fn(path, offset), what=f"{self.name} transcription")

        if len(chunks) == 1:
            return run(chunks[0])
        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            results = list(pool.map(run, chunks))
        return [seg for part in results for seg in part]


_SENTENCE_END = re.compile(r"(?<=[.!?。！？])\s+")


def distribute_segments(text: str, start: float, end: float, max_chars: int = 220) -> List[Segment]:
    """Split plain text into sentence segments with time spread by character count.

    Used when a provider returns text without timestamps. The timings are
    approximate; transcripts built this way set ``approximate_timestamps``.
    """
    text = " ".join(text.split())
    if not text:
        return []
    pieces: List[str] = []
    for sentence in _SENTENCE_END.split(text):
        while len(sentence) > max_chars:
            cut = sentence.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            pieces.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            pieces.append(sentence)
    total = sum(len(p) for p in pieces) or 1
    span = max(0.0, end - start)
    segments: List[Segment] = []
    cursor = start
    for piece in pieces:
        length = span * len(piece) / total
        segments.append(Segment(start=round(cursor, 3), end=round(cursor + length, 3), text=piece))
        cursor += length
    return segments


def parse_timestamp(value: Any) -> float:
    """Parse seconds given as a number, 'SS', 'MM:SS', 'HH:MM:SS' or 'HH:MM:SS.mmm'."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().rstrip("s").replace(",", ".")
    if not text:
        return 0.0
    parts = text.split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return 0.0
    seconds = 0.0
    for num in nums:
        seconds = seconds * 60 + num
    return seconds

"""Offline transcription with faster-whisper. No API key, no upload."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from ..errors import MissingDependencyError
from ..models import MediaFile, Segment, Transcript
from .base import Transcriber


class LocalWhisperTranscriber(Transcriber):
    name = "whisper"

    def default_model(self) -> str:
        return str(self.config.get("model") or "small")

    def transcribe(self, media: MediaFile, workdir: Path, language: Optional[str] = None) -> Transcript:
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            raise MissingDependencyError("faster-whisper", "whisper")
        model: Any = WhisperModel(
            self.model,
            device=str(self.config.get("device", "auto")),
            compute_type=str(self.config.get("compute_type", "default")),
        )
        segments_iter, info = model.transcribe(str(media.path), language=language, vad_filter=True)
        segments = [
            Segment(start=float(s.start), end=float(s.end), text=s.text.strip())
            for s in segments_iter
        ]
        return Transcript(
            segments=segments,
            provider=self.name,
            model=self.model,
            source=media.source,
            title=media.title,
            language=language or getattr(info, "language", None),
        )

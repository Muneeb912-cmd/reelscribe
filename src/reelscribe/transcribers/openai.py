"""OpenAI speech-to-text (``gpt-transcribe`` by default, ``whisper-1`` also works).

Also works with any OpenAI-compatible transcription endpoint (Groq, a local
whisper server...) via ``providers.openai.base_url`` or an alias with
``type: openai``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Optional

from ..errors import MissingDependencyError, TranscriptionError
from ..media import probe_duration
from ..models import MediaFile, Segment, Transcript
from .base import Transcriber, distribute_segments

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
VERBOSE_MODELS = ("whisper",)  # models that return timestamped segments


def make_openai_client(config: dict) -> Any:
    try:
        import openai
    except ImportError:
        raise MissingDependencyError("openai", "openai")
    kwargs = {}
    for key in ("api_key", "base_url", "organization"):
        if config.get(key):
            kwargs[key] = config[key]
    return openai.OpenAI(**kwargs)


class OpenAITranscriber(Transcriber):
    name = "openai"

    def __init__(self, settings: Any, model: Optional[str] = None,
                 provider_name: Optional[str] = None) -> None:
        super().__init__(settings, model, provider_name)
        self._client = None

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = make_openai_client(self.config)
        return self._client

    def _verbose(self) -> bool:
        return any(tag in self.model for tag in VERBOSE_MODELS)

    def _transcribe_chunk(self, path: Path, offset: float, language: Optional[str]) -> List[Segment]:
        if path.stat().st_size > MAX_UPLOAD_BYTES:
            raise TranscriptionError(
                f"{path.name} is larger than OpenAI's 25 MB limit; lower media.chunk_seconds."
            )
        kwargs: dict = {"model": self.model}
        if language:
            kwargs["language"] = language
        if self.config.get("transcription_prompt"):
            kwargs["prompt"] = self.config["transcription_prompt"]
        kwargs["response_format"] = "verbose_json" if self._verbose() else "json"
        with open(path, "rb") as fh:
            result = self.client.audio.transcriptions.create(file=fh, **kwargs)

        segments = getattr(result, "segments", None)
        if segments:
            return [
                Segment(
                    start=offset + float(_get(s, "start", 0.0)),
                    end=offset + float(_get(s, "end", 0.0)),
                    text=str(_get(s, "text", "")).strip(),
                )
                for s in segments
            ]
        text = getattr(result, "text", None) or (result if isinstance(result, str) else "")
        duration = probe_duration(path) or 0.0
        return distribute_segments(text, offset, offset + duration)

    def transcribe(self, media: MediaFile, workdir: Path, language: Optional[str] = None) -> Transcript:
        chunks = self.audio_chunks(media, workdir, max_direct_bytes=MAX_UPLOAD_BYTES)
        segments = self.map_chunks(chunks, lambda p, o: self._transcribe_chunk(p, o, language))
        return Transcript(
            segments=segments,
            provider=self.name,
            model=self.model,
            source=media.source,
            title=media.title,
            language=language,
            approximate_timestamps=not self._verbose(),
            metadata={"chunks": len(chunks)},
        )


def _get(obj: Any, key: str, default: Any) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)

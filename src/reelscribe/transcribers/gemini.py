"""Gemini audio understanding as a transcriber, with timestamps and speakers."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, List, Optional

from ..errors import MissingDependencyError, TranscriptionError
from ..media import probe_duration
from ..models import MediaFile, Segment, Transcript
from .base import Transcriber, distribute_segments, parse_timestamp

GEMINI_MAX_UPLOAD = 2 * 1024 ** 3  # Files API per-file limit; larger videos use audio

PROMPT = """Transcribe this recording verbatim, in its original language.
Return a JSON array. Each item is one utterance:
  {{"start": "MM:SS", "end": "MM:SS", "speaker": "Speaker 1", "text": "..."}}
Rules:
- Times are measured from the start of this file.
- Label speakers consistently as "Speaker 1", "Speaker 2"... (use real names only if they are said aloud).
- Keep utterances short (one or two sentences).
- Do not summarize, translate, correct or skip anything. Mark unclear words as [inaudible].
{language}"""

SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "start": {"type": "STRING"},
            "end": {"type": "STRING"},
            "speaker": {"type": "STRING"},
            "text": {"type": "STRING"},
        },
        "required": ["start", "end", "text"],
    },
}


def make_gemini_client(config: dict) -> Any:
    try:
        from google import genai
    except ImportError:
        raise MissingDependencyError("google-genai", "gemini")
    kwargs = {}
    if config.get("api_key"):
        kwargs["api_key"] = config["api_key"]
    return genai.Client(**kwargs)


def wait_until_active(client: Any, uploaded: Any, timeout: float = 600.0) -> Any:
    """Video uploads are processed asynchronously; poll until ready."""
    deadline = time.time() + timeout
    while True:
        state = str(getattr(getattr(uploaded, "state", None), "name", getattr(uploaded, "state", "")))
        if "PROCESSING" not in state.upper():
            if "FAILED" in state.upper():
                raise TranscriptionError(f"Gemini could not process {uploaded.name}")
            return uploaded
        if time.time() > deadline:
            raise TranscriptionError("Timed out waiting for Gemini to process the upload")
        time.sleep(3)
        uploaded = client.files.get(name=uploaded.name)


class GeminiTranscriber(Transcriber):
    name = "gemini"

    def __init__(self, settings: Any, model: Optional[str] = None,
                 provider_name: Optional[str] = None) -> None:
        super().__init__(settings, model, provider_name)
        self._client = None

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = make_gemini_client(self.config)
        return self._client

    def _transcribe_file(self, path: Path, offset: float, language: Optional[str]) -> List[Segment]:
        from google.genai import types

        uploaded = wait_until_active(self.client, self.client.files.upload(file=str(path)))
        try:
            lang = f"- The spoken language is {language}." if language else ""
            response = self.client.models.generate_content(
                model=self.model,
                contents=[uploaded, PROMPT.format(language=lang)],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=SCHEMA,
                    temperature=0.0,
                ),
            )
        finally:
            try:
                self.client.files.delete(name=uploaded.name)
            except Exception:
                pass
        return self._parse(response.text or "", path, offset)

    def _parse(self, raw: str, path: Path, offset: float) -> List[Segment]:
        try:
            items = json.loads(raw)
        except json.JSONDecodeError:
            duration = probe_duration(path) or 0.0
            return distribute_segments(raw, offset, offset + duration)
        segments = []
        for item in items if isinstance(items, list) else []:
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            start = parse_timestamp(item.get("start", 0))
            end = parse_timestamp(item.get("end", start))
            segments.append(Segment(
                start=offset + start,
                end=offset + max(start, end),
                text=text,
                speaker=(item.get("speaker") or None),
            ))
        return segments

    def transcribe(self, media: MediaFile, workdir: Path, language: Optional[str] = None) -> Transcript:
        too_big = media.path.stat().st_size > GEMINI_MAX_UPLOAD
        if self.config.get("upload_video") and not too_big:
            chunks = [(media.path, 0.0)]
        else:
            chunks = self.audio_chunks(
                media, workdir, chunk_seconds=int(self.config.get("chunk_seconds", 1800))
            )
        segments = self.map_chunks(chunks, lambda p, o: self._transcribe_file(p, o, language))
        return Transcript(
            segments=segments,
            provider=self.name,
            model=self.model,
            source=media.source,
            title=media.title,
            language=language,
            metadata={"chunks": len(chunks)},
        )

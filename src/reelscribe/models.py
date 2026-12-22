"""Plain data types passed between pipeline stages."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class MediaFile:
    """A video or audio file that has been fetched to local disk."""

    path: Path
    source: str
    title: Optional[str] = None
    mime_type: Optional[str] = None
    duration: Optional[float] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Segment:
    """A span of speech. Times are in seconds from the start of the media."""

    start: float
    end: float
    text: str
    speaker: Optional[str] = None


def format_timestamp(seconds: float, sep: str = ",", always_hours: bool = True) -> str:
    """Format seconds as HH:MM:SS,mmm (SRT) or HH:MM:SS.mmm (VTT)."""
    seconds = max(0.0, seconds)
    total_ms = int(round(seconds * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    if always_hours or hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{ms:03d}"
    return f"{minutes:02d}:{secs:02d}{sep}{ms:03d}"


def short_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS, or H:MM:SS past the first hour."""
    seconds = int(max(0.0, seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


@dataclass
class Transcript:
    """The result of transcribing one media file."""

    segments: List[Segment]
    provider: str
    model: str
    source: str = ""
    title: Optional[str] = None
    language: Optional[str] = None
    approximate_timestamps: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def text(self) -> str:
        """The full transcript as plain text, one paragraph per speaker turn."""
        paragraphs: List[str] = []
        current_speaker: Optional[str] = None
        buffer: List[str] = []

        def flush() -> None:
            if buffer:
                body = " ".join(buffer).strip()
                paragraphs.append(f"{current_speaker}: {body}" if current_speaker else body)
                buffer.clear()

        for seg in self.segments:
            text = seg.text.strip()
            if not text:
                continue
            if seg.speaker != current_speaker:
                flush()
                current_speaker = seg.speaker
            buffer.append(text)
        flush()
        if any(seg.speaker for seg in self.segments):
            return "\n\n".join(paragraphs) + "\n"
        # Without speakers, wrap into readable paragraphs of ~8 segments.
        lines = [s.text.strip() for s in self.segments if s.text.strip()]
        chunks = [" ".join(lines[i : i + 8]) for i in range(0, len(lines), 8)]
        return "\n\n".join(chunks) + ("\n" if chunks else "")

    @property
    def duration(self) -> float:
        return max((s.end for s in self.segments), default=0.0)

    def timestamped_text(self) -> str:
        """One line per segment, prefixed by [MM:SS] and the speaker when known."""
        out = []
        for seg in self.segments:
            text = seg.text.strip()
            if not text:
                continue
            speaker = f"{seg.speaker}: " if seg.speaker else ""
            out.append(f"[{short_timestamp(seg.start)}] {speaker}{text}")
        return "\n".join(out) + ("\n" if out else "")

    def to_srt(self) -> str:
        blocks = []
        index = 1
        for seg in self.segments:
            text = seg.text.strip()
            if not text:
                continue
            speaker = f"{seg.speaker}: " if seg.speaker else ""
            blocks.append(
                f"{index}\n{format_timestamp(seg.start)} --> {format_timestamp(seg.end)}\n"
                f"{speaker}{text}\n"
            )
            index += 1
        return "\n".join(blocks)

    def to_vtt(self) -> str:
        lines = ["WEBVTT", ""]
        for seg in self.segments:
            text = seg.text.strip()
            if not text:
                continue
            speaker = f"<v {seg.speaker}>" if seg.speaker else ""
            lines.append(
                f"{format_timestamp(seg.start, '.')} --> {format_timestamp(seg.end, '.')}"
            )
            lines.append(f"{speaker}{text}")
            lines.append("")
        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["duration"] = self.duration
        return data

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n"

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Transcript:
        segments = [Segment(**s) for s in data.get("segments", [])]
        return cls(
            segments=segments,
            provider=data.get("provider", "unknown"),
            model=data.get("model", "unknown"),
            source=data.get("source", ""),
            title=data.get("title"),
            language=data.get("language"),
            approximate_timestamps=bool(data.get("approximate_timestamps", False)),
            metadata=dict(data.get("metadata") or {}),
        )

    @classmethod
    def from_text(cls, text: str, source: str = "", title: Optional[str] = None) -> Transcript:
        """Wrap an existing plain-text transcript (no timestamps)."""
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        segments = [Segment(start=0.0, end=0.0, text=p) for p in paragraphs]
        return cls(segments=segments, provider="text", model="none", source=source, title=title,
                   approximate_timestamps=True)


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    usage: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ReviewResult:
    kind: str  # "general" or "template"
    provider: str
    model: str
    text: str
    template: Optional[str] = None
    path: Optional[Path] = None
    usage: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RunResult:
    source: str
    out_dir: Path
    transcript: Transcript
    media: Optional[MediaFile] = None
    files: Dict[str, List[Path]] = field(default_factory=dict)
    reviews: List[ReviewResult] = field(default_factory=list)
    errors: Dict[str, str] = field(default_factory=dict)

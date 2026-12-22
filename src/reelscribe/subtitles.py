"""Read SRT and WebVTT files back into a Transcript (for `reelscribe review`)."""

from __future__ import annotations

import re
from typing import List, Optional

from .models import Segment, Transcript
from .transcribers.base import parse_timestamp

_CUE = re.compile(
    r"(\d{1,2}:)?\d{1,2}:\d{2}[.,]\d{1,3}\s*-->\s*(\d{1,2}:)?\d{1,2}:\d{2}[.,]\d{1,3}"
)
_VOICE = re.compile(r"^<v\s+([^>]+)>")


def parse_subtitles(text: str, source: str = "", title: Optional[str] = None) -> Transcript:
    segments: List[Segment] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip())
    for block in blocks:
        lines = [line for line in block.split("\n") if line.strip()]
        for i, line in enumerate(lines):
            if _CUE.search(line):
                start_raw, end_raw = [p.strip().split(" ")[0] for p in line.split("-->")]
                body = " ".join(lines[i + 1:]).strip()
                speaker = None
                match = _VOICE.match(body)
                if match:
                    speaker = match.group(1).strip()
                    body = body[match.end():]
                body = re.sub(r"<[^>]+>", "", body).strip()
                if ":" in body[:40] and speaker is None:
                    head, _, rest = body.partition(":")
                    if 0 < len(head) <= 30 and rest.strip():
                        speaker, body = head.strip(), rest.strip()
                if body:
                    segments.append(Segment(parse_timestamp(start_raw), parse_timestamp(end_raw),
                                            body, speaker))
                break
    return Transcript(segments=segments, provider="subtitles", model="none", source=source,
                      title=title)

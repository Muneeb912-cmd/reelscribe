"""Transcript files: plain text, timestamped text, SRT, VTT and JSON."""

from __future__ import annotations

from pathlib import Path
from typing import List

from .base import Output, OutputContext


class _TextOutput(Output):
    filename = ""

    def render(self, ctx: OutputContext) -> str:
        raise NotImplementedError

    def write(self, ctx: OutputContext) -> List[Path]:
        path = ctx.out_dir / self.filename
        path.write_text(self.render(ctx), encoding="utf-8")
        return [path]


class TranscriptTextOutput(_TextOutput):
    """The full transcript as plain text."""

    name = "transcript"
    filename = "transcript.txt"

    def render(self, ctx: OutputContext) -> str:
        return ctx.transcript.text


class TimestampedTextOutput(_TextOutput):
    name = "timestamps"
    filename = "transcript.timestamps.txt"

    def render(self, ctx: OutputContext) -> str:
        return ctx.transcript.timestamped_text()


class SrtOutput(_TextOutput):
    name = "srt"
    filename = "transcript.srt"

    def render(self, ctx: OutputContext) -> str:
        return ctx.transcript.to_srt()


class VttOutput(_TextOutput):
    name = "vtt"
    filename = "transcript.vtt"

    def render(self, ctx: OutputContext) -> str:
        return ctx.transcript.to_vtt()


class JsonOutput(_TextOutput):
    name = "json"
    filename = "transcript.json"

    def render(self, ctx: OutputContext) -> str:
        return ctx.transcript.to_json()

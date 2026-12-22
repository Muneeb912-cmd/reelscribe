"""Review engine: general reviews and template-driven reviews.

Long transcripts are condensed first (map-reduce): the transcript is split
into chunks, each chunk is turned into detailed notes in parallel, and the
final review is written from the notes. This keeps any transcript length
within the model's context window.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from importlib import resources
from typing import Any, Dict, List, Optional

from .models import LLMResponse, Transcript
from .templates import Template


def load_prompt(name: str) -> str:
    return (resources.files("reelscribe") / "prompts" / f"{name}.md").read_text(encoding="utf-8")


def render(prompt: str, **values: Any) -> str:
    """Replace ``{key}`` for the given keys only, leaving other braces alone.

    One pass over the prompt: text inserted for one key (a user template, a
    transcript) is never scanned for other keys.
    """
    if not values:
        return prompt
    pattern = re.compile(r"(?<!\{)\{(" + "|".join(map(re.escape, values)) + r")\}(?!\})")
    return pattern.sub(lambda m: "" if values[m.group(1)] is None else str(values[m.group(1)]),
                       prompt)


def split_text(text: str, chunk_chars: int) -> List[str]:
    """Split on line boundaries into pieces of at most ~chunk_chars characters."""
    chunks: List[str] = []
    current: List[str] = []
    size = 0
    for line in text.splitlines(keepends=True):
        if size + len(line) > chunk_chars and current:
            chunks.append("".join(current))
            current, size = [], 0
        while len(line) > chunk_chars:
            chunks.append(line[:chunk_chars])
            line = line[chunk_chars:]
        current.append(line)
        size += len(line)
    if current:
        chunks.append("".join(current))
    return chunks


class Reviewer:
    """Writes reviews of a transcript with one LLM."""

    def __init__(self, llm: Any, config: Optional[Dict[str, Any]] = None, concurrency: int = 4) -> None:
        cfg = config or {}
        self.llm = llm
        self.max_input_chars = int(cfg.get("max_input_chars", 400_000))
        self.chunk_chars = int(cfg.get("chunk_chars", 120_000))
        self.max_tokens = int(cfg.get("max_output_tokens", 8000))
        temp = cfg.get("temperature")
        self.temperature: Optional[float] = None if temp in (None, "") else float(temp)
        self.language = cfg.get("language")
        self.extra_instructions = str(cfg.get("extra_instructions") or "").strip()
        self.concurrency = max(1, concurrency)
        self.system = load_prompt("system")
        self._material: Optional[str] = None
        self._material_for: Optional[int] = None
        self.condense_usage: List[Dict[str, Any]] = []

    # -- material ------------------------------------------------------
    def material(self, transcript: Transcript) -> str:
        """The transcript text, or condensed notes if it is too long. Computed once."""
        if self._material is not None and self._material_for == id(transcript):
            return self._material
        if transcript.approximate_timestamps and all(s.end == 0 for s in transcript.segments):
            text = transcript.text
        else:
            text = transcript.timestamped_text()
        if len(text) > self.max_input_chars:
            text = self._condense(text)
        self._material, self._material_for = text, id(transcript)
        return text

    def _condense(self, text: str) -> str:
        parts = split_text(text, self.chunk_chars)
        prompt = load_prompt("condense")

        def notes(index: int) -> LLMResponse:
            return self.llm.complete(
                self.system,
                render(prompt, part=index + 1, total=len(parts), transcript=parts[index]),
                max_tokens=self.max_tokens,
                temperature=self.temperature,
            )

        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            results = list(pool.map(notes, range(len(parts))))
        self.condense_usage = [r.usage for r in results]
        header = (
            "(The recording was long, so the transcript below has been condensed into "
            "detailed notes, part by part.)\n\n"
        )
        return header + "\n\n".join(
            f"## Part {i + 1} of {len(parts)}\n{r.text.strip()}" for i, r in enumerate(results)
        )

    def _common(self, transcript: Transcript) -> Dict[str, Any]:
        language = self.language or transcript.language
        note = f"Write the review in {language}." if self.language else (
            "Write the review in the same language as the transcript." if not language
            else f"The recording is in {language}; write the review in that language."
        )
        extra = f"Additional instructions:\n{self.extra_instructions}\n" if self.extra_instructions else ""
        return {
            "title": transcript.title or "Untitled recording",
            "source": transcript.source or "unknown",
            "language_note": note,
            "extra_instructions": extra,
            "transcript": self.material(transcript),
        }

    # -- reviews -------------------------------------------------------
    def general(self, transcript: Transcript) -> LLMResponse:
        prompt = render(load_prompt("general_review"), **self._common(transcript))
        return self.llm.complete(self.system, prompt, max_tokens=self.max_tokens,
                                 temperature=self.temperature)

    def templated(self, transcript: Transcript, template: Template) -> LLMResponse:
        instructions = (
            f"\nInstructions that come with this template:\n{template.instructions}\n"
            if template.instructions else ""
        )
        prompt = render(
            load_prompt("template_review"),
            template_name=template.name,
            template=template.body,
            template_instructions=instructions,
            **self._common(transcript),
        )
        return self.llm.complete(self.system, prompt, max_tokens=self.max_tokens,
                                 temperature=self.temperature)

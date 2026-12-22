"""Base class for outputs."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List

from ..models import ReviewResult, Transcript
from ..templates import Template


@dataclass
class OutputContext:
    transcript: Transcript
    out_dir: Path
    settings: Any
    llms: List[Any] = field(default_factory=list)
    templates: List[Template] = field(default_factory=list)
    reviews: List[ReviewResult] = field(default_factory=list)
    progress: Callable[[str], None] = lambda message: None
    _reviewers: Dict[str, Any] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def reviewer(self, llm: Any) -> Any:
        """One shared Reviewer per LLM, so condensed notes are computed once."""
        from ..review import Reviewer

        with self._lock:
            if llm.label not in self._reviewers:
                self._reviewers[llm.label] = Reviewer(
                    llm, self.settings.get("review", {}), int(self.settings.get("concurrency", 4))
                )
            return self._reviewers[llm.label]

    def add_review(self, review: ReviewResult) -> None:
        with self._lock:
            self.reviews.append(review)


class Output(ABC):
    """Writes files for one output kind. ``needs_llm`` outputs are skipped without an LLM."""

    name: str = ""
    needs_llm: bool = False
    needs_template: bool = False

    @abstractmethod
    def write(self, ctx: OutputContext) -> List[Path]:
        """Write the output into ``ctx.out_dir`` and return the paths written."""

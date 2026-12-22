"""Base class for LLM providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from ..models import LLMResponse
from ..retry import with_retries


class LLM(ABC):
    """A text-in, text-out chat model.

    Subclasses implement :meth:`_complete`. ``name`` is the provider name the
    user typed (which may be an alias such as ``openrouter``), ``config`` is
    its ``providers.<name>`` section.
    """

    provider_type: str = ""

    def __init__(self, name: str, config: Dict[str, Any], model: Optional[str] = None) -> None:
        self.name = name
        self.config = config
        self.model = model or str(config.get("model") or self.default_model())

    def default_model(self) -> str:
        raise NotImplementedError

    @property
    def label(self) -> str:
        return f"{self.name}:{self.model}"

    def complete(self, system: str, prompt: str, *, max_tokens: int = 8000,
                 temperature: Optional[float] = None) -> LLMResponse:
        """Run one completion with retries. ``temperature`` None means the provider default."""
        return with_retries(
            lambda: self._complete(system, prompt, max_tokens=max_tokens, temperature=temperature),
            what=f"{self.label} completion",
        )

    @abstractmethod
    def _complete(self, system: str, prompt: str, *, max_tokens: int,
                  temperature: Optional[float]) -> LLMResponse:
        """Make one request. Raise on failure; retries are handled by :meth:`complete`."""

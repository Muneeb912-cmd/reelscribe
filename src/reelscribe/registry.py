"""Plugin registries.

Every extension point (sources, transcribers, LLM providers, outputs) is a
:class:`Registry`. Built-in plugins are listed by dotted path and imported only
when first used, so a missing optional SDK never breaks unrelated features.

Third-party packages add plugins in one of two ways:

* call ``registry.register("name", MyClass)`` at import time, or
* declare an entry point in their ``pyproject.toml``::

      [project.entry-points."reelscribe.llms"]
      mistral = "my_pkg.mistral:MistralLLM"
"""

from __future__ import annotations

import importlib
from importlib import metadata
from typing import Any, Callable, Dict, Generic, List, Optional, TypeVar

from .errors import PluginNotFoundError

T = TypeVar("T")


def _import_path(path: str) -> Any:
    module_name, _, attr = path.partition(":")
    module = importlib.import_module(module_name)
    return getattr(module, attr)


def _entry_points(group: str) -> List[Any]:
    try:
        eps = metadata.entry_points()
    except Exception:  # pragma: no cover - broken environments
        return []
    if hasattr(eps, "select"):
        return list(eps.select(group=group))
    return list(eps.get(group, []))  # Python 3.9


class Registry(Generic[T]):
    def __init__(self, kind: str, group: str, builtins: Optional[Dict[str, str]] = None) -> None:
        self.kind = kind
        self.group = group
        self._builtins: Dict[str, str] = dict(builtins or {})
        self._items: Dict[str, T] = {}
        self._entry_points_loaded = False

    def register(self, name: str, obj: Optional[T] = None) -> Any:
        """Register ``obj`` under ``name``. Usable as a decorator when ``obj`` is omitted."""
        if obj is not None:
            self._items[name] = obj
            return obj

        def decorator(target: T) -> T:
            self._items[name] = target
            return target

        return decorator

    def unregister(self, name: str) -> None:
        self._items.pop(name, None)

    def _load_entry_points(self) -> None:
        if self._entry_points_loaded:
            return
        self._entry_points_loaded = True
        for ep in _entry_points(self.group):
            if ep.name not in self._items and ep.name not in self._builtins:
                self._builtins[ep.name] = ep.value

    def get(self, name: str) -> T:
        if name in self._items:
            return self._items[name]
        self._load_entry_points()
        if name in self._builtins:
            obj = _import_path(self._builtins[name])
            self._items[name] = obj
            return obj
        available = ", ".join(self.names()) or "none"
        raise PluginNotFoundError(f"Unknown {self.kind} '{name}'. Available: {available}")

    def names(self) -> List[str]:
        self._load_entry_points()
        return sorted(set(self._items) | set(self._builtins))

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name in self.names()

    def each(self, fn: Callable[[str, T], None]) -> None:
        for name in self.names():
            fn(name, self.get(name))


sources: Registry[Any] = Registry(
    "source",
    "reelscribe.sources",
    {
        "loom": "reelscribe.sources.loom:LoomSource",
        "gdrive": "reelscribe.sources.gdrive:GoogleDriveSource",
        "local": "reelscribe.sources.local:LocalSource",
        "http": "reelscribe.sources.http:HttpSource",
    },
)

transcribers: Registry[Any] = Registry(
    "transcriber",
    "reelscribe.transcribers",
    {
        "openai": "reelscribe.transcribers.openai:OpenAITranscriber",
        "gemini": "reelscribe.transcribers.gemini:GeminiTranscriber",
        "whisper": "reelscribe.transcribers.whisper_local:LocalWhisperTranscriber",
    },
)

llms: Registry[Any] = Registry(
    "LLM provider",
    "reelscribe.llms",
    {
        "anthropic": "reelscribe.llm.anthropic:AnthropicLLM",
        "openai": "reelscribe.llm.openai:OpenAILLM",
        "gemini": "reelscribe.llm.gemini:GeminiLLM",
    },
)

outputs: Registry[Any] = Registry(
    "output",
    "reelscribe.outputs",
    {
        "transcript": "reelscribe.outputs.transcript:TranscriptTextOutput",
        "timestamps": "reelscribe.outputs.transcript:TimestampedTextOutput",
        "srt": "reelscribe.outputs.transcript:SrtOutput",
        "vtt": "reelscribe.outputs.transcript:VttOutput",
        "json": "reelscribe.outputs.transcript:JsonOutput",
        "review": "reelscribe.outputs.review:GeneralReviewOutput",
        "template-review": "reelscribe.outputs.review:TemplateReviewOutput",
    },
)

"""Build providers from ``name`` or ``name:model`` specs.

A name is looked up in the registry first. If it is not a registered plugin,
``providers.<name>.type`` in the config names the plugin to use, which is
how aliases such as an OpenRouter or Ollama endpoint work.
"""

from __future__ import annotations

from typing import Any, List, Optional

from . import registry
from .config import Settings, parse_provider_spec
from .errors import ConfigError, PluginNotFoundError


def _plugin_type(name: str, settings: Settings, reg: registry.Registry) -> str:
    cfg = settings.provider(name)
    if cfg.get("type"):
        return str(cfg["type"])
    if name in reg:
        return name
    raise ConfigError(
        f"Unknown provider '{name}'. Use one of {', '.join(reg.names())}, or add "
        f"providers.{name} with a 'type' in your config."
    )


def build_llm(spec: str, settings: Settings) -> Any:
    name, model = parse_provider_spec(spec)
    plugin = _plugin_type(name, settings, registry.llms)
    try:
        cls = registry.llms.get(plugin)
    except PluginNotFoundError as exc:
        raise ConfigError(str(exc))
    return cls(name, settings.provider(name), model)


def build_llms(specs: Optional[List[str]], settings: Settings) -> List[Any]:
    specs = specs if specs is not None else list(settings.get("llms", []) or [])
    return [build_llm(s, settings) for s in specs]


def build_transcriber(spec: Optional[str], settings: Settings) -> Any:
    spec = spec or str(settings.get("transcriber", "openai"))
    name, model = parse_provider_spec(spec)
    plugin = _plugin_type(name, settings, registry.transcribers)
    try:
        cls = registry.transcribers.get(plugin)
    except PluginNotFoundError as exc:
        raise ConfigError(str(exc))
    if plugin != name:
        return cls(settings, model, provider_name=name)
    return cls(settings, model)

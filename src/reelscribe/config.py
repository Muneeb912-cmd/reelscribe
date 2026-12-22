"""Settings: defaults, config files, environment variables and overrides.

Precedence, lowest to highest:

1. built-in defaults (``DEFAULTS`` below)
2. the first config file found: ``--config``, ``$REELSCRIBE_CONFIG``,
   ``./reelscribe.yaml``, ``./reelscribe.yml``, ``~/.config/reelscribe/config.yaml``
3. environment variables (API keys, ``REELSCRIBE_*``)
4. explicit overrides passed in code or on the command line

String values in a config file may reference environment variables as
``${NAME}`` or ``${NAME:-fallback}``.
"""

from __future__ import annotations

import copy
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import yaml

from .errors import ConfigError

DEFAULTS: Dict[str, Any] = {
    "output_dir": "./reelscribe-output",
    "cache_dir": "~/.cache/reelscribe",
    "cache": True,
    "transcriber": "openai",
    "language": None,
    "llms": ["anthropic"],
    "outputs": ["transcript", "srt", "json", "review"],
    "templates": [],
    "template_dirs": [],
    "concurrency": 4,
    "review": {
        # Transcripts longer than this are condensed chunk by chunk first (map-reduce).
        "max_input_chars": 400_000,
        "chunk_chars": 120_000,
        "max_output_tokens": 8000,
        # Sent only when set: Claude (API 2026-10-21) and many reasoning models reject it.
        "temperature": None,
        "language": None,  # write reviews in this language; default: transcript language
        "extra_instructions": "",
    },
    "media": {
        "chunk_seconds": 600,
        "audio_bitrate": "64k",
        "sample_rate": 16000,
        # auto: download remote videos up to stream_threshold_mb, and for larger
        #       (or unknown-size) ones let ffmpeg read only the audio track.
        # always: always download the full video. never: always stream audio.
        "download": "auto",
        "stream_threshold_mb": 500,
        # Delete downloaded videos after transcription (the audio and
        # transcript stay cached). Saves disk space with very large files.
        "keep_downloads": False,
    },
    "providers": {
        "anthropic": {
            "model": "claude-sonnet-5-6",
            "api_key": None,
            "base_url": None,
        },
        "openai": {
            "model": "gpt-6.2-sol",
            "transcription_model": "gpt-transcribe",
            "transcription_prompt": None,
            "api_key": None,
            "base_url": None,
            "organization": None,
        },
        "gemini": {
            "model": "gemini-3.8-flash",
            "transcription_model": "gemini-3.8-flash",
            "chunk_seconds": 1800,
            "upload_video": False,
            "api_key": None,
        },
        "whisper": {
            "model": "small",
            "device": "auto",
            "compute_type": "default",
        },
    },
    "sources": {
        "loom": {"cookie": None},
        "gdrive": {
            "auth": "auto",  # auto | public | api_key | service_account | oauth
            "api_key": None,
            "service_account_file": None,
            "oauth_token_file": "~/.config/reelscribe/gdrive-token.json",
        },
        "http": {"headers": {}},
    },
}

ENV_KEYS = {
    ("providers", "anthropic", "api_key"): ["ANTHROPIC_API_KEY"],
    ("providers", "anthropic", "base_url"): ["ANTHROPIC_BASE_URL"],
    ("providers", "openai", "api_key"): ["OPENAI_API_KEY"],
    ("providers", "openai", "base_url"): ["OPENAI_BASE_URL"],
    ("providers", "gemini", "api_key"): ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
    ("sources", "loom", "cookie"): ["LOOM_COOKIE"],
    ("sources", "gdrive", "api_key"): ["GOOGLE_DRIVE_API_KEY"],
    ("sources", "gdrive", "service_account_file"): ["GOOGLE_APPLICATION_CREDENTIALS"],
    ("output_dir",): ["REELSCRIBE_OUTPUT_DIR"],
    ("cache_dir",): ["REELSCRIBE_CACHE_DIR"],
    ("transcriber",): ["REELSCRIBE_TRANSCRIBER"],
}

_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _interpolate(value: Any) -> Any:
    if isinstance(value, str):
        def repl(match: re.Match) -> str:
            return os.environ.get(match.group(1), match.group(2) or "")

        return _ENV_REF.sub(repl, value)
    if isinstance(value, dict):
        return {k: _interpolate(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_interpolate(v) for v in value]
    return value


def config_search_paths() -> List[Path]:
    paths = []
    env_path = os.environ.get("REELSCRIBE_CONFIG")
    if env_path:
        paths.append(Path(env_path).expanduser())
    paths += [
        Path("reelscribe.yaml"),
        Path("reelscribe.yml"),
        Path("~/.config/reelscribe/config.yaml").expanduser(),
    ]
    return paths


def _set_path(data: Dict[str, Any], keys: Iterable[str], value: Any) -> None:
    keys = list(keys)
    node = data
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = value


def _get_path(data: Dict[str, Any], keys: Iterable[str]) -> Any:
    node: Any = data
    for key in keys:
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


class Settings:
    """Resolved configuration. Behaves like a read-only nested dict."""

    def __init__(self, data: Optional[Dict[str, Any]] = None, path: Optional[Path] = None) -> None:
        self.data: Dict[str, Any] = deep_merge(DEFAULTS, data or {})
        self.path = path

    # -- loading ---------------------------------------------------------
    @classmethod
    def load(
        cls,
        path: Optional[os.PathLike] = None,
        overrides: Optional[Dict[str, Any]] = None,
        use_env: bool = True,
    ) -> Settings:
        file_data: Dict[str, Any] = {}
        found: Optional[Path] = None
        if path is not None:
            found = Path(path).expanduser()
            if not found.exists():
                raise ConfigError(f"Config file not found: {found}")
        else:
            found = next((p for p in config_search_paths() if p.exists()), None)
        if found is not None:
            try:
                loaded = yaml.safe_load(found.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError as exc:
                raise ConfigError(f"Invalid YAML in {found}: {exc}")
            if not isinstance(loaded, dict):
                raise ConfigError(f"{found} must contain a mapping at the top level")
            file_data = _interpolate(loaded)

        data = deep_merge(DEFAULTS, file_data)
        if use_env:
            for keys, env_names in ENV_KEYS.items():
                if _get_path(file_data, keys) not in (None, ""):
                    continue  # explicit config wins over ambient env
                for env_name in env_names:
                    if os.environ.get(env_name):
                        _set_path(data, keys, os.environ[env_name])
                        break
        if overrides:
            data = deep_merge(data, {k: v for k, v in overrides.items() if v is not None})
        return cls(data, found)

    # -- access ----------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        value = _get_path(self.data, key.split("."))
        return default if value is None else value

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def provider(self, name: str) -> Dict[str, Any]:
        """Config for an LLM/transcription provider. Unknown names get an empty dict."""
        return dict(self.data.get("providers", {}).get(name) or {})

    def source(self, name: str) -> Dict[str, Any]:
        return dict(self.data.get("sources", {}).get(name) or {})

    @property
    def cache_dir(self) -> Path:
        return Path(str(self.get("cache_dir"))).expanduser()

    @property
    def output_dir(self) -> Path:
        return Path(str(self.get("output_dir"))).expanduser()

    def redacted(self) -> Dict[str, Any]:
        """A copy with secrets removed, safe to write next to outputs."""

        def scrub(node: Any) -> Any:
            if isinstance(node, dict):
                return {
                    k: ("***" if v and any(s in k for s in ("key", "cookie", "token", "secret"))
                        and not k.endswith("_file") else scrub(v))
                    for k, v in node.items()
                }
            if isinstance(node, list):
                return [scrub(v) for v in node]
            return node

        return scrub(self.data)


def parse_provider_spec(spec: str) -> tuple[str, Optional[str]]:
    """Split ``"openai:gpt-6.2-sol"`` into ``("openai", "gpt-6.2-sol")``."""
    name, sep, model = spec.partition(":")
    name = name.strip()
    if not name:
        raise ConfigError(f"Invalid provider spec: {spec!r}")
    return name, (model.strip() or None) if sep else None


EXAMPLE_CONFIG = """\
# reelscribe configuration. Every key is optional; see DEFAULTS in
# reelscribe/config.py for the full list. ${ENV_VAR} references are expanded.

output_dir: ./reelscribe-output
transcriber: openai          # openai | gemini | whisper | <plugin>
language: null               # e.g. en; null lets the model detect it
llms: [anthropic]            # one or more of: anthropic, openai, gemini, <alias>
outputs: [transcript, srt, json, review]
templates: []                # e.g. [meeting-notes, ./my-template.md]
template_dirs: []            # extra folders searched for templates by name
concurrency: 4

review:
  max_output_tokens: 8000
  # temperature: 0.2         # optional; not sent to Claude, which no longer accepts it
  extra_instructions: ""

providers:
  anthropic:
    model: claude-sonnet-5-6
    api_key: ${ANTHROPIC_API_KEY}
  openai:
    model: gpt-6.2-sol
    transcription_model: gpt-transcribe
    api_key: ${OPENAI_API_KEY}
  gemini:
    model: gemini-3.8-flash
    transcription_model: gemini-3.8-flash
    api_key: ${GEMINI_API_KEY}

  # Any OpenAI-compatible endpoint (OpenRouter, Groq, Ollama, Azure, vLLM...)
  # can be added as an alias and used with --llm local-llama:
  # local-llama:
  #   type: openai
  #   base_url: http://localhost:11434/v1
  #   api_key: ollama
  #   model: llama3.3

media:
  download: auto             # auto | always | never (never = stream audio only)
  stream_threshold_mb: 500   # remote videos bigger than this are streamed, not downloaded
  keep_downloads: false      # delete downloaded videos once transcribed
  chunk_seconds: 600         # audio is split into chunks this long for transcription

sources:
  gdrive:
    auth: auto               # auto | public | api_key | service_account | oauth
  loom:
    cookie: ${LOOM_COOKIE}   # only needed for private Loom videos
"""

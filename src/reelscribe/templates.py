"""Review templates.

A template is a Markdown file. The body is the structure the review must
follow; optional YAML front matter adds a name, description and extra
instructions::

    ---
    name: sales-call
    description: Discovery call recap for the CRM
    instructions: |
      Quote the customer's exact words for pain points.
      Leave a section as "Not discussed" if the call did not cover it.
    ---
    # Sales call: {{customer}}
    ## Pain points
    ## Budget and timeline
    ## Next steps

``{{placeholders}}`` are filled in by the model from the transcript.
Templates are found by path, or by name in ``template_dirs``,
``~/.config/reelscribe/templates`` and the built-in set.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import yaml

from .errors import ConfigError

USER_TEMPLATE_DIR = Path("~/.config/reelscribe/templates").expanduser()
TEMPLATE_SUFFIXES = (".md", ".markdown", ".txt")


@dataclass
class Template:
    name: str
    body: str
    description: str = ""
    instructions: str = ""
    path: Optional[str] = None
    builtin: bool = False
    meta: Dict[str, Any] = field(default_factory=dict)


def parse_template(text: str, name: str, path: Optional[str] = None, builtin: bool = False) -> Template:
    meta: Dict[str, Any] = {}
    body = text
    if text.startswith("---"):
        lines = text.splitlines(keepends=True)
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                try:
                    meta = yaml.safe_load("".join(lines[1:i])) or {}
                except yaml.YAMLError as exc:
                    raise ConfigError(f"Invalid front matter in template {name}: {exc}")
                if not isinstance(meta, dict):
                    raise ConfigError(f"Front matter in template {name} must be a mapping")
                body = "".join(lines[i + 1:])
                break
    body = body.strip()
    if not body:
        raise ConfigError(f"Template {name} has no body")
    return Template(
        name=str(meta.get("name") or name),
        body=body,
        description=str(meta.get("description") or ""),
        instructions=str(meta.get("instructions") or "").strip(),
        path=path,
        builtin=builtin,
        meta=meta,
    )


def _builtin_files() -> Dict[str, Any]:
    root = resources.files("reelscribe") / "templates"
    return {
        entry.name.rsplit(".", 1)[0]: entry
        for entry in root.iterdir()
        if entry.name.endswith(TEMPLATE_SUFFIXES)
    }


def _search_dirs(extra: Iterable[str] = ()) -> List[Path]:
    dirs = [Path(d).expanduser() for d in extra]
    dirs.append(USER_TEMPLATE_DIR)
    return dirs


def load_template(name_or_path: str, template_dirs: Iterable[str] = ()) -> Template:
    candidate = Path(name_or_path).expanduser()
    if candidate.is_file():
        return parse_template(candidate.read_text(encoding="utf-8"), candidate.stem, str(candidate))
    for directory in _search_dirs(template_dirs):
        for suffix in ("",) + TEMPLATE_SUFFIXES:
            path = directory / f"{name_or_path}{suffix}"
            if path.is_file():
                return parse_template(path.read_text(encoding="utf-8"), path.stem, str(path))
    builtins = _builtin_files()
    if name_or_path in builtins:
        return parse_template(builtins[name_or_path].read_text(encoding="utf-8"), name_or_path,
                              builtin=True)
    known = ", ".join(t.name for t in list_templates(template_dirs)) or "none"
    raise ConfigError(f"Template not found: {name_or_path!r}. Known templates: {known}")


def list_templates(template_dirs: Iterable[str] = ()) -> List[Template]:
    found: Dict[str, Template] = {}
    for name, entry in _builtin_files().items():
        found[name] = parse_template(entry.read_text(encoding="utf-8"), name, builtin=True)
    for directory in reversed(_search_dirs(template_dirs)):
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix in TEMPLATE_SUFFIXES and path.is_file():
                try:
                    found[path.stem] = parse_template(
                        path.read_text(encoding="utf-8"), path.stem, str(path)
                    )
                except ConfigError:
                    continue
    return sorted(found.values(), key=lambda t: t.name)


def template_from_text(text: str, name: str = "inline") -> Template:
    return parse_template(text, name)

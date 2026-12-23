"""Command-line interface: ``reelscribe <command> ...``."""

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__, registry
from .config import EXAMPLE_CONFIG, Settings
from .errors import ReelscribeError
from .models import RunResult, Transcript
from .pipeline import Pipeline
from .templates import list_templates, load_template

log = logging.getLogger("reelscribe")

PROVIDER_PACKAGES = {
    "anthropic": ("anthropic", "anthropic"),
    "openai": ("openai", "openai"),
    "gemini": ("google.genai", "gemini"),
    "whisper": ("faster_whisper", "whisper"),
}


def _split_csv(values: Optional[List[str]]) -> Optional[List[str]]:
    if values is None:
        return None
    out: List[str] = []
    for value in values:
        out += [v.strip() for v in value.split(",") if v.strip()]
    return out


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("-c", "--config", help="path to a reelscribe.yaml config file")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    p.add_argument("-q", "--quiet", action="store_true", help="only print errors and results")
    p.add_argument("--json", action="store_true", help="print a machine-readable JSON summary")


def _add_review_opts(p: argparse.ArgumentParser) -> None:
    p.add_argument("-l", "--llm", action="append", metavar="PROVIDER[:MODEL]",
                   help="LLM for reviews; repeat or comma-separate to compare several "
                        "(anthropic, openai, gemini, or a config alias)")
    p.add_argument("-t", "--template", action="append", metavar="NAME|PATH",
                   help="review template (built-in name or a Markdown file); repeatable")
    p.add_argument("--instructions", help="extra instructions added to every review prompt")
    p.add_argument("--review-language", help="write reviews in this language")
    p.add_argument("-o", "--out", help="output folder (default: <output_dir>/<title>)")
    p.add_argument("--strict", action="store_true", help="stop at the first failed output")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reelscribe",
        description="Transcribe videos from Loom, Google Drive or disk, then review them "
                    "with Claude, GPT or Gemini.",
    )
    parser.add_argument("--version", action="version", version=f"reelscribe {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    run = sub.add_parser("run", help="fetch, transcribe and review a video")
    run.add_argument("source", help="Loom link, Google Drive link, URL or local file")
    run.add_argument("-T", "--transcriber", metavar="PROVIDER[:MODEL]",
                     help="openai, gemini, whisper or a config alias")
    run.add_argument("--language", help="spoken language code, e.g. en (default: auto)")
    run.add_argument("--outputs", action="append",
                     help="comma-separated outputs: " + ", ".join(registry.outputs.names()))
    run.add_argument("--no-review", action="store_true", help="transcript files only")
    run.add_argument("--no-cache", action="store_true", help="ignore cached media/transcripts")
    _add_review_opts(run)
    _add_common(run)

    tr = sub.add_parser("transcribe", help="fetch and transcribe only (no LLM)")
    tr.add_argument("source")
    tr.add_argument("-T", "--transcriber", metavar="PROVIDER[:MODEL]")
    tr.add_argument("--language")
    tr.add_argument("--outputs", action="append",
                    help="default: transcript,timestamps,srt,json")
    tr.add_argument("-o", "--out")
    tr.add_argument("--no-cache", action="store_true")
    _add_common(tr)

    rv = sub.add_parser("review", help="review an existing transcript (.json from reelscribe, "
                                       ".txt, .srt or .vtt)")
    rv.add_argument("transcript", help="transcript file")
    rv.add_argument("--no-general", action="store_true", help="skip the general review")
    _add_review_opts(rv)
    _add_common(rv)

    tp = sub.add_parser("templates", help="list or show review templates")
    tp_sub = tp.add_subparsers(dest="templates_command", metavar="<list|show>")
    tpl = tp_sub.add_parser("list", help="list available templates")
    _add_common(tpl)
    tps = tp_sub.add_parser("show", help="print a template")
    tps.add_argument("name")
    _add_common(tps)

    pv = sub.add_parser("providers", help="show plugins, installed SDKs and configured keys")
    _add_common(pv)

    cache = sub.add_parser("cache", help="show or clear cached downloads and transcripts")
    cache.add_argument("action", choices=["info", "clear"], nargs="?", default="info")
    cache.add_argument("--media-only", action="store_true",
                       help="clear downloaded media, uploads and audio but keep transcripts")
    _add_common(cache)

    ui = sub.add_parser("ui", help="open the web interface in your browser")
    ui.add_argument("--host", default="127.0.0.1",
                    help="address to listen on (default 127.0.0.1, this computer only)")
    ui.add_argument("--port", type=int, default=8765, help="port (default 8765; 0 picks a free one)")
    ui.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    _add_common(ui)

    init = sub.add_parser("init", help="write an example reelscribe.yaml")
    init.add_argument("path", nargs="?", default="reelscribe.yaml")
    init.add_argument("--force", action="store_true")

    auth = sub.add_parser("auth", help="authorize a source")
    auth.add_argument("service", choices=["gdrive"])
    auth.add_argument("--client-secrets", required=True,
                      help="OAuth client JSON downloaded from Google Cloud Console")
    auth.add_argument("-c", "--config")
    return parser


def _settings(args: argparse.Namespace) -> Settings:
    overrides: Dict[str, Any] = {}
    review: Dict[str, Any] = {}
    if getattr(args, "instructions", None):
        review["extra_instructions"] = args.instructions
    if getattr(args, "review_language", None):
        review["language"] = args.review_language
    if review:
        overrides["review"] = review
    return Settings.load(getattr(args, "config", None), overrides)


def _setup_logging(args: argparse.Namespace) -> None:
    level = logging.WARNING if getattr(args, "quiet", False) or getattr(args, "json", False) \
        else logging.INFO
    if getattr(args, "verbose", False):
        level = logging.DEBUG
    logging.basicConfig(level=level, format="%(message)s", stream=sys.stderr)


def _report(result: RunResult, as_json: bool) -> int:
    if as_json:
        print(json.dumps({
            "out_dir": str(result.out_dir),
            "title": result.transcript.title,
            "transcriber": f"{result.transcript.provider}:{result.transcript.model}",
            "files": {k: [str(p) for p in v] for k, v in result.files.items()},
            "errors": result.errors,
        }, indent=2))
    else:
        print(f"\nDone: {result.out_dir}")
        for name, paths in result.files.items():
            for path in paths:
                print(f"  {name:<16} {path}")
        for name, error in result.errors.items():
            print(f"  {name:<16} {error}", file=sys.stderr)
    failed = [e for e in result.errors.values() if not e.startswith("skipped")]
    return 1 if failed else 0


def load_transcript_file(path: Path) -> Transcript:
    from .subtitles import parse_subtitles

    text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix == ".json":
        return Transcript.from_dict(json.loads(text))
    if suffix in (".srt", ".vtt"):
        return parse_subtitles(text, source=str(path), title=path.stem)
    return Transcript.from_text(text, source=str(path), title=path.stem)


def cmd_run(args: argparse.Namespace) -> int:
    settings = _settings(args)
    pipe = Pipeline(settings)
    outputs = _split_csv(args.outputs)
    if args.no_review:
        outputs = [o for o in (outputs or settings.get("outputs")) if not
                   getattr(registry.outputs.get(o), "needs_llm", False)]
    result = pipe.run(
        args.source,
        outputs=outputs,
        llms=[] if args.no_review else _split_csv(args.llm),
        templates=[] if args.no_review else args.template,
        transcriber=args.transcriber,
        language=args.language,
        out_dir=Path(args.out) if args.out else None,
        use_cache=False if args.no_cache else None,
        strict=args.strict,
    )
    return _report(result, args.json)


def cmd_transcribe(args: argparse.Namespace) -> int:
    pipe = Pipeline(_settings(args))
    outputs = _split_csv(args.outputs) or ["transcript", "timestamps", "srt", "json"]
    result = pipe.run(
        args.source, outputs=outputs, llms=[], templates=[], transcriber=args.transcriber,
        language=args.language, out_dir=Path(args.out) if args.out else None,
        use_cache=False if args.no_cache else None,
    )
    return _report(result, args.json)


def cmd_review(args: argparse.Namespace) -> int:
    pipe = Pipeline(_settings(args))
    path = Path(args.transcript)
    if not path.is_file():
        raise ReelscribeError(f"Transcript not found: {path}")
    transcript = load_transcript_file(path)
    outputs = [] if args.no_general else ["review"]
    if args.template:
        outputs.append("template-review")
    if not outputs:
        raise ReelscribeError("Nothing to do: pass --template or drop --no-general.")
    out_dir = Path(args.out) if args.out else path.parent
    result = pipe.write_outputs(transcript, out_dir, outputs, _split_csv(args.llm),
                                args.template or [], strict=args.strict)
    return _report(result, args.json)


def cmd_templates(args: argparse.Namespace) -> int:
    settings = _settings(args)
    dirs = settings.get("template_dirs", []) or []
    if args.templates_command == "show":
        template = load_template(args.name, dirs)
        if template.instructions:
            print(f"<!-- instructions: {template.instructions} -->\n")
        print(template.body)
        return 0
    templates = list_templates(dirs)
    if getattr(args, "json", False):
        print(json.dumps([{"name": t.name, "description": t.description,
                           "builtin": t.builtin, "path": t.path} for t in templates], indent=2))
        return 0
    width = max((len(t.name) for t in templates), default=10)
    for t in templates:
        where = "built-in" if t.builtin else t.path
        print(f"{t.name:<{width}}  {t.description}  ({where})")
    return 0


def cmd_providers(args: argparse.Namespace) -> int:
    settings = _settings(args)
    rows = []
    for kind, reg in (("source", registry.sources), ("transcriber", registry.transcribers),
                      ("llm", registry.llms), ("output", registry.outputs)):
        for name in reg.names():
            row = {"kind": kind, "name": name}
            if name in PROVIDER_PACKAGES and kind in ("transcriber", "llm"):
                module, extra = PROVIDER_PACKAGES[name]
                try:
                    installed = importlib.util.find_spec(module) is not None
                except ModuleNotFoundError:
                    installed = False
                row["sdk"] = "installed" if installed else f"missing: pip install 'reelscribe[{extra}]'"
                cfg = settings.provider(name)
                if name != "whisper":
                    row["api_key"] = "set" if cfg.get("api_key") else "missing"
                row["model"] = cfg.get("transcription_model" if kind == "transcriber" else "model") \
                    or cfg.get("model")
            rows.append(row)
    for name, cfg in (settings.get("providers") or {}).items():
        if isinstance(cfg, dict) and cfg.get("type"):
            rows.append({"kind": "alias", "name": name, "type": cfg["type"],
                         "model": cfg.get("model"), "base_url": cfg.get("base_url")})
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    from .media import ffmpeg_available

    print(f"ffmpeg: {'found' if ffmpeg_available() else 'NOT FOUND (needed to extract audio)'}")
    print(f"config: {settings.path or 'none (defaults + environment)'}\n")
    for row in rows:
        extras = "  ".join(f"{k}={v}" for k, v in row.items() if k not in ("kind", "name") and v)
        print(f"{row['kind']:<12} {row['name']:<16} {extras}")
    return 0


def _dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0


def cmd_cache(args: argparse.Namespace) -> int:
    import shutil

    root = _settings(args).cache_dir
    parts = ["media", "work", "uploads"]
    if not args.media_only:
        parts.append("transcripts")
    if args.action == "clear":
        freed = 0
        for part in parts:
            freed += _dir_size(root / part)
            shutil.rmtree(root / part, ignore_errors=True)
        print(f"Cleared {', '.join(parts)} in {root} ({freed / 1e6:,.1f} MB freed)")
        return 0
    print(f"cache: {root}")
    for part in ("media", "work", "uploads", "transcripts"):
        print(f"  {part:<12} {_dir_size(root / part) / 1e6:>10,.1f} MB")
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    from .ui.server import serve

    try:
        serve(_settings(args), host=args.host, port=args.port, open_browser=not args.no_browser)
    except OSError as exc:
        raise ReelscribeError(f"Could not start the UI on {args.host}:{args.port}: {exc}. "
                              "Try another port with --port.")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    path = Path(args.path)
    if path.exists() and not args.force:
        raise ReelscribeError(f"{path} already exists (use --force to overwrite)")
    path.write_text(EXAMPLE_CONFIG, encoding="utf-8")
    print(f"Wrote {path}")
    return 0


def cmd_auth(args: argparse.Namespace) -> int:
    from .sources.gdrive import run_oauth_flow

    settings = Settings.load(args.config)
    token_file = Path(str(settings.get("sources.gdrive.oauth_token_file")))
    saved = run_oauth_flow(Path(args.client_secrets), token_file)
    print(f"Saved Google Drive token to {saved}")
    return 0


COMMANDS = {
    "run": cmd_run,
    "transcribe": cmd_transcribe,
    "review": cmd_review,
    "templates": cmd_templates,
    "providers": cmd_providers,
    "cache": cmd_cache,
    "ui": cmd_ui,
    "init": cmd_init,
    "auth": cmd_auth,
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    if args.command == "templates" and not args.templates_command:
        args.templates_command = "list"
        args.config = None
        args.json = False
    _setup_logging(args)
    try:
        return COMMANDS[args.command](args)
    except ReelscribeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())

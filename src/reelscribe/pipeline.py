"""The pipeline: fetch -> transcribe -> outputs.

Every stage can also be used on its own::

    from reelscribe import Pipeline

    pipe = Pipeline()                                  # loads config + env
    result = pipe.run(
        "https://www.loom.com/share/<id>",
        transcriber="gemini",
        llms=["anthropic", "openai:gpt-6.2-sol"],
        templates=["meeting-notes", "./my-template.md"],
        outputs=["transcript", "srt", "review", "template-review"],
    )
    print(result.files)
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Union

from . import __version__, registry
from .config import Settings
from .errors import ConfigError, MediaError, ReelscribeError
from .factory import build_llms, build_transcriber
from .http import safe_filename
from .media import AUDIO_SUFFIX, extract_audio_from_url, ffmpeg_available, probe_duration
from .models import MediaFile, RunResult, Transcript
from .outputs.base import OutputContext
from .sources import resolve_source
from .templates import Template, load_template

log = logging.getLogger("reelscribe")

TemplateLike = Union[str, Template]


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _slug(text: str, limit: int = 60) -> str:
    slug = re.sub(r"[^\w]+", "-", text.lower(), flags=re.UNICODE).strip("-")
    return slug[:limit].strip("-") or "recording"


class Pipeline:
    def __init__(self, settings: Optional[Settings] = None,
                 progress: Optional[Callable[[str], None]] = None) -> None:
        self.settings = settings or Settings.load()
        self.progress = progress or (lambda message: log.info(message))

    # -- stage 1: fetch -------------------------------------------------
    def fetch(self, uri: str, use_cache: Optional[bool] = None) -> MediaFile:
        """Get the media onto local disk.

        Local files are used in place, never copied. Remote videos are
        downloaded, unless they are larger than ``media.stream_threshold_mb``
        (or their size is unknown): then ffmpeg reads only the audio track
        from the URL, so a 10 GB video costs ~0.5 MB of disk per minute.
        """
        source, ref = resolve_source(uri, self.settings)
        source.progress = self.progress
        use_cache = self._use_cache(use_cache)
        key = _hash(source.cache_key(ref))
        dest = self.settings.cache_dir / "media" / key
        meta_file = dest / "media.json"
        if use_cache and meta_file.exists():
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            path = Path(data["path"])
            if path.exists():
                self.progress(f"Using cached media for {uri}")
                data["path"] = path
                return MediaFile(**data)
        media = None if source.name == "local" else self._try_stream(source, ref, dest)
        if media is None:
            self.progress(f"Fetching {uri} via {source.name}")
            media = source.fetch(ref, dest)
            if source.name != "local":
                media.metadata["downloaded"] = True
        media.metadata.setdefault("cache_key", key)
        media.metadata.setdefault("source_type", source.name)
        if source.name != "local":
            dest.mkdir(parents=True, exist_ok=True)
            payload = {**media.__dict__, "path": str(media.path)}
            meta_file.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        return media

    def _try_stream(self, source: Any, ref: str, dest: Path) -> Optional[MediaFile]:
        media_cfg = self.settings.get("media", {}) or {}
        mode = str(media_cfg.get("download", "auto")).lower()
        if mode == "always":
            return None
        if not ffmpeg_available():
            if mode == "never":
                raise MediaError("media.download is 'never' but ffmpeg is not installed.")
            return None
        try:
            info = source.stream_info(ref)
        except ReelscribeError as exc:
            if mode == "never":
                raise
            log.warning("Could not get a stream URL (%s); downloading instead", exc)
            return None
        if info is None:
            if mode == "never":
                raise MediaError(f"The {source.name} source cannot stream; set media.download.")
            return None
        threshold = float(media_cfg.get("stream_threshold_mb", 500)) * 1024 * 1024
        if mode == "auto" and info.size is not None and info.size <= threshold:
            return None
        size = f"{info.size / 1e9:.2f} GB" if info.size else "unknown size"
        self.progress(f"Streaming audio only from {source.name} ({size}); the video is not saved")
        name = safe_filename(info.title or "recording", default="recording")
        try:
            audio = extract_audio_from_url(
                info.url, dest / f"{name}{AUDIO_SUFFIX}", info.headers,
                bitrate=str(media_cfg.get("audio_bitrate", "64k")),
                sample_rate=int(media_cfg.get("sample_rate", 16000)),
            )
        except MediaError as exc:
            if mode == "never":
                raise
            log.warning("Streaming failed (%s); downloading the full file instead", exc)
            return None
        return MediaFile(
            path=audio,
            source=str(info.metadata.get("source") or ref),
            title=info.title,
            mime_type="audio/mpeg",
            duration=probe_duration(audio),
            metadata={**info.metadata, "streamed": True, "remote_size": info.size},
        )

    def _release_download(self, media: MediaFile, workdir: Path) -> None:
        """Delete a downloaded video once its audio is extracted (media.keep_downloads)."""
        if self.settings.get("media.keep_downloads", False) or not media.metadata.get("downloaded"):
            return
        cache_root = self.settings.cache_dir.resolve()
        video = media.path.resolve()
        if cache_root not in video.parents:  # never touch files outside the cache
            return
        audio = workdir / f"{media.path.stem}{AUDIO_SUFFIX}"
        if not audio.exists() or not video.exists():
            return
        size = video.stat().st_size
        video.unlink()
        media.path = audio
        media.metadata["downloaded"] = False
        meta_file = video.parent / "media.json"
        payload = {**media.__dict__, "path": str(audio)}
        meta_file.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        self.progress(f"Deleted the downloaded video ({size / 1e6:,.0f} MB); kept its audio")

    # -- stage 2: transcribe ---------------------------------------------
    def transcribe(self, media: MediaFile, transcriber: Optional[str] = None,
                   language: Optional[str] = None, use_cache: Optional[bool] = None) -> Transcript:
        engine = build_transcriber(transcriber, self.settings)
        language = language or self.settings.get("language")
        use_cache = self._use_cache(use_cache)
        key = media.metadata.get("cache_key") or _hash(str(media.path))
        cache_file = (self.settings.cache_dir / "transcripts" /
                      f"{key}-{_slug(engine.name)}-{_slug(engine.model)}-{language or 'auto'}.json")
        if use_cache and cache_file.exists():
            self.progress(f"Using cached transcript ({engine.name}:{engine.model})")
            return Transcript.from_dict(json.loads(cache_file.read_text(encoding="utf-8")))
        self.progress(f"Transcribing with {engine.name}:{engine.model}")
        started = time.time()
        workdir = self.settings.cache_dir / "work" / key
        transcript = engine.transcribe(media, workdir, language)
        self._release_download(media, workdir)
        transcript.source = transcript.source or media.source
        transcript.title = transcript.title or media.title
        transcript.metadata["seconds"] = round(time.time() - started, 1)
        if not transcript.segments:
            raise ReelscribeError("The transcriber returned an empty transcript.")
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(transcript.to_json(), encoding="utf-8")
        return transcript

    # -- stage 3: outputs ----------------------------------------------
    def write_outputs(
        self,
        transcript: Transcript,
        out_dir: Path,
        outputs: Optional[Sequence[str]] = None,
        llms: Optional[Sequence[str]] = None,
        templates: Optional[Sequence[TemplateLike]] = None,
        strict: bool = False,
    ) -> RunResult:
        names = list(outputs if outputs is not None else self.settings.get("outputs", []))
        resolved_templates = self.load_templates(templates)
        if resolved_templates and "template-review" not in names:
            names.append("template-review")
        plugins = [registry.outputs.get(name)() for name in names]
        llm_objs = build_llms(list(llms) if llms is not None else None, self.settings) \
            if any(p.needs_llm for p in plugins) else []

        out_dir.mkdir(parents=True, exist_ok=True)
        ctx = OutputContext(transcript=transcript, out_dir=out_dir, settings=self.settings,
                            llms=llm_objs, templates=resolved_templates, progress=self.progress)
        result = RunResult(source=transcript.source, out_dir=out_dir, transcript=transcript)
        for plugin in plugins:
            if plugin.needs_llm and not llm_objs:
                result.errors[plugin.name] = "skipped: no LLM configured (--llm)"
                continue
            if plugin.needs_template and not resolved_templates:
                result.errors[plugin.name] = "skipped: no template given (--template)"
                continue
            try:
                result.files[plugin.name] = plugin.write(ctx)
            except Exception as exc:  # keep going so one failed review loses nothing else
                if strict:
                    raise
                log.error("%s failed: %s", plugin.name, exc)
                result.errors[plugin.name] = f"{type(exc).__name__}: {exc}"
        result.reviews = ctx.reviews
        self._write_manifest(result, names)
        return result

    # -- everything ----------------------------------------------------
    def run(
        self,
        uri: str,
        outputs: Optional[Sequence[str]] = None,
        llms: Optional[Sequence[str]] = None,
        templates: Optional[Sequence[TemplateLike]] = None,
        transcriber: Optional[str] = None,
        language: Optional[str] = None,
        out_dir: Optional[Path] = None,
        use_cache: Optional[bool] = None,
        strict: bool = False,
    ) -> RunResult:
        media = self.fetch(uri, use_cache=use_cache)
        transcript = self.transcribe(media, transcriber, language, use_cache=use_cache)
        target = Path(out_dir) if out_dir else self.default_out_dir(transcript)
        result = self.write_outputs(transcript, target, outputs, llms, templates, strict=strict)
        result.media = media
        result.source = uri
        return result

    # -- helpers -------------------------------------------------------
    def default_out_dir(self, transcript: Transcript) -> Path:
        name = _slug(transcript.title or transcript.source or "recording")
        return self.settings.output_dir / name

    def load_templates(self, templates: Optional[Sequence[TemplateLike]]) -> List[Template]:
        items = list(templates if templates is not None else self.settings.get("templates", []))
        dirs = self.settings.get("template_dirs", []) or []
        loaded = []
        for item in items:
            if isinstance(item, Template):
                loaded.append(item)
            elif isinstance(item, str) and item.strip():
                loaded.append(load_template(item, dirs))
            else:
                raise ConfigError(f"Invalid template entry: {item!r}")
        return loaded

    def _use_cache(self, value: Optional[bool]) -> bool:
        return bool(self.settings.get("cache", True)) if value is None else value

    def _write_manifest(self, result: RunResult, names: List[str]) -> None:
        t = result.transcript
        manifest: Dict[str, Any] = {
            "reelscribe": __version__,
            "source": result.source,
            "title": t.title,
            "duration_seconds": round(t.duration, 1),
            "transcriber": f"{t.provider}:{t.model}",
            "approximate_timestamps": t.approximate_timestamps,
            "outputs": names,
            "files": {k: [p.name for p in v] for k, v in result.files.items()},
            "reviews": [
                {"kind": r.kind, "template": r.template, "provider": r.provider,
                 "model": r.model, "file": r.path.name if r.path else None, "usage": r.usage}
                for r in result.reviews
            ],
            "errors": result.errors,
        }
        (result.out_dir / "run.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                                 encoding="utf-8")

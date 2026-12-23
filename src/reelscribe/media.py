"""ffmpeg helpers: probing, audio extraction and chunking."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from .errors import MediaError

FFMPEG_HINT = (
    "ffmpeg is required for this step. Install it: macOS `brew install ffmpeg`, "
    "Debian/Ubuntu `sudo apt install ffmpeg`, Windows `winget install ffmpeg`."
)

AUDIO_EXTENSIONS = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".oga", ".webm", ".mpga", ".aac"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpeg", ".mpg", ".wmv"}


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _run(cmd: List[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, check=True, capture_output=True, text=True)
    except FileNotFoundError:
        raise MediaError(FFMPEG_HINT)
    except subprocess.CalledProcessError as exc:
        tail = (exc.stderr or "").strip().splitlines()[-5:]
        raise MediaError(f"{cmd[0]} failed: " + " | ".join(tail))


def probe_duration(path: Path) -> Optional[float]:
    if not shutil.which("ffprobe"):
        return None
    try:
        proc = _run([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "json", str(path),
        ])
        return float(json.loads(proc.stdout)["format"]["duration"])
    except (MediaError, KeyError, ValueError, TypeError):
        return None


AUDIO_SUFFIX = ".audio.mp3"


def extract_audio(src: Path, dest_dir: Path, bitrate: str = "64k", sample_rate: int = 16000) -> Path:
    """Convert any media file to a compact mono MP3, the format every provider accepts.

    ffmpeg reads the input sequentially, so a 10 GB video needs no more memory
    than a small one; the output is about 0.5 MB per minute at 64 kbit/s.
    """
    if src.name.endswith(AUDIO_SUFFIX):
        return src  # already extracted (e.g. streamed from a remote source)
    if not ffmpeg_available():
        raise MediaError(FFMPEG_HINT)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"{src.stem}{AUDIO_SUFFIX}"
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    tmp = out.with_name(out.name + ".tmp.mp3")
    _run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
        "-vn", "-ac", "1", "-ar", str(sample_rate), "-b:a", bitrate, str(tmp),
    ])
    tmp.replace(out)
    return out


def extract_audio_from_url(url: str, out: Path, headers: Optional[dict] = None,
                           bitrate: str = "64k", sample_rate: int = 16000) -> Path:
    """Read only the audio of a remote video with ffmpeg; the video is never saved.

    Works with progressive MP4/WebM URLs and HLS/DASH playlists. ffmpeg
    reconnects on dropped connections, which matters for multi-hour videos.
    """
    if not ffmpeg_available():
        raise MediaError(FFMPEG_HINT)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp.mp3")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if url.startswith("http"):
        cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "30"]
    if headers:
        cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
    cmd += ["-i", url, "-vn", "-ac", "1", "-ar", str(sample_rate), "-b:a", bitrate, str(tmp)]
    _run(cmd)
    # ffmpeg can exit 0 with an empty result (e.g. a server without Range
    # support for an MP4 whose index is at the end). Callers fall back to a
    # full download on MediaError, so check before reporting success.
    duration = probe_duration(tmp) if tmp.exists() else None
    if not duration or duration < 0.1:
        tmp.unlink(missing_ok=True)
        raise MediaError(f"Streaming produced no audio from {url.split('?')[0]}")
    tmp.replace(out)
    return out


def download_stream(url: str, dest: Path, headers: Optional[dict] = None) -> Path:
    """Download an HLS/DASH stream (e.g. .m3u8) into a single MP4 with ffmpeg."""
    if not ffmpeg_available():
        raise MediaError(FFMPEG_HINT)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if headers:
        cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
    cmd += ["-i", url, "-c", "copy", str(dest)]
    _run(cmd)
    return dest


def split_audio(audio: Path, dest_dir: Path, chunk_seconds: int) -> List[Tuple[Path, float]]:
    """Split audio into ~chunk_seconds pieces. Returns (path, start offset in seconds)."""
    duration = probe_duration(audio)
    if duration is not None and duration <= chunk_seconds:
        return [(audio, 0.0)]
    if not ffmpeg_available():
        raise MediaError(FFMPEG_HINT)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for old in dest_dir.glob(f"{audio.stem}.part*.mp3"):
        old.unlink()
    pattern = dest_dir / f"{audio.stem}.part%04d.mp3"
    _run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(audio),
        "-f", "segment", "-segment_time", str(chunk_seconds), "-c", "copy",
        "-reset_timestamps", "1", str(pattern),
    ])
    parts = sorted(dest_dir.glob(f"{audio.stem}.part*.mp3"))
    if not parts:
        raise MediaError(f"ffmpeg produced no chunks for {audio}")
    result: List[Tuple[Path, float]] = []
    offset = 0.0
    for part in parts:
        result.append((part, offset))
        offset += probe_duration(part) or float(chunk_seconds)
    return result

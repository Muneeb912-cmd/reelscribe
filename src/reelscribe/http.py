"""Small stdlib HTTP helpers, so the core needs no HTTP library."""

from __future__ import annotations

import json
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from . import __version__
from .errors import SourceError

USER_AGENT = f"reelscribe/{__version__} (+https://github.com/Muneeb912-cmd/reelscribe)"


def _request(url: str, method: str = "GET", headers: Optional[Dict[str, str]] = None,
             data: Optional[bytes] = None) -> urllib.request.Request:
    merged = {"User-Agent": USER_AGENT}
    merged.update(headers or {})
    return urllib.request.Request(url, data=data, headers=merged, method=method)


def request_json(url: str, method: str = "GET", headers: Optional[Dict[str, str]] = None,
                 body: Optional[Any] = None, timeout: float = 30.0) -> Any:
    data = None
    hdrs = {"Accept": "application/json"}
    hdrs.update(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(_request(url, method, hdrs, data), timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as exc:
        raise SourceError(f"{method} {_safe(url)} returned HTTP {exc.code}")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SourceError(f"{method} {_safe(url)} failed: {exc}")
    except json.JSONDecodeError:
        raise SourceError(f"{method} {_safe(url)} did not return JSON")


def _safe(url: str) -> str:
    """Drop the query string (it may hold keys or signatures) from messages."""
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def filename_from_headers(headers: Any) -> Optional[str]:
    disposition = headers.get("Content-Disposition") or ""
    match = re.search(r"filename\*=UTF-8''([^;]+)", disposition)
    if match:
        return urllib.parse.unquote(match.group(1))
    match = re.search(r'filename="?([^";]+)"?', disposition)
    return match.group(1) if match else None


def safe_filename(name: str, default: str = "video") -> str:
    name = re.sub(r"[^\w.\- ]+", "_", name).strip(" ._")
    return name[:120] or default


def probe_size(url: str, headers: Optional[Dict[str, str]] = None,
               timeout: float = 30.0) -> Optional[int]:
    """Total size in bytes of a remote file, or None if the server does not say.

    Uses a one-byte ranged GET, which works on servers that reject HEAD.
    """
    hdrs = dict(headers or {})
    hdrs["Range"] = "bytes=0-0"
    try:
        with urllib.request.urlopen(_request(url, headers=hdrs), timeout=timeout) as resp:
            content_range = resp.headers.get("Content-Range") or ""
            if "/" in content_range and not content_range.endswith("/*"):
                return int(content_range.rsplit("/", 1)[1])
            if resp.status == 200 and resp.headers.get("Content-Length"):
                return int(resp.headers["Content-Length"])
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None
    return None


def _check_disk_space(dest_dir: Path, needed: int) -> None:
    free = shutil.disk_usage(dest_dir).free
    if needed > free - 512 * 1024 * 1024:
        raise SourceError(
            f"Not enough disk space in {dest_dir}: the file needs {needed / 1e9:.1f} GB, "
            f"{free / 1e9:.1f} GB free. Free up space, set cache_dir to a bigger disk, or let "
            "reelscribe stream the audio instead (media.download: auto)."
        )


def download(url: str, dest_dir: Path, headers: Optional[Dict[str, str]] = None,
             filename: Optional[str] = None, timeout: float = 60.0,
             progress: Optional[Callable[[str], None]] = None) -> Tuple[Path, str]:
    """Stream ``url`` into ``dest_dir`` in 1 MB pieces. Returns (path, content type).

    Never holds the file in memory, so multi-gigabyte videos are fine. An
    interrupted download is resumed from its ``.part`` file when the server
    supports ranges. HTML responses (login or consent pages) are refused.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    hdrs = dict(headers or {})
    # Resume needs the final name before the request, so only when it is known.
    tmp_guess = dest_dir / (safe_filename(filename) + ".part") if filename else None
    offset = tmp_guess.stat().st_size if tmp_guess and tmp_guess.exists() else 0
    if offset:
        hdrs["Range"] = f"bytes={offset}-"
    try:
        resp = urllib.request.urlopen(_request(url, headers=hdrs), timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and tmp_guess is not None:  # .part is stale; start over
            tmp_guess.unlink()
            return download(url, dest_dir, headers, filename, timeout, progress)
        raise SourceError(f"Download from {_safe(url)} failed with HTTP {exc.code}")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SourceError(f"Download from {_safe(url)} failed: {exc}")
    with resp:
        content_type = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
        if content_type == "text/html":
            raise SourceError(
                f"{_safe(url)} returned a web page instead of a media file. "
                "The file may be private or need authentication."
            )
        name = filename or filename_from_headers(resp.headers)
        if not name:
            name = Path(urllib.parse.urlsplit(url).path).name or "video"
        path = dest_dir / safe_filename(name)
        tmp = path.with_suffix(path.suffix + ".part")
        resumed = offset and resp.status == 206
        remaining = int(resp.headers.get("Content-Length") or 0)
        total = remaining + (offset if resumed else 0)
        if remaining:
            _check_disk_space(dest_dir, remaining)
        done = offset if resumed else 0
        next_report = 0.0
        with open(tmp, "ab" if resumed else "wb") as fh:
            while True:
                try:
                    block = resp.read(1024 * 1024)
                except (OSError, TimeoutError) as exc:
                    raise SourceError(
                        f"Download of {_safe(url)} was interrupted at {done / 1e6:,.0f} MB "
                        f"({exc}); run again to resume."
                    )
                if not block:
                    break
                fh.write(block)
                done += len(block)
                if progress and total and done / total >= next_report:
                    progress(f"  downloaded {done / 1e6:,.0f} / {total / 1e6:,.0f} MB "
                             f"({100 * done / total:.0f}%)")
                    next_report += 0.1
        if total and done < total:
            raise SourceError(
                f"Download of {_safe(url)} stopped at {done}/{total} bytes; run again to resume."
            )
        tmp.replace(path)
    return path, content_type

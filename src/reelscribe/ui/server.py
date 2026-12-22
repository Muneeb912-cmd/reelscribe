"""Local web UI: ``reelscribe ui``.

A small stdlib HTTP server (no extra dependencies) that serves a single-page
app and a JSON API over the same pipeline the CLI uses.

Security model: the server can read local file paths and spend API credits,
so it must only answer its own page.

* It binds to 127.0.0.1 by default.
* Every API call needs the per-session token (``X-Reelscribe-Token`` header,
  or ``?token=`` for download links). The token is random, printed in the
  start-up URL and compared in constant time.
* Requests whose ``Host`` header is not a loopback name are refused, which
  blocks DNS-rebinding attacks from web pages in the same browser.
* Responses carry a strict Content-Security-Policy and ``nosniff``.
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import re
import secrets
import shutil
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

from .. import __version__, registry
from ..config import Settings
from ..errors import ReelscribeError
from ..http import safe_filename
from ..media import ffmpeg_available
from ..templates import USER_TEMPLATE_DIR, list_templates, load_template, parse_template
from .jobs import JobManager

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
MAX_JSON_BYTES = 2 * 1024 * 1024
CHUNK = 1024 * 1024
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
STATIC_TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css",
                ".svg": "image/svg+xml"}
KEYED_PROVIDERS = {"anthropic", "openai", "gemini"}
PROVIDER_MODULES = {"anthropic": "anthropic", "openai": "openai", "gemini": "google.genai",
                    "whisper": "faster_whisper"}


def _static(name: str) -> Optional[bytes]:
    if not re.fullmatch(r"[\w.-]+", name):
        return None
    entry = resources.files("reelscribe") / "ui" / "static" / name
    try:
        return entry.read_bytes()
    except (FileNotFoundError, IsADirectoryError, OSError):
        return None


def _sdk_installed(module: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(module) is not None
    except (ModuleNotFoundError, ValueError):
        return False


class App:
    """Shared state for the request handlers."""

    def __init__(self, settings: Settings, token: Optional[str] = None,
                 allow_any_host: bool = False) -> None:
        self.settings = settings
        self.token = token or secrets.token_urlsafe(24)
        self.allow_any_host = allow_any_host
        self.jobs = JobManager(settings)
        self.upload_dir = settings.cache_dir / "uploads"

    # -- API payloads --------------------------------------------------
    def status(self) -> Dict[str, Any]:
        s = self.settings
        providers = s.get("providers", {}) or {}

        def provider_info(name: str, kind: str) -> Dict[str, Any]:
            cfg = s.provider(name)
            plugin = str(cfg.get("type") or name)
            module = PROVIDER_MODULES.get(plugin)
            model = cfg.get("transcription_model" if kind == "transcriber" else "model") or cfg.get("model")
            # key: True/False for providers that need one; None when unknown
            # (third-party plugins) or optional (OpenAI-compatible local servers).
            if plugin in KEYED_PROVIDERS and not (plugin == "openai" and cfg.get("base_url")):
                key: Optional[bool] = bool(cfg.get("api_key"))
            else:
                key = None
            return {
                "name": name,
                "type": plugin,
                "model": model,
                "sdk": _sdk_installed(module) if module else True,
                "key": key,
            }

        aliases = [n for n, c in providers.items() if isinstance(c, dict) and c.get("type")]
        transcribers = registry.transcribers.names() + [
            a for a in aliases if str(providers[a]["type"]) in registry.transcribers.names()]
        llms = registry.llms.names() + [
            a for a in aliases if str(providers[a]["type"]) in registry.llms.names()]
        return {
            "version": __version__,
            "ffmpeg": ffmpeg_available(),
            "config": str(s.path) if s.path else None,
            "transcribers": [provider_info(n, "transcriber") for n in dict.fromkeys(transcribers)],
            "llms": [provider_info(n, "llm") for n in dict.fromkeys(llms)],
            "outputs": registry.outputs.names(),
            "defaults": {
                "transcriber": s.get("transcriber"),
                "llms": list(s.get("llms", []) or []),
                "outputs": list(s.get("outputs", []) or []),
                "templates": list(s.get("templates", []) or []),
                "language": s.get("language"),
            },
            "templates": self.templates(),
            "stream_threshold_mb": s.get("media.stream_threshold_mb"),
        }

    def templates(self) -> Any:
        return [{"name": t.name, "description": t.description, "builtin": t.builtin, "path": t.path}
                for t in list_templates(self.settings.get("template_dirs", []) or [])]


class Handler(BaseHTTPRequestHandler):
    server_version = f"reelscribe/{__version__}"
    app: App  # set on the subclass made by make_server()

    def log_message(self, format: str, *args: Any) -> None:  # quiet by default
        pass

    # -- helpers ---------------------------------------------------------
    def _send(self, status: int, body: bytes, content_type: str = "application/json",
              extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data: Any, status: int = 200) -> None:
        self._send(status, json.dumps(data).encode())

    def _error(self, status: int, message: str) -> None:
        self._json({"error": message}, status)

    def _parts(self) -> Tuple[str, Dict[str, list]]:
        split = urlsplit(self.path)
        return unquote(split.path), parse_qs(split.query)

    def _host_ok(self) -> bool:
        if self.app.allow_any_host:
            return True
        host = (self.headers.get("Host") or "").strip().lower()
        if host.startswith("["):
            name = host.split("]")[0] + "]"
        else:
            name = host.rsplit(":", 1)[0] if ":" in host else host
        return name in LOOPBACK_HOSTS

    def _token_ok(self, query: Dict[str, list]) -> bool:
        given = self.headers.get("X-Reelscribe-Token") or (query.get("token") or [""])[0]
        return bool(given) and hmac.compare_digest(given, self.app.token)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_JSON_BYTES:
            raise ReelscribeError("Request body too large")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ReelscribeError("Invalid JSON body")
        if not isinstance(data, dict):
            raise ReelscribeError("JSON body must be an object")
        return data

    # -- routing ---------------------------------------------------------
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._error(403, "Forbidden host")
        path, query = self._parts()
        if path.startswith("/static/"):
            body = _static(path[len("/static/"):])
            if body is None:
                return self._error(404, "Not found")
            ctype = STATIC_TYPES.get(Path(path).suffix, "application/octet-stream")
            return self._send(200, body, f"{ctype}; charset=utf-8")
        if path in ("/", "/index.html"):
            if not self._token_ok(query):
                return self._send(401, b"<h1>reelscribe</h1><p>Open the link printed by "
                                       b"<code>reelscribe ui</code> (it contains the access token).</p>",
                                  "text/html; charset=utf-8")
            page = (_static("index.html") or b"").replace(b"__TOKEN__", self.app.token.encode())
            return self._send(200, page, "text/html; charset=utf-8")
        if not path.startswith("/api/"):
            return self._error(404, "Not found")
        if not self._token_ok(query):
            return self._error(401, "Missing or invalid token")
        try:
            self._api_get(path, query)
        except ReelscribeError as exc:
            self._error(400, str(exc))

    def do_POST(self) -> None:
        if not self._host_ok():
            return self._error(403, "Forbidden host")
        path, query = self._parts()
        if not path.startswith("/api/") or not self._token_ok(query):
            return self._error(401, "Missing or invalid token")
        try:
            self._api_post(path, query)
        except ReelscribeError as exc:
            self._error(400, str(exc))

    # -- API ---------------------------------------------------------------
    def _api_get(self, path: str, query: Dict[str, list]) -> None:
        app = self.app
        if path == "/api/status":
            return self._json(app.status())
        if path == "/api/templates":
            return self._json(app.templates())
        m = re.fullmatch(r"/api/templates/([^/]+)", path)
        if m:
            t = load_template(m.group(1), app.settings.get("template_dirs", []) or [])
            return self._json({"name": t.name, "description": t.description, "builtin": t.builtin,
                               "instructions": t.instructions, "body": t.body,
                               "raw": Path(t.path).read_text(encoding="utf-8") if t.path else None})
        if path == "/api/jobs":
            return self._json(app.jobs.list())
        m = re.fullmatch(r"/api/jobs/([0-9a-f]+)", path)
        if m:
            job = app.jobs.get(m.group(1))
            return self._json(job.to_dict()) if job else self._error(404, "No such job")
        m = re.fullmatch(r"/api/jobs/([0-9a-f]+)/files/([^/]+)", path)
        if m:
            job = app.jobs.get(m.group(1))
            file = app.jobs.file_path(job, m.group(2)) if job else None
            if file is None:
                return self._error(404, "No such file")
            return self._send_file(file, download="download" in query)
        self._error(404, "Not found")

    def _send_file(self, file: Path, download: bool) -> None:
        ctype = mimetypes.guess_type(file.name)[0] or "text/plain"
        if file.suffix in (".md", ".srt", ".vtt", ".txt"):
            ctype = "text/plain"
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(file.stat().st_size))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        disposition = "attachment" if download else "inline"
        self.send_header("Content-Disposition", f'{disposition}; filename="{file.name}"')
        self.end_headers()
        with open(file, "rb") as fh:
            shutil.copyfileobj(fh, self.wfile, CHUNK)

    def _api_post(self, path: str, query: Dict[str, list]) -> None:
        app = self.app
        if path == "/api/upload":
            return self._upload(query)
        if path == "/api/jobs":
            job = app.jobs.submit(self._read_json())
            return self._json(job.to_dict(), 201)
        m = re.fullmatch(r"/api/jobs/([0-9a-f]+)/cancel", path)
        if m:
            return self._json({"cancelled": app.jobs.cancel(m.group(1))})
        if path == "/api/templates":
            data = self._read_json()
            name = str(data.get("name") or "").strip()
            content = str(data.get("content") or "")
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", name):
                raise ReelscribeError("Template names use lowercase letters, digits and dashes.")
            parse_template(content, name)  # validates front matter and body
            USER_TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
            target = USER_TEMPLATE_DIR / f"{name}.md"
            target.write_text(content.rstrip() + "\n", encoding="utf-8")
            return self._json({"saved": str(target), "templates": app.templates()}, 201)
        self._error(404, "Not found")

    def _upload(self, query: Dict[str, list]) -> None:
        """Stream the request body to disk in 1 MB pieces (works for multi-GB files)."""
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ReelscribeError("Empty upload")
        name = safe_filename((query.get("filename") or ["upload"])[0], default="upload")
        dest_dir = self.app.upload_dir / uuid.uuid4().hex[:12]
        dest_dir.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(dest_dir).free
        if length > free - 512 * 1024 * 1024:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise ReelscribeError(f"Not enough disk space for this upload ({length / 1e9:.1f} GB).")
        target = dest_dir / name
        remaining = length
        try:
            with open(target, "wb") as fh:
                while remaining > 0:
                    block = self.rfile.read(min(CHUNK, remaining))
                    if not block:
                        raise ReelscribeError("Upload interrupted")
                    fh.write(block)
                    remaining -= len(block)
        except (OSError, ReelscribeError):
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise ReelscribeError("Upload interrupted")
        self._json({"path": str(target), "name": name, "size": length}, 201)


def make_server(settings: Settings, host: str = "127.0.0.1", port: int = 8765,
                token: Optional[str] = None) -> Tuple[ThreadingHTTPServer, App]:
    app = App(settings, token, allow_any_host=host not in ("127.0.0.1", "localhost", "::1"))
    handler = type("BoundHandler", (Handler,), {"app": app})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server, app


def serve(settings: Settings, host: str = "127.0.0.1", port: int = 8765,
          open_browser: bool = True) -> None:
    server, app = make_server(settings, host, port)
    shown_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://{shown_host}:{server.server_address[1]}/?token={app.token}"
    print(f"reelscribe UI running at:\n\n  {url}\n\nPress Ctrl+C to stop.")
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("\nWarning: listening beyond this computer. Anyone with the link can read "
              "local files through the UI and use your API keys.")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.jobs.shutdown()
        server.server_close()

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from reelscribe.errors import SourceError
from reelscribe.http import download, probe_size

DATA = bytes(range(256)) * 20_000  # ~5 MB


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/page"):
            body = b"<html>login</html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        start = 0
        rng = self.headers.get("Range")
        if rng:
            start, _, end = rng.split("=")[1].partition("-")
            start = int(start)
            stop = int(end) + 1 if end else len(DATA)
            body = DATA[start:stop]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{stop - 1}/{len(DATA)}")
        else:
            body = DATA
            self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def server():
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_download_streams_to_disk(server, tmp_path):
    messages = []
    path, ctype = download(server + "/v.mp4", tmp_path, filename="v.mp4", progress=messages.append)
    assert path.read_bytes() == DATA and ctype == "video/mp4"
    assert messages and "100%" in messages[-1]


def test_download_resumes_partial_file(server, tmp_path):
    (tmp_path / "v.mp4.part").write_bytes(DATA[:1_000_000])
    path, _ = download(server + "/v.mp4", tmp_path, filename="v.mp4")
    assert path.read_bytes() == DATA


def test_refuses_html(server, tmp_path):
    with pytest.raises(SourceError, match="web page"):
        download(server + "/page", tmp_path)


def test_probe_size(server):
    assert probe_size(server + "/v.mp4") == len(DATA)


def test_disk_space_check(server, tmp_path, monkeypatch):
    import collections

    import reelscribe.http as http_mod

    Usage = collections.namedtuple("Usage", "total used free")
    monkeypatch.setattr(http_mod.shutil, "disk_usage", lambda p: Usage(0, 0, 100))
    with pytest.raises(SourceError, match="Not enough disk space"):
        download(server + "/v.mp4", tmp_path, filename="v.mp4")

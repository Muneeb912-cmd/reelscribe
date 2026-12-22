"""Real ffmpeg runs. Skipped when ffmpeg is not installed (CI installs it)."""

import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from reelscribe import Pipeline
from reelscribe.media import extract_audio, extract_audio_from_url, ffmpeg_available, probe_duration, split_audio

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="ffmpeg not installed")


@pytest.fixture(scope="module")
def sample_video(tmp_path_factory):
    """A 95-second test video (color bars + tone)."""
    path = tmp_path_factory.mktemp("media") / "sample.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc=duration=95:size=320x240:rate=10",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=95",
        "-c:v", "libx264", "-c:a", "aac", "-shortest", str(path),
    ], check=True)
    return path


def test_extract_and_split(sample_video, tmp_path):
    audio = extract_audio(sample_video, tmp_path)
    assert audio.name == "sample.audio.mp3" and abs(probe_duration(audio) - 95) < 1.5
    assert extract_audio(audio, tmp_path) == audio  # no re-encode
    chunks = split_audio(audio, tmp_path / "chunks", 30)
    assert len(chunks) == 4
    offsets = [o for _, o in chunks]
    assert offsets[0] == 0 and all(b > a for a, b in zip(offsets, offsets[1:]))
    assert abs(offsets[-1] - 90) < 2


def range_server(data: bytes) -> ThreadingHTTPServer:
    """Serves ``data`` with HTTP Range support, like a CDN, Loom or Google Drive."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            rng = self.headers.get("Range")
            if rng:
                start_s, _, end_s = rng.split("=", 1)[1].partition("-")
                start = int(start_s)
                stop = int(end_s) + 1 if end_s else len(data)
                body = data[start:stop]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{stop - 1}/{len(data)}")
            else:
                body = data
                self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # ffmpeg closes connections when it seeks

    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)


def test_stream_audio_from_http(sample_video, tmp_path):
    httpd = range_server(sample_video.read_bytes())
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_port}/sample.mp4"
        out = extract_audio_from_url(url, tmp_path / "remote.audio.mp3")
        assert abs(probe_duration(out) - 95) < 1.5

        # Through the pipeline: threshold 0 MB forces streaming instead of downloading.
        from reelscribe.config import Settings

        settings = Settings({"cache_dir": str(tmp_path / "cache"), "transcriber": "fake",
                             "media": {"stream_threshold_mb": 0}})
        media = Pipeline(settings).fetch(url)
        assert media.metadata.get("streamed") and media.path.name.endswith(".audio.mp3")
        assert not list((tmp_path / "cache").rglob("*.mp4"))
    finally:
        httpd.shutdown()

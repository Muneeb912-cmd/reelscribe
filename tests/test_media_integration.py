"""Real ffmpeg runs. Skipped when ffmpeg is not installed (CI installs it)."""

import subprocess
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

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


def test_stream_audio_from_http(sample_video, tmp_path):
    handler = partial(SimpleHTTPRequestHandler, directory=str(sample_video.parent))
    handler.log_message = lambda *a: None
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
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

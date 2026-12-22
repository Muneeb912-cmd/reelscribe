import json

from conftest import FakeLLM, FakeTranscriber

import reelscribe.pipeline as pipeline_mod
from reelscribe import Pipeline, registry
from reelscribe.models import MediaFile
from reelscribe.sources.base import Source, StreamInfo


def test_full_run(settings, video, tmp_path):
    out = tmp_path / "result"
    result = Pipeline(settings).run(
        str(video),
        outputs=["transcript", "srt", "json", "vtt", "timestamps", "review"],
        templates=["meeting-notes"],
        out_dir=out,
    )
    names = sorted(p.name for p in out.iterdir())
    assert names == ["review.md", "review.meeting-notes.md", "run.json", "transcript.json",
                     "transcript.srt", "transcript.timestamps.txt", "transcript.txt",
                     "transcript.vtt"]
    assert (out / "transcript.txt").read_text().startswith("Speaker 1: Hello and welcome.")
    review = (out / "review.md").read_text()
    assert "reviewer: fake:fake-1" in review and "# Review by fake:fake-1" in review
    manifest = json.loads((out / "run.json").read_text())
    assert manifest["transcriber"] == "fake:fake-stt" and len(manifest["reviews"]) == 2
    assert not result.errors


def test_multiple_llms_get_separate_files(settings, video, tmp_path):
    settings.data["providers"]["other"] = {"type": "fake", "model": "fake-2"}
    out = tmp_path / "multi"
    Pipeline(settings).run(str(video), outputs=["review"], llms=["fake", "other"],
                           templates=["sales-call"], out_dir=out)
    names = {p.name for p in out.iterdir()}
    assert {"review.fake.md", "review.other.md", "review.sales-call.fake.md",
            "review.sales-call.other.md"} <= names


def test_transcript_cache(settings, video, tmp_path):
    pipe = Pipeline(settings)
    pipe.run(str(video), outputs=["transcript"], out_dir=tmp_path / "a")
    pipe.run(str(video), outputs=["transcript"], out_dir=tmp_path / "b")
    assert FakeTranscriber.calls == 1
    pipe.run(str(video), outputs=["transcript"], out_dir=tmp_path / "c", use_cache=False)
    assert FakeTranscriber.calls == 2


def test_failed_review_keeps_other_outputs(settings, video, tmp_path):
    FakeLLM.fail = True
    out = tmp_path / "fail"
    result = Pipeline(settings).run(str(video), outputs=["transcript", "review"], out_dir=out)
    assert (out / "transcript.txt").exists()
    assert "review" in result.errors and "boom" in result.errors["review"]


def test_skips_reviews_without_llm_or_template(settings, video, tmp_path):
    result = Pipeline(settings).run(str(video), outputs=["review", "template-review"], llms=[],
                                    out_dir=tmp_path / "x")
    assert result.errors["review"].startswith("skipped")


def test_default_out_dir_uses_title(settings, video):
    result = Pipeline(settings).run(str(video), outputs=["transcript"])
    assert result.out_dir.name == "team-sync"


class BigRemote(Source):
    name = "bigremote"
    priority = 1
    size = 10 * 1024 ** 3
    fetched = 0

    @classmethod
    def matches(cls, uri):
        return uri.startswith("big://")

    def fetch(self, uri, dest_dir):
        BigRemote.fetched += 1
        dest_dir.mkdir(parents=True, exist_ok=True)
        path = dest_dir / "video.mp4"
        path.write_bytes(b"\x00" * 10)
        return MediaFile(path=path, source=uri, title="Big")

    def stream_info(self, uri):
        return StreamInfo(url="https://cdn.example/v.mp4", title="Big", size=BigRemote.size,
                          metadata={"source": uri})


def _setup_streaming(monkeypatch, calls):
    registry.sources.register("bigremote", BigRemote)
    BigRemote.fetched = 0
    monkeypatch.setattr(pipeline_mod, "ffmpeg_available", lambda: True)
    monkeypatch.setattr(pipeline_mod, "probe_duration", lambda p: 60.0)

    def fake_extract(url, out, headers=None, **kw):
        calls.append(url)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp3")
        return out

    monkeypatch.setattr(pipeline_mod, "extract_audio_from_url", fake_extract)


def test_large_remote_video_is_streamed_not_downloaded(settings, monkeypatch, tmp_path):
    calls = []
    _setup_streaming(monkeypatch, calls)
    try:
        media = Pipeline(settings).fetch("big://ten-gb")
        assert calls == ["https://cdn.example/v.mp4"] and BigRemote.fetched == 0
        assert media.path.name.endswith(".audio.mp3") and media.metadata["streamed"]
        BigRemote.size = 10 * 1024 ** 2  # 10 MB: below threshold, so downloaded
        Pipeline(settings).fetch("big://small", use_cache=False)
        assert BigRemote.fetched == 1 and len(calls) == 1
        settings.data["media"]["download"] = "always"
        BigRemote.size = 10 * 1024 ** 3
        Pipeline(settings).fetch("big://always", use_cache=False)
        assert BigRemote.fetched == 2 and len(calls) == 1
    finally:
        BigRemote.size = 10 * 1024 ** 3
        registry.sources.unregister("bigremote")


def test_downloaded_video_released_after_transcription(settings, monkeypatch, tmp_path):
    registry.sources.register("bigremote", BigRemote)
    settings.data["media"]["download"] = "always"
    try:
        pipe = Pipeline(settings)
        media = pipe.fetch("big://x")
        video = media.path
        workdir = settings.cache_dir / "work" / media.metadata["cache_key"]
        workdir.mkdir(parents=True)
        (workdir / "video.audio.mp3").write_bytes(b"mp3")
        pipe.transcribe(media)
        assert not video.exists() and media.path.name == "video.audio.mp3"
        saved = json.loads((video.parent / "media.json").read_text())
        assert saved["path"].endswith("video.audio.mp3")
    finally:
        registry.sources.unregister("bigremote")


def test_local_files_are_never_deleted(settings, video):
    pipe = Pipeline(settings)
    media = pipe.fetch(str(video))
    pipe.transcribe(media)
    assert video.exists()

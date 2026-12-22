from __future__ import annotations

import threading
from pathlib import Path
from typing import List

import pytest

from reelscribe import registry
from reelscribe.config import Settings
from reelscribe.llm.base import LLM
from reelscribe.models import LLMResponse, MediaFile, Segment, Transcript
from reelscribe.transcribers.base import Transcriber


class FakeLLM(LLM):
    provider_type = "fake"
    calls: List[str] = []
    fail = False
    lock = threading.Lock()

    def default_model(self) -> str:
        return "fake-1"

    def _complete(self, system, prompt, *, max_tokens, temperature):
        with FakeLLM.lock:
            FakeLLM.calls.append(prompt)
        if FakeLLM.fail:
            raise ValueError("boom")
        if "part" in prompt and "condensed" not in prompt and "<transcript part=" in prompt:
            return LLMResponse(text="- note [00:01]", provider=self.name, model=self.model)
        return LLMResponse(text=f"# Review by {self.label}\nbody", provider=self.name,
                           model=self.model, usage={"input_tokens": len(prompt)})


class FakeTranscriber(Transcriber):
    name = "fake"
    calls = 0

    def default_model(self) -> str:
        return "fake-stt"

    def transcribe(self, media: MediaFile, workdir: Path, language=None) -> Transcript:
        FakeTranscriber.calls += 1
        return Transcript(
            segments=[
                Segment(0.0, 2.5, "Hello and welcome.", "Speaker 1"),
                Segment(2.5, 5.0, "Thanks for having me.", "Speaker 2"),
            ],
            provider=self.name, model=self.model, source=media.source, title=media.title,
            language=language,
        )


@pytest.fixture(autouse=True)
def fakes():
    registry.llms.register("fake", FakeLLM)
    registry.transcribers.register("fake", FakeTranscriber)
    FakeLLM.calls = []
    FakeLLM.fail = False
    FakeTranscriber.calls = 0
    yield
    registry.llms.unregister("fake")
    registry.transcribers.unregister("fake")


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                "REELSCRIBE_CONFIG", "GOOGLE_APPLICATION_CREDENTIALS", "LOOM_COOKIE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    return Settings({
        "cache_dir": str(tmp_path / "cache"),
        "output_dir": str(tmp_path / "out"),
        "transcriber": "fake",
        "llms": ["fake"],
        "concurrency": 2,
    })


@pytest.fixture
def video(tmp_path) -> Path:
    path = tmp_path / "Team Sync.mp4"
    path.write_bytes(b"\x00" * 1024)
    return path

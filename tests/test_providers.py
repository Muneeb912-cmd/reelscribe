"""Provider adapters against stand-in SDK clients: request shape and response parsing."""

from types import SimpleNamespace as NS

import pytest

from reelscribe.llm.anthropic import AnthropicLLM
from reelscribe.llm.openai import OpenAILLM
from reelscribe.models import MediaFile
from reelscribe.transcribers import openai as openai_tr


class Recorder:
    def __init__(self, result):
        self.result = result
        self.kwargs = None

    def __call__(self, **kwargs):
        self.kwargs = kwargs
        return self.result


def test_anthropic_never_sends_temperature(monkeypatch):
    calls = {}

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return NS(content=[NS(type="thinking", text="x"), NS(type="text", text="Review")],
                      stop_reason="end_turn", model="claude-sonnet-5-6",
                      usage=NS(input_tokens=10, output_tokens=2))

    def stream(**kwargs):
        calls.update(kwargs)
        return Stream()

    llm = AnthropicLLM("anthropic", {"model": "claude-sonnet-5-6"})
    monkeypatch.setattr(llm, "_client", lambda: NS(messages=NS(stream=stream)))
    resp = llm.complete("sys", "prompt", max_tokens=100, temperature=0.3)
    assert resp.text == "Review" and resp.usage["output_tokens"] == 2
    assert "temperature" not in calls and calls["system"] == "sys"
    assert calls["messages"] == [{"role": "user", "content": "prompt"}]


def test_openai_responses_api(monkeypatch):
    rec = Recorder(NS(output_text="Hi", model="gpt-6.2-sol", usage=NS(input_tokens=1, output_tokens=1)))
    client = NS(responses=NS(create=rec))
    monkeypatch.setattr("reelscribe.llm.openai.make_openai_client", lambda cfg: client)
    resp = OpenAILLM("openai", {}).complete("sys", "p", max_tokens=50)
    assert resp.text == "Hi"
    assert rec.kwargs == {"model": "gpt-6.2-sol", "instructions": "sys", "input": "p",
                          "max_output_tokens": 50}


def test_openai_compatible_chat_api(monkeypatch):
    rec = Recorder(NS(choices=[NS(message=NS(content="Yo"))], model="llama",
                      usage=NS(prompt_tokens=3, completion_tokens=1)))
    client = NS(chat=NS(completions=NS(create=rec)))
    monkeypatch.setattr("reelscribe.llm.openai.make_openai_client", lambda cfg: client)
    llm = OpenAILLM("ollama", {"base_url": "http://localhost:11434/v1", "model": "llama"})
    assert llm.complete("s", "p", max_tokens=5, temperature=0.1).text == "Yo"
    assert rec.kwargs["temperature"] == 0.1 and rec.kwargs["messages"][0]["role"] == "system"


def test_gemini_llm(monkeypatch):
    pytest.importorskip("google.genai")
    from reelscribe.llm.gemini import GeminiLLM

    rec = Recorder(NS(text="G", usage_metadata=NS(prompt_token_count=4, candidates_token_count=1)))
    monkeypatch.setattr("reelscribe.llm.gemini.make_gemini_client",
                        lambda cfg: NS(models=NS(generate_content=rec)))
    resp = GeminiLLM("gemini", {}).complete("sys", "p", max_tokens=9)
    assert resp.text == "G" and rec.kwargs["model"] == "gemini-3.8-flash"
    cfg = rec.kwargs["config"]
    assert cfg.system_instruction == "sys" and cfg.max_output_tokens == 9 and cfg.temperature is None


def test_openai_transcriber_text_only_model(settings, tmp_path, monkeypatch):
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"x" * 100)
    rec = Recorder(NS(text="Hello there. How are you?"))
    tr = openai_tr.OpenAITranscriber(settings)
    tr._client = NS(audio=NS(transcriptions=NS(create=rec)))
    monkeypatch.setattr(openai_tr, "probe_duration", lambda p: 10.0)
    monkeypatch.setattr(tr, "audio_chunks", lambda *a, **k: [(audio, 0.0), (audio, 10.0)])
    t = tr.transcribe(MediaFile(path=audio, source="s", title="T"), tmp_path, language="en")
    assert rec.kwargs["model"] == "gpt-transcribe" and rec.kwargs["response_format"] == "json"
    assert rec.kwargs["language"] == "en"
    assert [s.start for s in t.segments][:2] == [0.0, 5.0]
    assert t.segments[2].start == 10.0 and t.approximate_timestamps


def test_openai_transcriber_whisper_segments(settings, tmp_path, monkeypatch):
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"x")
    rec = Recorder(NS(segments=[NS(start=1.0, end=2.0, text=" Hi ")], text="Hi"))
    tr = openai_tr.OpenAITranscriber(settings, model="whisper-1")
    tr._client = NS(audio=NS(transcriptions=NS(create=rec)))
    monkeypatch.setattr(tr, "audio_chunks", lambda *a, **k: [(audio, 600.0)])
    t = tr.transcribe(MediaFile(path=audio, source="s"), tmp_path)
    assert rec.kwargs["response_format"] == "verbose_json"
    assert (t.segments[0].start, t.segments[0].text) == (601.0, "Hi") and not t.approximate_timestamps


def test_openai_rejects_oversized_chunk(settings, tmp_path, monkeypatch):
    from reelscribe.errors import TranscriptionError

    big = tmp_path / "big.mp3"
    with open(big, "wb") as fh:
        fh.truncate(openai_tr.MAX_UPLOAD_BYTES + 1)
    tr = openai_tr.OpenAITranscriber(settings)
    with pytest.raises(TranscriptionError, match="25 MB"):
        tr._transcribe_chunk(big, 0.0, None)

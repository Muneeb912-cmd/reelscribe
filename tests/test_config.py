import pytest

from reelscribe.config import Settings, parse_provider_spec
from reelscribe.errors import ConfigError
from reelscribe.factory import build_llm, build_transcriber


def test_defaults_and_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("REELSCRIBE_CONFIG", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    s = Settings.load()
    assert s.provider("openai")["api_key"] == "sk-env"
    assert s.provider("anthropic")["model"] == "claude-sonnet-5-6"
    assert s.get("media.download") == "auto"


def test_file_interpolation_and_precedence(monkeypatch, tmp_path):
    monkeypatch.setenv("MY_KEY", "from-file-ref")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ambient")
    cfg = tmp_path / "c.yaml"
    cfg.write_text(
        "providers:\n  anthropic:\n    api_key: ${MY_KEY}\n    model: ${MISSING:-claude-x}\n"
        "llms: [openai]\n"
    )
    s = Settings.load(cfg, overrides={"llms": ["gemini"]})
    assert s.provider("anthropic")["api_key"] == "from-file-ref"
    assert s.provider("anthropic")["model"] == "claude-x"
    assert s.get("llms") == ["gemini"]
    assert s.redacted()["providers"]["anthropic"]["api_key"] == "***"


def test_missing_config_file(tmp_path):
    with pytest.raises(ConfigError):
        Settings.load(tmp_path / "nope.yaml")


def test_provider_spec():
    assert parse_provider_spec("openai:gpt-6.2-sol") == ("openai", "gpt-6.2-sol")
    assert parse_provider_spec("anthropic") == ("anthropic", None)
    with pytest.raises(ConfigError):
        parse_provider_spec(":x")


def test_alias_providers(settings):
    settings.data["providers"]["local-llama"] = {
        "type": "openai", "base_url": "http://localhost:11434/v1", "model": "llama3.3",
    }
    llm = build_llm("local-llama", settings)
    assert type(llm).__name__ == "OpenAILLM"
    assert llm.label == "local-llama:llama3.3" and llm._api() == "chat"
    settings.data["providers"]["groq"] = {"type": "openai", "transcription_model": "whisper-large-v3"}
    tr = build_transcriber("groq", settings)
    assert tr.name == "groq" and tr.model == "whisper-large-v3" and tr._verbose()


def test_unknown_provider(settings):
    with pytest.raises(ConfigError):
        build_llm("nope", settings)


def test_model_override(settings):
    assert build_llm("anthropic:claude-opus-5-5", settings).model == "claude-opus-5-5"
    assert build_llm("gemini", settings).model == "gemini-3.8-flash"

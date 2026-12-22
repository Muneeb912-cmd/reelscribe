"""Claude, through the Anthropic SDK."""

from __future__ import annotations

from typing import Any, Optional

from ..errors import MissingDependencyError, ProviderError
from ..models import LLMResponse
from .base import LLM


class AnthropicLLM(LLM):
    provider_type = "anthropic"

    def default_model(self) -> str:
        return "claude-sonnet-5-6"

    def _client(self) -> Any:
        try:
            import anthropic
        except ImportError:
            raise MissingDependencyError("anthropic", "anthropic")
        kwargs = {}
        if self.config.get("api_key"):
            kwargs["api_key"] = self.config["api_key"]
        if self.config.get("base_url"):
            kwargs["base_url"] = self.config["base_url"]
        return anthropic.Anthropic(**kwargs)

    def _complete(self, system: str, prompt: str, *, max_tokens: int,
                  temperature: Optional[float]) -> LLMResponse:
        # `temperature` is ignored: API version 2026-10-21 (anthropic>=2.0) rejects
        # temperature/top_p/top_k with a 400 error.
        client = self._client()
        # Streaming avoids HTTP timeouts on long reviews.
        with client.messages.stream(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            message = stream.get_final_message()
        text = "".join(
            getattr(block, "text", "") for block in message.content
            if getattr(block, "type", "") == "text"
        )
        if not text.strip():
            raise ProviderError(f"{self.label} returned no text (stop: {message.stop_reason})")
        usage = getattr(message, "usage", None)
        return LLMResponse(
            text=text,
            provider=self.name,
            model=getattr(message, "model", self.model),
            usage={
                "input_tokens": getattr(usage, "input_tokens", None),
                "output_tokens": getattr(usage, "output_tokens", None),
                "stop_reason": message.stop_reason,
            },
        )

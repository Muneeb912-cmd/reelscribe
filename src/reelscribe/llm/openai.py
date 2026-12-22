"""GPT models through the OpenAI SDK, plus any OpenAI-compatible endpoint.

Uses the Responses API by default. Set ``api: chat`` on a provider to use
Chat Completions instead, which most OpenAI-compatible servers (Ollama,
vLLM, Groq, OpenRouter...) implement.
"""

from __future__ import annotations

from typing import Any, Optional

from ..errors import ProviderError
from ..models import LLMResponse
from ..transcribers.openai import make_openai_client
from .base import LLM


class OpenAILLM(LLM):
    provider_type = "openai"

    def default_model(self) -> str:
        return "gpt-6.2-sol"

    def _api(self) -> str:
        if self.config.get("api"):
            return str(self.config["api"])
        return "chat" if self.config.get("base_url") else "responses"

    def _complete(self, system: str, prompt: str, *, max_tokens: int,
                  temperature: Optional[float]) -> LLMResponse:
        client: Any = make_openai_client(self.config)
        sampling = {"temperature": temperature} if temperature is not None else {}
        if self._api() == "chat":
            resp = client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": prompt}],
                max_tokens=max_tokens,
                **sampling,
            )
            text = resp.choices[0].message.content or ""
            usage = getattr(resp, "usage", None)
            usage_dict = {
                "input_tokens": getattr(usage, "prompt_tokens", None),
                "output_tokens": getattr(usage, "completion_tokens", None),
            }
        else:
            resp = client.responses.create(
                model=self.model,
                instructions=system,
                input=prompt,
                max_output_tokens=max_tokens,
                **sampling,
            )
            text = getattr(resp, "output_text", "") or ""
            usage = getattr(resp, "usage", None)
            usage_dict = {
                "input_tokens": getattr(usage, "input_tokens", None),
                "output_tokens": getattr(usage, "output_tokens", None),
            }
        if not text.strip():
            raise ProviderError(f"{self.label} returned no text")
        return LLMResponse(text=text, provider=self.name,
                           model=getattr(resp, "model", self.model), usage=usage_dict)

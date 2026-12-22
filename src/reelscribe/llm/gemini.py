"""Gemini models through the google-genai SDK."""

from __future__ import annotations

from typing import Optional

from ..errors import ProviderError
from ..models import LLMResponse
from ..transcribers.gemini import make_gemini_client
from .base import LLM


class GeminiLLM(LLM):
    provider_type = "gemini"

    def default_model(self) -> str:
        return "gemini-3.8-flash"

    def _complete(self, system: str, prompt: str, *, max_tokens: int,
                  temperature: Optional[float]) -> LLMResponse:
        from google.genai import types

        client = make_gemini_client(self.config)
        resp = client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                max_output_tokens=max_tokens,
                **({"temperature": temperature} if temperature is not None else {}),
            ),
        )
        text = resp.text or ""
        if not text.strip():
            raise ProviderError(f"{self.label} returned no text")
        usage = getattr(resp, "usage_metadata", None)
        return LLMResponse(
            text=text,
            provider=self.name,
            model=self.model,
            usage={
                "input_tokens": getattr(usage, "prompt_token_count", None),
                "output_tokens": getattr(usage, "candidates_token_count", None),
            },
        )

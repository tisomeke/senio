"""Generate multiple-choice questions from published discipline materials.

The generator collects text from published materials of a discipline,
asks an OpenAI-compatible provider for questions and falls back to a
local generator when the provider is unavailable. Task queues, the AI
assistant, summaries and the interactive exam UI are out of scope
(US-10).
"""

import json
from urllib import error, request

from django.conf import settings

QUESTION_COUNT = 5
OPTION_COUNT = 4
DEFAULT_TIMEOUT_SECONDS = 30.0


class ProviderError(Exception):
    """Raised when the external provider cannot produce a usable answer."""


class OpenAICompatibleProvider:
    """Minimal client for an OpenAI-compatible chat completions API."""

    def __init__(self, *, base_url, api_key, model, timeout):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.model = model or ""
        self.timeout = timeout

    @classmethod
    def from_settings(cls):
        """Build a provider from the AI_* environment settings."""
        return cls(
            base_url=settings.AI_API_BASE_URL,
            api_key=settings.AI_API_KEY,
            model=settings.AI_MODEL,
            timeout=settings.AI_TIMEOUT_SECONDS,
        )

    def complete(self, prompt):
        """Return the assistant message for a prompt.

        Raises ProviderError when the provider is not configured, times
        out, returns a transport error or answers in an unexpected shape.
        """
        if not self.base_url or not self.model:
            raise ProviderError("Провайдер ИИ не настроен.")
        payload = json.dumps(
            {
                "model": self.model,
                "temperature": 0.2,
                "messages": [{"role": "user", "content": prompt}],
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request_object = request.Request(
            f"{self.base_url}/chat/completions",
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            with request.urlopen(request_object, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except (error.URLError, TimeoutError, OSError) as exc:
            raise ProviderError("Провайдер ИИ недоступен.") from exc
        try:
            data = json.loads(body)
            return data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("Некорректный ответ провайдера.") from exc

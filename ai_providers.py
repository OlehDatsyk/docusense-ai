"""
DocuSense AI - AI provider abstraction
------------------------------------------
A small, dependency-light abstraction over three AI providers, talking to
each one's REST API directly via httpx (rather than pulling in three
separate heavyweight SDKs). Every provider exposes the same interface:

    class AIProvider:
        name: str
        configured: bool
        def complete(system_prompt, user_prompt, json_mode) -> ProviderResponse
        def test() -> ProviderResponse

ai_router.py builds on top of this to add the Automatic fallback chain,
logging, and structured-output validation.

SECURITY NOTE: API keys are read once from environment variables (via
config.settings) and are never written to logs, never included in any
response body, and never sent to the frontend.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from config import settings

REQUEST_TIMEOUT = settings.AI_TIMEOUT_SECONDS

PROVIDER_LABELS = {"openai": "OpenAI", "anthropic": "Claude", "gemini": "Gemini"}


@dataclass
class ProviderResponse:
    success: bool
    text: str = ""
    error: str = ""
    error_kind: str = ""  # missing_key | invalid_key | quota | rate_limit | timeout | network | malformed | unavailable
    latency_ms: int = 0


class BaseProvider:
    name = "base"

    def __init__(self, api_key: str | None, model: str):
        self.api_key = api_key
        self.model = model

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _no_key_response(self) -> ProviderResponse:
        return ProviderResponse(
            success=False,
            error=f"{PROVIDER_LABELS.get(self.name, self.name)} is not configured (no API key set).",
            error_kind="missing_key",
        )

    def complete(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> ProviderResponse:
        raise NotImplementedError

    def test(self) -> ProviderResponse:
        if not self.configured:
            return self._no_key_response()
        return self.complete(
            "You are a health-check responder. Reply ONLY with the JSON object {\"status\": \"ok\"}.",
            "Respond now.",
            json_mode=True,
        )

    @staticmethod
    def _classify_http_error(status_code: int, body_text: str) -> str:
        if status_code == 401 or status_code == 403:
            return "invalid_key"
        if status_code == 429:
            low = body_text.lower()
            return "quota" if "quota" in low or "billing" in low else "rate_limit"
        if status_code == 404:
            return "unavailable"
        if 500 <= status_code < 600:
            return "unavailable"
        return "malformed"


class OpenAIProvider(BaseProvider):
    name = "openai"

    def complete(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> ProviderResponse:
        if not self.configured:
            return self._no_key_response()

        started = time.monotonic()
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 2000,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        try:
            with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
                resp = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.TimeoutException:
            return ProviderResponse(success=False, error="OpenAI request timed out.", error_kind="timeout",
                                     latency_ms=self._elapsed(started))
        except httpx.RequestError as exc:
            return ProviderResponse(success=False, error=f"Network error contacting OpenAI: {exc}",
                                     error_kind="network", latency_ms=self._elapsed(started))

        latency = self._elapsed(started)
        if resp.status_code != 200:
            kind = self._classify_http_error(resp.status_code, resp.text)
            return ProviderResponse(success=False, error=f"OpenAI error ({resp.status_code}).",
                                     error_kind=kind, latency_ms=latency)
        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as exc:
            return ProviderResponse(success=False, error=f"OpenAI returned an unexpected response shape: {exc}",
                                     error_kind="malformed", latency_ms=latency)

        return ProviderResponse(success=True, text=text, latency_ms=latency)

    @staticmethod
    def _elapsed(started: float) -> int:
        return int((time.monotonic() - started) * 1000)


class AnthropicProvider(BaseProvider):
    name = "anthropic"

    def complete(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> ProviderResponse:
        if not self.configured:
            return self._no_key_response()

        started = time.monotonic()
        full_system = system_prompt
        if json_mode:
            full_system += "\n\nRespond ONLY with a single valid JSON object. No markdown, no commentary."

        payload = {
            "model": self.model,
            "max_tokens": 2000,
            "system": full_system,
            "messages": [{"role": "user", "content": user_prompt}],
            "temperature": 0.2,
        }

        try:
            with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
                resp = client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json=payload,
                )
        except httpx.TimeoutException:
            return ProviderResponse(success=False, error="Claude request timed out.", error_kind="timeout",
                                     latency_ms=self._elapsed(started))
        except httpx.RequestError as exc:
            return ProviderResponse(success=False, error=f"Network error contacting Claude: {exc}",
                                     error_kind="network", latency_ms=self._elapsed(started))

        latency = self._elapsed(started)
        if resp.status_code != 200:
            kind = self._classify_http_error(resp.status_code, resp.text)
            return ProviderResponse(success=False, error=f"Claude error ({resp.status_code}).",
                                     error_kind=kind, latency_ms=latency)
        try:
            data = resp.json()
            text = "".join(block.get("text", "") for block in data.get("content", []))
            if not text:
                raise KeyError("content")
        except (KeyError, ValueError) as exc:
            return ProviderResponse(success=False, error=f"Claude returned an unexpected response shape: {exc}",
                                     error_kind="malformed", latency_ms=latency)

        return ProviderResponse(success=True, text=text, latency_ms=latency)

    @staticmethod
    def _elapsed(started: float) -> int:
        return int((time.monotonic() - started) * 1000)


class GeminiProvider(BaseProvider):
    name = "gemini"

    def complete(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> ProviderResponse:
        if not self.configured:
            return self._no_key_response()

        started = time.monotonic()
        generation_config = {"temperature": 0.2, "maxOutputTokens": 2000}
        if json_mode:
            generation_config["responseMimeType"] = "application/json"

        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": generation_config,
        }

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )

        try:
            with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
                resp = client.post(url, json=payload, headers={"Content-Type": "application/json"})
        except httpx.TimeoutException:
            return ProviderResponse(success=False, error="Gemini request timed out.", error_kind="timeout",
                                     latency_ms=self._elapsed(started))
        except httpx.RequestError as exc:
            return ProviderResponse(success=False, error=f"Network error contacting Gemini: {exc}",
                                     error_kind="network", latency_ms=self._elapsed(started))

        latency = self._elapsed(started)
        if resp.status_code != 200:
            kind = self._classify_http_error(resp.status_code, resp.text)
            return ProviderResponse(success=False, error=f"Gemini error ({resp.status_code}).",
                                     error_kind=kind, latency_ms=latency)
        try:
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                block_reason = (data.get("promptFeedback") or {}).get("blockReason")
                return ProviderResponse(
                    success=False,
                    error=f"Gemini returned no candidates{f' (blocked: {block_reason})' if block_reason else ''}.",
                    error_kind="malformed", latency_ms=latency,
                )
            parts = candidates[0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
            if not text:
                raise KeyError("text")
        except (KeyError, IndexError, ValueError) as exc:
            return ProviderResponse(success=False, error=f"Gemini returned an unexpected response shape: {exc}",
                                     error_kind="malformed", latency_ms=latency)

        return ProviderResponse(success=True, text=text, latency_ms=latency)

    @staticmethod
    def _elapsed(started: float) -> int:
        return int((time.monotonic() - started) * 1000)


def build_providers() -> dict[str, BaseProvider]:
    return {
        "openai": OpenAIProvider(settings.OPENAI_API_KEY, settings.OPENAI_MODEL),
        "anthropic": AnthropicProvider(settings.ANTHROPIC_API_KEY, settings.ANTHROPIC_MODEL),
        "gemini": GeminiProvider(settings.GEMINI_API_KEY, settings.GEMINI_MODEL),
    }

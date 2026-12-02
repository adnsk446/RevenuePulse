"""Centralized Google Gemini API service using the official google-genai SDK."""

import json
import time
from dataclasses import dataclass
from typing import TypeVar

from google.genai import types
from google.genai.errors import APIError
from pydantic import BaseModel

from backend.app.config import get_settings
from backend.app.utils.logging import get_logger

logger = get_logger("services.llm")

TModel = TypeVar("TModel", bound=BaseModel)

FALLBACK_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-flash-latest",
)

# Short-lived in-process cooldown (epoch seconds) for models that returned 429/404
_MODEL_COOLDOWN_UNTIL: dict[str, float] = {}
_QUOTA_COOLDOWN_SECONDS = 300.0


@dataclass
class LLMResponse:
    """Structured outcome from an LLM invocation."""

    ok: bool
    text: str = ""
    model: str = ""
    error: str | None = None
    attempts: int = 0


def _is_non_retryable_error(exc: Exception) -> tuple[bool, bool]:
    """Return (is_permanent, is_quota_or_unavailable_model)."""
    if isinstance(exc, APIError):
        code = getattr(exc, "code", None)
        if code in (400, 401, 403):
            return True, False
        if code in (404, 429, 503):
            return True, True
    msg = str(exc).upper()
    if (
        "429" in msg
        or "RESOURCE_EXHAUSTED" in msg
        or "404" in msg
        or "NOT_FOUND" in msg
        or "503" in msg
        or "UNAVAILABLE" in msg
    ):
        return True, True
    if "401" in msg or "403" in msg or "API_KEY_INVALID" in msg:
        return True, False
    return False, False


class GeminiService:
    """Wrapper around `google-genai` with strict HTTP timeouts, smart model fallback, and bounded retries."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._client = None
        self._client_timeout_s: int | None = None

    @property
    def is_configured(self) -> bool:
        return self._settings.has_gemini_key

    @property
    def model_name(self) -> str:
        return self._settings.gemini_model

    def _get_client(self):
        if not self.is_configured:
            return None
        timeout_s = self._settings.llm_timeout_seconds
        if self._client is None or self._client_timeout_s != timeout_s:
            from google import genai

            self._client = genai.Client(
                api_key=self._settings.gemini_api_key.strip(),
                http_options=types.HttpOptions(timeout=timeout_s * 1000),
            )
            self._client_timeout_s = timeout_s
        return self._client

    def _candidate_models(self) -> list[str]:
        now = time.time()
        ordered = [self.model_name] + [m for m in FALLBACK_GEMINI_MODELS if m != self.model_name]
        available = [m for m in ordered if _MODEL_COOLDOWN_UNTIL.get(m, 0.0) <= now]
        return available or [self.model_name]

    def _call_generate_content(
        self,
        model: str,
        prompt: str,
        *,
        system_instruction: str | None = None,
        response_mime_type: str | None = None,
    ) -> str:
        client = self._get_client()
        if client is None:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        cfg_kwargs: dict = {"temperature": 0.1}
        if system_instruction:
            cfg_kwargs["system_instruction"] = system_instruction
        if response_mime_type:
            cfg_kwargs["response_mime_type"] = response_mime_type

        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
        text = getattr(resp, "text", None)
        if not text:
            raise RuntimeError(f"Gemini model '{model}' returned empty text.")
        return str(text).strip()

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        response_mime_type: str | None = None,
    ) -> LLMResponse:
        """Invoke Gemini with bounded retries on transient errors and instant fallback on quota/429."""
        if not self.is_configured:
            return LLMResponse(
                ok=False,
                model=self.model_name,
                error="Gemini API key is not configured (GEMINI_API_KEY is empty). Running deterministic analytics mode.",
                attempts=0,
            )

        max_transient_attempts = 1 + self._settings.llm_max_retries
        last_err = "Unknown LLM error"
        total_attempts = 0

        for candidate_model in self._candidate_models():
            for attempt in range(1, max_transient_attempts + 1):
                total_attempts += 1
                try:
                    output = self._call_generate_content(
                        candidate_model,
                        prompt,
                        system_instruction=system_instruction,
                        response_mime_type=response_mime_type,
                    )
                    if candidate_model != self.model_name:
                        logger.info(
                            "Gemini succeeded via fallback model %s (primary %s unavailable/rate-limited)",
                            candidate_model,
                            self.model_name,
                        )
                    return LLMResponse(
                        ok=True,
                        text=output,
                        model=candidate_model,
                        attempts=total_attempts,
                    )
                except Exception as exc:
                    last_err = f"{type(exc).__name__}: {exc}"
                    is_perm, try_next_model = _is_non_retryable_error(exc)
                    logger.warning(
                        "Gemini %s attempt %d/%d failed: %s",
                        candidate_model,
                        attempt,
                        max_transient_attempts,
                        last_err[:240],
                    )
                    if try_next_model:
                        _MODEL_COOLDOWN_UNTIL[candidate_model] = time.time() + _QUOTA_COOLDOWN_SECONDS
                        break  # Immediately try fallback model instead of retrying 429/404
                    if is_perm:
                        return LLMResponse(
                            ok=False,
                            model=candidate_model,
                            error=last_err,
                            attempts=total_attempts,
                        )
                    if attempt < max_transient_attempts:
                        time.sleep(min(2 ** (attempt - 1), 3))

        return LLMResponse(
            ok=False,
            model=self.model_name,
            error=last_err,
            attempts=total_attempts,
        )

    def generate_json(
        self,
        prompt: str,
        schema_cls: type[TModel],
        *,
        system_instruction: str | None = None,
    ) -> tuple[TModel | None, LLMResponse]:
        """Request JSON conforming to `schema_cls` and parse/validate it safely."""
        schema_hint = json.dumps(schema_cls.model_json_schema(), indent=2)
        strict_prompt = (
            f"{prompt}\n\n"
            f"Return ONLY valid JSON (no markdown fences) matching this JSON Schema:\n{schema_hint}"
        )
        resp = self.generate_text(
            strict_prompt,
            system_instruction=system_instruction,
            response_mime_type="application/json",
        )
        if not resp.ok:
            return None, resp

        raw = resp.text.strip()
        if raw.startswith("```"):
            lines = [ln for ln in raw.splitlines() if not ln.strip().startswith("```")]
            raw = "\n".join(lines).strip()

        try:
            parsed = schema_cls.model_validate_json(raw)
            return parsed, resp
        except Exception as exc:
            logger.warning("Failed to parse structured JSON from Gemini: %s", exc)
            return None, LLMResponse(
                ok=False,
                model=resp.model,
                error=f"Invalid structured JSON output: {exc}",
                attempts=resp.attempts,
            )


_llm_singleton: GeminiService | None = None


def get_llm_service() -> GeminiService:
    global _llm_singleton
    if _llm_singleton is None:
        _llm_singleton = GeminiService()
    return _llm_singleton

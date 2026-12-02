"""Centralized Google Gemini API service using the official google-genai SDK."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel

from backend.app.config import get_settings
from backend.app.utils.logging import get_logger

logger = get_logger("services.llm")

TModel = TypeVar("TModel", bound=BaseModel)


@dataclass
class LLMResponse:
    """Structured outcome from an LLM invocation."""

    ok: bool
    text: str = ""
    model: str = ""
    error: str | None = None
    attempts: int = 0


class GeminiService:
    """Wrapper around `google-genai` with timeouts, bounded retries, and safe fallback."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._client = None

    @property
    def is_configured(self) -> bool:
        return self._settings.has_gemini_key

    @property
    def model_name(self) -> str:
        return self._settings.gemini_model

    def _get_client(self):
        if not self.is_configured:
            return None
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self._settings.gemini_api_key.strip())
        return self._client

    def _call_interactions(self, prompt: str, system_instruction: str | None = None) -> str:
        client = self._get_client()
        if client is None:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        kwargs: dict = {
            "model": self.model_name,
            "input": prompt,
            "store": False,
        }
        if system_instruction:
            kwargs["system_instruction"] = system_instruction

        interaction = client.interactions.create(**kwargs)
        text = getattr(interaction, "output_text", None)
        if text is None:
            raise RuntimeError("Gemini interaction returned empty output_text.")
        return str(text).strip()

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
    ) -> LLMResponse:
        """Invoke Gemini with bounded exponential backoff and request timeout."""
        if not self.is_configured:
            return LLMResponse(
                ok=False,
                model=self.model_name,
                error="Gemini API key is not configured (GEMINI_API_KEY is empty). Running deterministic analytics mode.",
                attempts=0,
            )

        max_attempts = 1 + self._settings.llm_max_retries
        timeout_s = self._settings.llm_timeout_seconds
        last_err: str = "Unknown LLM error"

        for attempt in range(1, max_attempts + 1):
            try:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    fut = pool.submit(self._call_interactions, prompt, system_instruction)
                    output = fut.result(timeout=timeout_s)
                return LLMResponse(
                    ok=True,
                    text=output,
                    model=self.model_name,
                    attempts=attempt,
                )
            except FuturesTimeout:
                last_err = f"Gemini request timed out after {timeout_s}s"
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"

            logger.warning("Gemini attempt %d/%d failed: %s", attempt, max_attempts, last_err)
            if attempt < max_attempts:
                time.sleep(min(2 ** (attempt - 1), 4))

        return LLMResponse(
            ok=False,
            model=self.model_name,
            error=last_err,
            attempts=max_attempts,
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
        resp = self.generate_text(strict_prompt, system_instruction=system_instruction)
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

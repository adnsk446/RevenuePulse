"""Unit tests for GeminiService fast-fail quota fallback and retry behavior."""

from google.genai.errors import ClientError, ServerError

from backend.app.services import llm_service
from backend.app.services.llm_service import GeminiService


def test_llm_service_falls_back_immediately_on_429(monkeypatch):
    llm_service._MODEL_COOLDOWN_UNTIL.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    from backend.app.config import get_settings

    get_settings.cache_clear()
    svc = GeminiService()

    calls: list[str] = []

    def fake_call(model: str, prompt: str, *, system_instruction=None, response_mime_type=None) -> str:
        calls.append(model)
        if model == "gemini-3.8-flash":
            raise ClientError(429, {"error": {"code": 429, "message": "RESOURCE_EXHAUSTED"}})
        return "OK"

    monkeypatch.setattr(svc, "_call_generate_content", fake_call)
    resp = svc.generate_text("Say OK")
    assert resp.ok is True
    assert resp.text == "OK"
    assert resp.model == "gemini-3.5-flash-lite"
    # Must NOT retry 429 three times on exhausted model
    assert calls == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    # Exhausted model should be in cooldown on next call
    assert "gemini-3.8-flash" not in svc._candidate_models()
    get_settings.cache_clear()


def test_llm_service_falls_back_immediately_on_503(monkeypatch):
    llm_service._MODEL_COOLDOWN_UNTIL.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    from backend.app.config import get_settings

    get_settings.cache_clear()
    svc = GeminiService()

    calls: list[str] = []

    def fake_call(model: str, prompt: str, *, system_instruction=None, response_mime_type=None) -> str:
        calls.append(model)
        if model == "gemini-3.8-flash":
            raise ServerError(503, {"error": {"code": 503, "message": "UNAVAILABLE"}})
        return "OK"

    monkeypatch.setattr(svc, "_call_generate_content", fake_call)
    resp = svc.generate_text("Say OK")
    assert resp.ok is True
    assert resp.model == "gemini-3.5-flash-lite"
    assert calls == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    assert "gemini-3.8-flash" not in svc._candidate_models()
    get_settings.cache_clear()


def test_llm_service_returns_clear_error_without_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from backend.app.config import get_settings

    get_settings.cache_clear()
    svc = GeminiService()
    resp = svc.generate_text("Hello")
    assert resp.ok is False
    assert "not configured" in (resp.error or "").lower()
    get_settings.cache_clear()

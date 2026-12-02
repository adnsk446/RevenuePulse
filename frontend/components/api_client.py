"""HTTP client for communicating exclusively with the FastAPI backend."""

import os
from typing import Any

import httpx


class BackendClientError(Exception):
    """Raised when the FastAPI backend returns an error or is unreachable."""


def get_backend_url() -> str:
    return os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


def _request(method: str, path: str, *, timeout: float = 60.0, **kwargs: Any) -> Any:
    url = f"{get_backend_url()}{path}"
    http_timeout = httpx.Timeout(connect=5.0, read=timeout, write=30.0, pool=10.0)
    try:
        with httpx.Client(timeout=http_timeout, trust_env=False) as client:
            resp = client.request(method, url, **kwargs)
        if resp.status_code >= 400:
            try:
                err_body = resp.json()
                msg = err_body.get("message") or err_body.get("detail") or resp.text
            except Exception:
                msg = resp.text
            raise BackendClientError(f"API {resp.status_code}: {msg}")
        return resp
    except httpx.ReadTimeout as exc:
        raise BackendClientError(
            f"FastAPI backend at {get_backend_url()} is reachable, but '{path}' timed out after {timeout:.0f}s."
        ) from exc
    except httpx.ConnectTimeout as exc:
        raise BackendClientError(
            f"Timed out connecting to FastAPI backend at {get_backend_url()}. Ensure FastAPI is running."
        ) from exc
    except httpx.RequestError as exc:
        raise BackendClientError(
            f"Cannot connect to FastAPI backend at {get_backend_url()}: {exc}"
        ) from exc


def fetch_health() -> dict[str, Any]:
    return _request("GET", "/api/health", timeout=8.0).json()


def fetch_overview(start_date: str | None = None, end_date: str | None = None) -> dict[str, Any]:
    params = {k: v for k, v in {"start_date": start_date, "end_date": end_date}.items() if v}
    return _request("GET", "/api/analytics/overview", params=params).json()


def fetch_revenue(
    granularity: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {"granularity": granularity}
    if start_date:
        params["start_date"] = start_date
    if end_date:
        params["end_date"] = end_date
    return _request("GET", "/api/analytics/revenue", params=params).json()


def fetch_products(
    limit: int = 15,
    category: str | None = None,
    compare: list[str] | None = None,
) -> dict[str, Any]:
    params: list[tuple[str, str]] = [("limit", str(limit))]
    if category:
        params.append(("category", category))
    if compare:
        for c in compare:
            params.append(("compare", c))
    return _request("GET", "/api/analytics/products", params=params).json()


def fetch_customers() -> dict[str, Any]:
    return _request("GET", "/api/analytics/customers").json()


def fetch_regions() -> dict[str, Any]:
    return _request("GET", "/api/analytics/regions").json()


def fetch_profit() -> dict[str, Any]:
    return _request("GET", "/api/analytics/profit").json()


def fetch_anomalies(severity: str | None = None, limit: int = 100) -> dict[str, Any]:
    params: dict[str, Any] = {"limit": limit}
    if severity and severity != "All":
        params["severity"] = severity.lower()
    return _request("GET", "/api/anomalies", params=params).json()


def run_anomaly_scan(zscore_threshold: float = 2.5, contamination: float = 0.05) -> dict[str, Any]:
    return _request(
        "POST",
        "/api/anomalies/detect",
        json={
            "zscore_threshold": zscore_threshold,
            "contamination": contamination,
            "persist": True,
        },
        timeout=60.0,
    ).json()


def fetch_anomaly_evaluation() -> dict[str, Any]:
    return _request("GET", "/api/anomalies/evaluate", timeout=20.0).json()


def post_chat(question: str, conversation_id: str) -> dict[str, Any]:
    return _request(
        "POST",
        "/api/chat",
        json={"question": question, "conversation_id": conversation_id},
        timeout=120.0,
    ).json()


def fetch_reports() -> dict[str, Any]:
    return _request("GET", "/api/reports").json()


def generate_report(
    title: str,
    start_date: str | None = None,
    end_date: str | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    return _request(
        "POST",
        "/api/reports/generate",
        json={
            "title": title,
            "start_date": start_date,
            "end_date": end_date,
            "use_llm": use_llm,
        },
        timeout=120.0,
    ).json()


def download_report_bytes(report_id: str) -> bytes:
    resp = _request("GET", f"/api/reports/{report_id}/download", timeout=30.0)
    return resp.content

"""Integration and API tests for FastAPI endpoints, LangGraph agents, and PDF reporting."""

from pathlib import Path

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy import create_engine

from backend.app.api.dependencies import get_agent_workflow, get_ro_engine, get_rw_engine
from backend.app.config import get_settings
from backend.app.etl.pipeline import run_etl_pipeline
from backend.app.graph.workflow import compile_workflow
from backend.app.main import create_app
from backend.tests.test_etl_and_analytics import _write_controlled_olist_csvs


def _build_test_client(tmp_path: Path, monkeypatch) -> TestClient:
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    reports_dir = tmp_path / "reports"
    db_path = tmp_path / "api_test.db"

    _write_controlled_olist_csvs(raw_dir)
    monkeypatch.setenv("REPORTS_DIR", str(reports_dir))
    monkeypatch.setenv("GEMINI_API_KEY", "")  # Test deterministic fallback mode safely
    get_settings.cache_clear()

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    run_etl_pipeline(source_dir=raw_dir, processed_dir=proc_dir, engine=engine)

    workflow = compile_workflow(engine=engine, checkpointer=MemorySaver())
    app = create_app()
    app.dependency_overrides[get_rw_engine] = lambda: engine
    app.dependency_overrides[get_ro_engine] = lambda: engine
    app.dependency_overrides[get_agent_workflow] = lambda: workflow
    return TestClient(app)


def test_api_endpoints_and_multi_agent_workflow(tmp_path: Path, monkeypatch):
    client = _build_test_client(tmp_path, monkeypatch)

    # 1. Health check
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["app_name"] == "RevenuePulse"

    # 2. Analytics endpoints
    ov = client.get("/api/analytics/overview")
    assert ov.status_code == 200
    assert ov.json()["total_revenue"] == 410.0

    rev = client.get("/api/analytics/revenue?granularity=month")
    assert rev.status_code == 200
    assert len(rev.json()["periods"]) == 2

    prod = client.get("/api/analytics/products?compare=electronics&compare=health_beauty")
    assert prod.status_code == 200
    assert len(prod.json()["comparison"]["matched"]) == 2

    cust = client.get("/api/analytics/customers")
    assert cust.status_code == 200
    assert cust.json()["repeat_customers"] == 1

    reg = client.get("/api/analytics/regions")
    assert reg.status_code == 200
    assert reg.json()["by_state"][0]["state"] == "SP"

    prof = client.get("/api/analytics/profit")
    assert prof.status_code == 200
    assert prof.json()["cost_data_available"] is False

    # 3. Anomaly detection endpoints
    det = client.post("/api/anomalies/detect", json={"persist": True})
    assert det.status_code == 200
    anom_list = client.get("/api/anomalies")
    assert anom_list.status_code == 200
    eval_res = client.get("/api/anomalies/evaluate")
    assert eval_res.status_code == 200
    assert "combined_ensemble" in eval_res.json()

    # 4. Multi-agent Chat workflow tests (including follow-up memory & SQL security)
    # 4a. Simple revenue metric
    c1 = client.post("/api/chat", json={"question": "What is our total revenue?", "conversation_id": "t1"})
    assert c1.status_code == 200
    assert "data_analyst" in c1.json()["executed_agents"]
    assert "410.00" in c1.json()["answer"]

    # 4b. Multi-turn follow-up context: Ask about electronics, then "Compare it with health_beauty"
    c2_a = client.post(
        "/api/chat",
        json={"question": "How much revenue did electronics generate?", "conversation_id": "conv_followup"},
    )
    assert c2_a.status_code == 200
    assert "electronics" in c2_a.json()["active_filters"].get("last_categories", [])

    c2_b = client.post(
        "/api/chat",
        json={"question": "Compare it with health_beauty", "conversation_id": "conv_followup"},
    )
    assert c2_b.status_code == 200
    b_body = c2_b.json()
    assert b_body["executed_agents"] == ["data_analyst", "bi"]
    matched_names = {m["category_name"] for m in b_body["analytics_results"]["category_comparison"]["matched"]}
    assert matched_names == {"electronics", "health_beauty"}

    # 4c. Anomaly investigation
    c3 = client.post(
        "/api/chat",
        json={"question": "Why did revenue decrease or show unusual patterns?", "conversation_id": "t3"},
    )
    assert c3.status_code == 200
    assert set(["data_analyst", "anomaly", "bi"]).issubset(set(c3.json()["executed_agents"]))

    # 4d. Security policy rejection
    c4 = client.post("/api/chat", json={"question": "DROP TABLE orders;", "conversation_id": "t4"})
    assert c4.status_code == 200
    assert c4.json()["intent"] == "unsupported"
    assert "Security Policy Rejection" in c4.json()["answer"]

    # 5. Automated PDF Report Generation & Download (both via chat agent & direct endpoint)
    c5 = client.post(
        "/api/chat",
        json={"question": "Generate a monthly business report", "conversation_id": "t5"},
    )
    assert c5.status_code == 200
    assert "reporting" in c5.json()["executed_agents"]
    rep_id = c5.json()["report_metadata"]["report_id"]

    dl = client.get(f"/api/reports/{rep_id}/download")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/pdf"
    assert dl.content.startswith(b"%PDF-")

    rep_gen = client.post("/api/reports/generate", json={"title": "Q1 Executive Summary", "use_llm": False})
    assert rep_gen.status_code == 200
    rep_list = client.get("/api/reports")
    assert rep_list.status_code == 200
    assert rep_list.json()["count"] >= 2

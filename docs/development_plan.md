# RevenuePulse – Development Plan & Milestones

## Implementation Sequence (Dependency Order)

| Phase | Milestone | Key Deliverables | Dependencies |
|---|---|---|---|
| **1** | Workspace Audit & Architecture | `docs/architecture.md`, `docs/development_plan.md`, `.env.example`, `.gitignore`, `requirements.txt` | None |
| **2** | Dataset Selection & Exploration | Raw Olist CSVs in `data/raw/`, reusable EDA script & `notebooks/data_exploration.ipynb`, sample subset in `data/sample/` | Phase 1 |
| **3** | PostgreSQL Schema & Migrations | `database/schema.sql`, `database/views.sql`, `database/seed.sql`, SQLAlchemy models, Alembic setup | Phase 2 |
| **4** | Python ETL Pipeline | `backend/app/etl/{extraction,validation,transformation,loading,pipeline}.py` + ETL unit tests | Phase 2, 3 |
| **5** | SQL & Python Analytics Engine | Reusable SQL queries, `backend/app/analytics/{revenue,product,customer,profit}_analysis.py`, verification tests | Phase 3, 4 |
| **6** | ML Anomaly Detection Engine | `backend/app/anomaly_detection/{statistical,isolation_forest,anomaly_service,evaluation}.py` + `notebooks/anomaly_experiments.ipynb` | Phase 5 |
| **7** | Gemini LLM Service | `backend/app/services/llm_service.py` with `google-genai`, retries, timeouts, deterministic fallback | Phase 1 |
| **8** | SQL Security & Agent Tools | `backend/app/utils/validators.py`, `backend/app/tools/{sql,revenue,product,customer,visualization}_tools.py` | Phase 3, 5, 6 |
| **9** | LangGraph Multi-Agent System | `backend/app/agents/*` (4 agents + supervisor), `backend/app/graph/{state,nodes,workflow}.py`, PG checkpointer | Phase 6, 7, 8 |
| **10** | Automated PDF Reporting | `backend/app/services/{chart_service,report_service}.py` (ReportLab + Matplotlib/Plotly) | Phase 5, 6 |
| **11** | FastAPI Backend | `backend/app/main.py`, `api/routes/{chat,analytics,anomalies,reports}.py`, Pydantic schemas, API tests | Phase 5–10 |
| **12** | Streamlit Frontend | `frontend/app.py`, `pages/*`, `components/*` consuming FastAPI REST endpoints | Phase 11 |
| **13** | Power BI Integration Prep | `powerbi/` DAX measures, star-schema connection guide, PostgreSQL BI views | Phase 3 |
| **14** | Full Verification & Documentation | Ruff lint, `pytest` suite (unit/DB/API/agent/E2E), live runtime checks, `README.md`, `docs/api_documentation.md`, `docs/database_design.md` | All |

## Cross-File Consistency Rules
Every schema, metric, endpoint, agent state, or configuration change triggers an immediate inspection and update of all downstream consumers (models, repositories, analytics, tools, schemas, routes, frontend, tests, and docs).

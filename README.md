# RevenuePulse – Agentic Business Intelligence & Revenue Intelligence Platform

RevenuePulse is an end-to-end, database-first Business Intelligence platform combining Python data engineering, PostgreSQL analytics, statistical & Scikit-learn anomaly detection, LangGraph multi-agent orchestration, Google Gemini integration, FastAPI, ReportLab PDF reporting, Power BI star-schema views, and an interactive Streamlit frontend.

---

## 1. Core Architectural Principle

**The database and deterministic analytics engine are the single source of truth.**
- All SQL, Pandas/NumPy, and ML anomaly detection features work **100% independently of Gemini and LangGraph**.
- AI agents orchestrate, query, interpret, and summarize **verified database results**—never fabricating business metrics or equating revenue with profit when product COGS is absent.
- When `GEMINI_API_KEY` is unavailable or fails, the application transparently falls back to deterministic analytical responses without breaking dashboards, APIs, or PDF reports.

---

## 2. Main Features

- **Reusable Python ETL Pipeline (`backend/app/etl/`)**: Extracts, validates, cleans, normalizes, and atomically loads Olist e-commerce CSVs (`99,441` orders, `112,650` order items, `103,886` payments, `99,224` reviews, `32,951` products, `3,095` sellers) with quarantined/rejected row tracking and idempotent reruns.
- **Normalized PostgreSQL Schema & Views (`database/`)**: Normalized relational tables, indexes, constraints, Alembic migrations, analytical views (`vw_*`), and Power BI star-schema views (`fact_sales`, `dim_*`).
- **Deterministic SQL & Python Analytics (`backend/app/analytics/`)**: Revenue trends (day/month/quarter/year, MoM growth, running totals, moving averages), product & category performance, category comparisons, customer RFM & CLV analysis, regional logistics & growth, and strict profitability safeguards.
- **Statistical & ML Anomaly Detection (`backend/app/anomaly_detection/`)**: Rolling Z-score, period-over-period shifts, and Scikit-learn `IsolationForest` with severity classification (`low`, `medium`, `high`, `critical`), PostgreSQL persistence, and synthetic benchmark evaluation (`Precision`, `Recall`, `F1`, `FPR`).
- **LangGraph Multi-Agent Workflow (`backend/app/agents/`, `backend/app/graph/`)**:
  - **Supervisor Agent**: Intent detection, security screening, conversation follow-up resolution, conditional multi-agent routing.
  - **Data Analyst Agent**: Schema inspection & validated read-only SQL/analytical tool execution.
  - **Anomaly Detection Agent**: Historical metric retrieval, statistical/ML anomaly inspection, correlation-vs-causation distinction.
  - **Business Intelligence Agent**: Category/regional comparisons, trend interpretation, evidence-backed recommendations.
  - **Reporting Agent**: Consolidates findings and builds downloadable ReportLab PDF reports.
- **SQL Security Controls (`backend/app/utils/validators.py`)**: Dedicated read-only engine (`READONLY_DATABASE_URL`, `SET TRANSACTION READ ONLY`, `statement_timeout`), `SELECT`/CTE-only parsing, table/view allowlists, comment stripping, system-function blocklists, and row limits.
- **FastAPI Backend (`backend/app/main.py`)**: REST API with Pydantic v2 validation, dependency injection, request-ID tracing, secret-redacting structured logs, and centralized error handling.
- **Interactive Streamlit Frontend (`frontend/app.py`)**: Executive Dashboard, AI Business Assistant, Anomaly Monitoring, Deep-Dive Business Analytics, and PDF Reports—communicating exclusively via FastAPI HTTP endpoints.
- **Automated PDF Reporting (`backend/app/services/report_service.py`)**: ReportLab PDFs with Matplotlib charts, KPI/category/regional/RFM/anomaly tables, and deterministic or Gemini-assisted executive summaries.
- **Power BI Integration Prep (`powerbi/`)**: Star-schema views in `database/views.sql`, DAX measure definitions in [powerbi/dax_measures.dax](powerbi/dax_measures.dax), and setup guide in [powerbi/README.md](powerbi/README.md).

---

## 3. Project Structure

```text
RevenuePulse/
├── alembic/                    # Database migrations
├── backend/
│   ├── app/
│   │   ├── agents/             # Supervisor, Data Analyst, Anomaly, BI, Reporting agents
│   │   ├── analytics/          # SQL queries + Revenue, Product, Customer, Profit modules
│   │   ├── anomaly_detection/  # Z-score, Isolation Forest, Service, Synthetic Evaluation
│   │   ├── api/routes/         # FastAPI routes (chat, analytics, anomalies, reports)
│   │   ├── database/           # Engines, ORM models, repositories
│   │   ├── etl/                # Extraction, Validation, Transformation, Loading, Exploration
│   │   ├── graph/              # LangGraph StateGraph, state, nodes, checkpointer
│   │   ├── schemas/            # Pydantic request & response models
│   │   ├── services/           # Gemini LLM service, Chart service, ReportLab PDF service
│   │   ├── tools/              # Safe SQL, revenue, product, customer, visualization tools
│   │   ├── utils/              # Logging, error handlers, SQL security validator
│   │   ├── config.py
│   │   └── main.py
│   ├── tests/                  # Unit, ETL, DB, Anomaly, API, and Agent tests
│   └── requirements.txt
├── data/
│   ├── raw/                    # Raw Olist CSV files
│   ├── processed/              # Cleaned CSVs + etl_validation_report.json
│   └── sample/                 # 1,500-order referentially consistent subset
├── database/
│   ├── schema.sql
│   ├── views.sql
│   └── seed.sql
├── docs/
│   ├── architecture.md
│   ├── development_plan.md
│   ├── database_design.md
│   └── api_documentation.md
├── frontend/
│   ├── app.py
│   ├── components/
│   └── pages/
├── notebooks/
│   ├── data_exploration.ipynb
│   └── anomaly_experiments.ipynb
├── powerbi/
│   ├── README.md
│   └── dax_measures.dax
├── reports/                    # Generated PDF reports
├── .env.example
├── alembic.ini
├── pyproject.toml
├── requirements.txt
├── run.py
└── start.ps1
```

---

## 4. Dataset Information

RevenuePulse uses the **Olist Brazilian E-Commerce Public Dataset** (`data/raw/`), spanning `2016-09-04` to `2018-10-17`:
- `99,441` orders (`98,199` non-canceled/non-unavailable recognized orders)
- `112,650` order items (`BRL 15,740,216.93` gross GMV = `BRL 13,494,400.74` item revenue + `BRL 2,245,816.19` freight)
- `94,983` unique customers (`99,441` order-level customer IDs)
- `32,951` products across `74` normalized categories, `3,095` sellers, `103,886` payments, `99,224` reviews
- **Important Metric Note**: Olist does not provide product cost (`unit_cost`) or discount columns. Therefore `products.unit_cost` is `NULL`, and RevenuePulse never presents revenue as profit.

---

## 5. Setup & Installation

### 5.1 Virtual Environment & Dependencies
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
*(Or with `uv`: `uv venv .venv --python 3.12` and `uv pip install --python .venv/Scripts/python.exe --system-certs -r requirements.txt`.)*

### 5.2 Environment Configuration
Copy `.env.example` to `.env` and fill in your credentials:
```powershell
Copy-Item .env.example .env
```
Key variables in `.env`:
- `DATABASE_URL`: PostgreSQL RW DSN (e.g., `postgresql+psycopg://postgres:<password>@localhost:5432/revenuepulse_db`)
- `READONLY_DATABASE_URL`: Optional read-only PostgreSQL role DSN (e.g., `revenuepulse_ro`)
- `GEMINI_API_KEY`: Optional Google Gemini API key (free or paid tier from Google AI Studio)
- `GEMINI_MODEL`: Configurable model name (default `gemini-3.8-flash`)

---

## 6. Running RevenuePulse

### 6.1 PostgreSQL Database Setup
Create `revenuepulse_db` in PostgreSQL 16, then initialize tables and analytical views:
```powershell
psql -U postgres -h localhost -c "CREATE DATABASE revenuepulse_db;"
python run.py init-db
# Or apply raw SQL scripts directly:
psql -U postgres -d revenuepulse_db -f database/schema.sql
psql -U postgres -d revenuepulse_db -f database/views.sql
psql -U postgres -d revenuepulse_db -f database/seed.sql
```
*(Optional Alembic migrations: `alembic upgrade head`, then apply `database/views.sql`.)*

### 6.2 Run the ETL Pipeline
```powershell
# Full Olist dataset (data/raw -> data/processed -> PostgreSQL)
python run.py etl

# Sample 1,500-order subset (data/sample)
python run.py etl --sample
```

### 6.3 Run Anomaly Detection
```powershell
python run.py detect-anomalies
```

### 6.4 Start Backend & Frontend
Terminal 1 (FastAPI on `http://127.0.0.1:8000`):
```powershell
python run.py backend
```
Terminal 2 (Streamlit on `http://127.0.0.1:8501`):
```powershell
python run.py frontend
```
Or launch both with PowerShell:
```powershell
.\start.ps1 -Mode all
```

---

## 7. Documentation & Testing

- **Architecture**: [docs/architecture.md](docs/architecture.md)
- **Database Design**: [docs/database_design.md](docs/database_design.md)
- **API Reference**: [docs/api_documentation.md](docs/api_documentation.md) (also live Swagger UI at `http://127.0.0.1:8000/docs`)
- **Power BI Guide**: [powerbi/README.md](powerbi/README.md) & [powerbi/dax_measures.dax](powerbi/dax_measures.dax)

Run automated tests and linter:
```powershell
python run.py test
.venv\Scripts\python.exe -m ruff check backend frontend run.py
```

---

## 8. Troubleshooting & Known Limitations

- **PostgreSQL Credentials**: PostgreSQL 16 requires valid credentials in `.env` (`DATABASE_URL`). If `DATABASE_URL` is pointed at a local SQLite database for quick offline exploration (`sqlite:///data/processed/revenuepulse_local_demo.db`), the Python analytics engine, LangGraph workflow (via `MemorySaver`), FastAPI, and Streamlit operate identically, while PostgreSQL-specific `database/views.sql` and `PostgresSaver` checkpointing require a live PostgreSQL connection.
- **Gemini API Key**: If `GEMINI_API_KEY` is unset or unreachable, the assistant and PDF report generator automatically use deterministic analytical summaries and clearly report fallback status.
- **Power BI `.pbix`**: Power BI Desktop is a GUI tool not executed in headless automation; SQL star-schema views and DAX measures are provided ready for import.
- **Localhost Proxy Bypass**: `frontend/components/api_client.py` disables proxy inheritance (`trust_env=False`) for local FastAPI calls so Windows system HTTP proxies do not intercept `127.0.0.1:8000`.

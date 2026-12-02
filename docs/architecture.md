# RevenuePulse – System Architecture & Audit

## 1. Workspace Audit Findings

An initial audit of `c:\Users\Adnan\Desktop\RevenuePulse` found a greenfield workspace (no pre-existing source code, database files, or configuration). System environment audit:

- **Python**: CPython 3.12.10 (used for `.venv` to ensure broad wheel compatibility across ML, PostgreSQL, and LangGraph dependencies) alongside CPython 3.14.3 and `uv`.
- **Database**: PostgreSQL 16 (`postgresql-x64-16`) installed and running on `localhost:5432`. System credentials are externalized via `.env` (`DATABASE_URL`, `READONLY_DATABASE_URL`).
- **Version Control**: Git 2.55 initialized in the workspace.
- **External Credentials**: `GEMINI_API_KEY` is configured via environment/`.env`. When absent or unreachable, RevenuePulse operates in deterministic analytical fallback mode without fabricating AI explanations.

---

## 2. Overall System Architecture

RevenuePulse follows a strict **layered, database-first architecture** where PostgreSQL and the Python analytics engine serve as the single source of truth, and AI agents orchestrate, interpret, and summarize verified numerical results.

```text
+-----------------------------------------------------------------------+
|                         Presentation Layer                            |
|   Streamlit BI Platform (frontend/app.py)     |  Power BI Desktop     |
|   - Executive Dashboard                       |  (Direct PostgreSQL   |
|   - AI Business Assistant (Multi-turn Chat)   |   Star-Schema Views)  |
|   - Anomaly Monitoring                        |                       |
|   - Business Analytics                        |                       |
|   - Automated PDF Reports                     |                       |
+-----------------------------------------------+-----------------------+
                        | HTTP / JSON (REST API)
                        v
+-----------------------------------------------------------------------+
|                       FastAPI Backend Layer                           |
|   backend/app/main.py                                                 |
|   - /api/health         - /api/analytics/*                            |
|   - /api/chat           - /api/anomalies/*                            |
|   - /api/reports/*                                                    |
|   Centralized Error Handling | Request-ID Logging | Pydantic Schemas  |
+-----------------------------------------------------------------------+
                        |
          +-------------+-------------+
          |                           |
          v                           v
+------------------------+  +-------------------------------------------+
| Deterministic Services |  | LangGraph Multi-Agent Engine              |
| - Analytics Engine     |  | - Supervisor Node (Intent & Routing)      |
|   (Pandas / NumPy)     |  | - Data Analyst Agent (SQL Tools)          |
| - Anomaly Detection    |  | - Anomaly Detection Agent (ML/Stats)      |
|   (Z-Score, Rolling,   |  | - BI Agent (Comparisons & Insights)       |
|    Isolation Forest)   |  | - Reporting Agent (PDF Generation)        |
| - ReportLab PDF Engine |  | - Checkpointer (Postgres / MemorySaver)   |
+------------------------+  +-------------------------------------------+
          |                           |
          |                           v
          |                 +-------------------------------------------+
          |                 | Google Gemini Service (google-genai SDK)  |
          |                 | - Configurable Model (GEMINI_MODEL)       |
          |                 | - Timeouts, Exponential Backoff Retries   |
          |                 | - Graceful Deterministic Fallback         |
          |                 +-------------------------------------------+
          |                           |
          v                           v
+-----------------------------------------------------------------------+
|                   SQL Security & Data Access Layer                    |
|   - Read-only analytical engine / role (READONLY_DATABASE_URL)        |
|   - SQL AST/keyword validator (SELECT/CTE only, table allowlist)      |
|   - Statement timeout (10s) & hard row limit (500 rows)               |
+-----------------------------------------------------------------------+
                        |
                        v
+-----------------------------------------------------------------------+
|                     PostgreSQL 16 Database                            |
|   - Normalized OLTP/Analytics Tables (customers, products, orders,    |
|     order_items, payments, reviews, sellers, product_categories,      |
|     anomalies, reports_metadata)                                      |
|   - Star-Schema Analytical Views (database/views.sql)                 |
|   - LangGraph Checkpoint Tables                                       |
+-----------------------------------------------------------------------+
                        ^
                        | ETL Pipeline (backend/app/etl/)
+-----------------------------------------------------------------------+
|                    Raw E-Commerce Datasets                            |
|   Olist Brazilian E-Commerce CSVs (data/raw/)                         |
+-----------------------------------------------------------------------+
```

---

## 3. Component Responsibilities

### 3.1 ETL Pipeline (`backend/app/etl/`)
- **Extraction (`extraction.py`)**: Reads raw CSV datasets, validates file presence, schema headers, and row counts.
- **Validation (`validation.py`)**: Enforces primary-key uniqueness, non-null critical keys, valid numerical bounds (non-negative price/freight/payment), and referential integrity across orders, items, customers, products, and payments; separates valid records from quarantined/rejected records.
- **Transformation (`transformation.py`)**: Normalizes timestamps, standardizes category names (English translations), deduplicates records, and derives item-level metrics (`gross_item_value`, `freight_value`, `net_item_revenue`, `estimated_delivery_days`) without inventing unverified product cost data.
- **Loading (`loading.py`)**: Idempotently upserts/reloads normalized records into PostgreSQL inside atomic transactions, reporting exact inserted, updated, and rejected counts.
- **Orchestrator (`pipeline.py`)**: Independent CLI-runnable pipeline (`python -m backend.app.etl.pipeline`).

### 3.2 Database Architecture (`database/`, `backend/app/database/`)
- **Normalized Schema (`database/schema.sql`, `models.py`)**:
  - `product_categories`: Category key and English name mapping.
  - `locations`: Normalized geographic states/cities/zip prefixes.
  - `customers`: Customer unique IDs and location foreign keys.
  - `sellers`: Seller IDs and location foreign keys.
  - `products`: Product catalog linked to `product_categories` plus physical attributes.
  - `orders`: Order lifecycle timestamps and status (`delivered`, `shipped`, `canceled`, etc.).
  - `order_items`: Line items (`order_id`, `order_item_id`, `product_id`, `seller_id`, `price`, `freight_value`).
  - `payments`: Order payment methods, installments, and payment values.
  - `order_reviews`: Customer review scores and timestamps.
  - `anomalies`: Persisted anomaly detection alerts (`metric_name`, `entity_type`, `entity_id`, `observed_value`, `expected_value`, `deviation_pct`, `z_score`, `if_score`, `severity`, `detection_method`, `detected_at`, `explanation`).
  - `report_records`: Metadata and file paths for generated PDF reports.
- **Analytical & Power BI Views (`database/views.sql`)**: Star-schema views (`vw_executive_kpis`, `vw_daily_revenue`, `vw_monthly_revenue`, `vw_product_performance`, `vw_category_performance`, `vw_customer_rfm`, `vw_regional_performance`, `vw_anomaly_summary`) and Fact/Dimension views (`dim_customers`, `dim_products`, `dim_date`, `dim_regions`, `fact_sales`).
- **Migrations**: Managed via Alembic (`alembic/`).

### 3.3 Analytics Engine (`backend/app/analytics/`)
- Operates **100% independently of Gemini and LangGraph**.
- Executes parameterized PostgreSQL aggregations via SQLAlchemy and performs downstream statistical, RFM, MoM/YoY growth, contribution share, and trend calculations in Pandas/NumPy.
- Explicitly documents metric definitions (e.g., recognized revenue excludes `canceled` and `unavailable` orders; profit metrics are only computed when verified cost data is present—for Olist, revenue, freight, and payment value are reported faithfully without fabricating product COGS).

### 3.4 Anomaly Detection Engine (`backend/app/anomaly_detection/`)
- **Statistical Detector (`statistical.py`)**: Rolling mean/std baseline, Z-score (`|Z| >= threshold`), and period-over-period percentage change detection.
- **Machine Learning Detector (`isolation_forest.py`)**: Scikit-learn `IsolationForest` trained on multi-dimensional daily/entity business features (revenue, order volume, AOV, freight ratio, review score).
- **Severity Classifier & Service (`anomaly_service.py`)**: Combines detectors, assigns documented severity (`low`, `medium`, `high`, `critical`), generates structured evidence explanations, persists results to `anomalies`, and includes a synthetic benchmark suite (`evaluation.py`) computing Precision, Recall, F1-score, and False Positive Rate.

### 3.5 Google Gemini Service (`backend/app/services/llm_service.py`)
- Uses the official `google-genai` SDK (`>= 2.3.0`) with configurable `GEMINI_MODEL` (default `gemini-3.8-flash`).
- Implements request timeouts, bounded exponential-backoff retries, structured JSON generation, and safe fallback when `GEMINI_API_KEY` is missing or the API fails.

### 3.6 LangGraph Multi-Agent System (`backend/app/agents/`, `backend/app/graph/`)
- **Shared State (`state.py`)**: `AgentState` tracking `conversation_id`, `request_id`, `messages`, `user_question`, `intent`, `route_plan`, `active_filters`, `sql_queries`, `query_results`, `analytics_results`, `anomalies`, `insights`, `recommendations`, `report_path`, `chart_specs`, `final_answer`, and `errors`.
- **Supervisor (`supervisor.py`)**: Classifies intent and routes to single or multi-agent execution paths (`data_analyst`, `anomaly`, `bi`, `reporting`), resolving follow-up context (e.g., comparing categories from prior turn while always querying fresh DB metrics).
- **4 Specialized Agents**:
  1. `data_analyst.py`: Inspects schema, selects/executes validated read-only SQL tools & revenue/product/customer tools.
  2. `anomaly_agent.py`: Queries historical metrics, triggers statistical + Isolation Forest detection, ranks severity, and distinguishes correlation from causation.
  3. `bi_agent.py`: Performs cross-category, regional, and period comparisons; synthesizes evidence-backed insights and actionable recommendations.
  4. `reporting_agent.py`: Aggregates findings across agents and generates downloadable ReportLab PDF reports.
- **Persistence**: Uses LangGraph checkpointing (`PostgresSaver` when PostgreSQL checkpointer tables are initialized, with automatic `MemorySaver` fallback for offline/unit testing).

### 3.7 SQL Security Architecture (`backend/app/utils/validators.py`, `backend/app/tools/sql_tools.py`)
- Dedicated read-only SQLAlchemy engine (`READONLY_DATABASE_URL` when configured, enforced with PostgreSQL `SET TRANSACTION READ ONLY` and `statement_timeout`).
- Multi-layer SQL validator using `sqlparse` + regex token inspection:
  - Rejects multiple statements (`;`), comments hiding payloads, and all mutating/DDL/DCL keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `CREATE`, `GRANT`, `REVOKE`, `COPY`, `EXECUTE`, `CALL`).
  - Allows only `SELECT` / `WITH ... SELECT` queries.
  - Enforces an explicit table/view allowlist.
  - Automatically injects or caps `LIMIT <= SQL_MAX_ROWS` (500).

### 3.8 FastAPI Backend & Streamlit Frontend
- **FastAPI (`backend/app/`)**: REST endpoints with Pydantic v2 validation, dependency injection, request-ID middleware, structured logging (redacting any secrets), and centralized exception handlers.
- **Streamlit (`frontend/`)**: Multi-page BI workspace with custom CSS theme, KPI cards, interactive Plotly charts, conversational AI assistant with inline tables/charts, anomaly monitor, and PDF report generator/downloader. Communicates exclusively with FastAPI over HTTP (`httpx`), never directly with PostgreSQL.

---

## 4. Error-Handling & Security Summary

1. **No Fabricated Data**: If Gemini is unavailable, SQL/Python analytics, anomaly detection, dashboards, and deterministic PDF reports continue to operate normally; AI endpoints return clear status/errors and deterministic summaries where applicable.
2. **Secret Hygiene**: `.env` is excluded from Git; logs sanitize connection strings and API keys; read-only DB credentials are separated from ETL write credentials.
3. **Graceful Degradation**: Database timeouts, empty result sets, invalid user queries, and LLM rate limits map to clean HTTP status codes (`400`, `422`, `503`, `504`) and user-friendly frontend states.

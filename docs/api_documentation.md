# RevenuePulse REST API Documentation

Base URL: `http://127.0.0.1:8000` (interactive OpenAPI docs available at `/docs`).

## Health
- **GET `/api/health`**
  Returns service status, database connectivity, and Gemini configuration status.

## Analytics (Deterministic, Independent of LLM)
- **GET `/api/analytics/overview?start_date=&end_date=`**
  Executive KPIs: `total_revenue`, `total_item_revenue`, `total_freight_revenue`, `total_orders`, `total_customers`, `avg_order_value`, `mom_growth_pct`, `payment_breakdown`.
- **GET `/api/analytics/revenue?granularity=month&start_date=&end_date=`**
  Time-series (`day`, `month`, `quarter`, `year`) with growth %, running total, and moving average.
- **GET `/api/analytics/products?limit=15&category=&compare=`**
  Top/bottom products, best sellers, category breakdown, and optional multi-category comparison (`compare=electronics&compare=health_beauty`).
- **GET `/api/analytics/customers?start_date=&end_date=`**
  Unique/repeat customer counts, repeat rate %, purchase frequency distribution, observed CLV, and RFM segments.
- **GET `/api/analytics/regions?top_cities_limit=15&start_date=&end_date=`**
  Macro-region, state-level MoM growth & delivery speed, and top cities.
- **GET `/api/analytics/profit?start_date=&end_date=`**
  Computes gross profit only when verified `unit_cost` exists; otherwise reports `cost_data_available=false` and freight-to-GMV ratio.

## Anomaly Detection
- **GET `/api/anomalies?severity=&metric_name=&limit=100`**
  Lists persisted anomalies (auto-runs detection if none are stored yet).
- **POST `/api/anomalies/detect`**
  Body: `{"zscore_threshold": 2.5, "contamination": 0.05, "rolling_window": 14, "persist": true}`.
- **GET `/api/anomalies/evaluate`**
  Runs synthetic benchmark evaluation returning Precision, Recall, F1-score, and False Positive Rate.

## AI Multi-Agent Assistant
- **POST `/api/chat`**
  Body: `{"question": "...", "conversation_id": "conv_1"}`.
  Routes via LangGraph Supervisor -> specialized agents (`data_analyst`, `anomaly`, `bi`, `reporting`), returning `answer`, `executed_agents`, `analytics_results`, `anomalies`, `business_insights`, `recommendations`, `chart_specs`, `sql_queries`, and `report_metadata`.

## Automated PDF Reports
- **POST `/api/reports/generate`**
  Body: `{"title": "...", "start_date": null, "end_date": null, "use_llm": true}`.
- **GET `/api/reports`**
  Lists generated PDF reports.
- **GET `/api/reports/{report_id}/download`**
  Streams the ReportLab PDF file (`application/pdf`).

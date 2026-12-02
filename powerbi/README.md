# RevenuePulse Power BI Desktop Integration Guide

> **Status**: SQL views, DAX measures, and the 7-page semantic model specification are prepared and validated in SQL. Generating the actual `.pbix` file requires completing PostgreSQL setup (`revenuepulse_db`) and importing into Power BI Desktop (installed on this machine as `Microsoft.MicrosoftPowerBIDesktop`).

---

## 1. Validated PostgreSQL Views
Defined in [database/views.sql](../database/views.sql):
- **Star-Schema Fact & Dimensions**:
  - `fact_sales`
  - `dim_date` (mark `date_key` as the official **Date Table** in Power BI)
  - `dim_products`
  - `dim_regions`
  - `dim_customers`
- **Analytical & Monitoring Views**:
  - `vw_executive_kpis`, `vw_daily_revenue`, `vw_monthly_revenue`, `vw_quarterly_revenue`, `vw_payment_performance`, `vw_category_performance`, `vw_product_performance`, `vw_customer_rfm`, `vw_regional_performance`, `vw_anomaly_summary`

---

## 2. Step-by-Step Power BI Desktop Setup (To Generate `RevenuePulse_Dashboard.pbix`)

### Step 1: Connect Power BI Desktop to `revenuepulse_db`
1. Ensure `revenuepulse_db` is initialized and loaded (`python run.py init-db`, `python run.py etl`, `python run.py detect-anomalies`).
2. Launch **Power BI Desktop**.
3. Click **Get Data** -> **More...** -> **Database** -> **PostgreSQL database** -> **Connect**.
4. Enter:
   - **Server**: `localhost:5432`
   - **Database**: `revenuepulse_db`
   - **Data Connectivity mode**: **Import** (recommended for fast DAX time intelligence) or DirectQuery.
5. Choose **Database** authentication and enter your PostgreSQL credentials (or the read-only role `revenuepulse_ro`).

### Step 2: Import Required Tables / Views
In the Navigator, select and load:
- `fact_sales`
- `dim_date`
- `dim_products`
- `dim_regions`
- `dim_customers`
- `vw_customer_rfm`
- `vw_payment_performance`
- `vw_anomaly_summary`

### Step 3: Configure Relationships & Date Table
Open **Model view** and verify/create relationships matching [semantic_model.json](semantic_model.json):
1. `fact_sales[date_key]` (*:1) -> `dim_date[date_key]` (Single)
2. `fact_sales[product_id]` (*:1) -> `dim_products[product_id]` (Single)
3. `fact_sales[customer_location_id]` (*:1) -> `dim_regions[location_id]` (Single)
4. `fact_sales[customer_unique_id]` (*:1) -> `dim_customers[customer_unique_id]` (Single)
5. `vw_customer_rfm[customer_unique_id]` (1:1) -> `dim_customers[customer_unique_id]` (Single)
6. Right-click `dim_date` -> **Mark as date table** -> select `date_key`.

### Step 4: Add DAX Measures
Create a dedicated `_Measures` table (or attach to `fact_sales`) and add all measures from [dax_measures.dax](dax_measures.dax).

### Step 5: Build the 7 Report Pages & Save `.pbix`
Build the 7 pages specified in [semantic_model.json](semantic_model.json):
1. **Revenue Overview**
2. **Sales Performance**
3. **Product and Category Analysis**
4. **Regional Performance**
5. **Customer Analytics**
6. **Revenue Growth**
7. **Anomaly Detection**

Save the workbook to:
`c:\Users\Adnan\Desktop\RevenuePulse\powerbi\RevenuePulse_Dashboard.pbix`

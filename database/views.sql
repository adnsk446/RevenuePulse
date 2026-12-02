-- RevenuePulse Analytical & Power BI Star-Schema Views
-- Recognized revenue excludes 'canceled' and 'unavailable' orders.

-- =====================================================================
-- 1. Executive KPIs View
-- =====================================================================
CREATE OR REPLACE VIEW vw_executive_kpis AS
WITH order_totals AS (
    SELECT
        o.order_id,
        o.customer_id,
        o.order_status,
        o.order_purchase_timestamp,
        SUM(oi.price) AS item_revenue,
        SUM(oi.freight_value) AS freight_revenue,
        SUM(oi.gross_item_revenue) AS total_revenue,
        COUNT(oi.order_item_id) AS item_count
    FROM orders o
    JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY o.order_id, o.customer_id, o.order_status, o.order_purchase_timestamp
)
SELECT
    COUNT(DISTINCT ot.order_id) AS total_orders,
    COUNT(DISTINCT c.customer_unique_id) AS total_customers,
    COALESCE(SUM(ot.item_count), 0) AS total_units_sold,
    ROUND(COALESCE(SUM(ot.item_revenue), 0), 2) AS total_item_revenue,
    ROUND(COALESCE(SUM(ot.freight_revenue), 0), 2) AS total_freight_revenue,
    ROUND(COALESCE(SUM(ot.total_revenue), 0), 2) AS total_revenue,
    ROUND(COALESCE(AVG(ot.total_revenue), 0), 2) AS avg_order_value,
    MIN(ot.order_purchase_timestamp) AS period_start,
    MAX(ot.order_purchase_timestamp) AS period_end
FROM order_totals ot
JOIN customers c ON ot.customer_id = c.customer_id;

-- =====================================================================
-- 2. Daily Revenue Time-Series View
-- =====================================================================
CREATE OR REPLACE VIEW vw_daily_revenue AS
SELECT
    DATE(o.order_purchase_timestamp) AS order_date,
    COUNT(DISTINCT o.order_id) AS order_count,
    COUNT(DISTINCT c.customer_unique_id) AS unique_customers,
    COUNT(oi.order_item_id) AS units_sold,
    ROUND(SUM(oi.price), 2) AS item_revenue,
    ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
    ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue,
    ROUND(SUM(oi.gross_item_revenue) / NULLIF(COUNT(DISTINCT o.order_id), 0), 2) AS avg_order_value
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
GROUP BY DATE(o.order_purchase_timestamp)
ORDER BY order_date;

-- =====================================================================
-- 3. Monthly Revenue with MoM Growth & Running Total View
-- =====================================================================
CREATE OR REPLACE VIEW vw_monthly_revenue AS
WITH monthly AS (
    SELECT
        DATE_TRUNC('month', o.order_purchase_timestamp)::DATE AS month_start,
        COUNT(DISTINCT o.order_id) AS order_count,
        COUNT(DISTINCT c.customer_unique_id) AS unique_customers,
        COUNT(oi.order_item_id) AS units_sold,
        ROUND(SUM(oi.price), 2) AS item_revenue,
        ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
        ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY 1
)
SELECT
    month_start,
    order_count,
    unique_customers,
    units_sold,
    item_revenue,
    freight_revenue,
    total_revenue,
    ROUND(total_revenue / NULLIF(order_count, 0), 2) AS avg_order_value,
    LAG(total_revenue) OVER (ORDER BY month_start) AS prev_month_revenue,
    ROUND(
        100.0 * (total_revenue - LAG(total_revenue) OVER (ORDER BY month_start))
        / NULLIF(LAG(total_revenue) OVER (ORDER BY month_start), 0),
        2
    ) AS mom_growth_pct,
    SUM(total_revenue) OVER (ORDER BY month_start) AS running_total_revenue
FROM monthly
ORDER BY month_start;

-- =====================================================================
-- 4. Category Performance View
-- =====================================================================
CREATE OR REPLACE VIEW vw_category_performance AS
WITH cat_rev AS (
    SELECT
        pc.category_name,
        pc.category_name_english,
        COUNT(DISTINCT o.order_id) AS order_count,
        COUNT(oi.order_item_id) AS units_sold,
        ROUND(SUM(oi.price), 2) AS item_revenue,
        ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
        ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue,
        ROUND(AVG(oi.price), 2) AS avg_item_price
    FROM orders o
    JOIN order_items oi ON o.order_id = oi.order_id
    JOIN products p ON oi.product_id = p.product_id
    JOIN product_categories pc ON p.category_name = pc.category_name
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY pc.category_name, pc.category_name_english
)
SELECT
    category_name,
    category_name_english,
    order_count,
    units_sold,
    item_revenue,
    freight_revenue,
    total_revenue,
    avg_item_price,
    ROUND(100.0 * total_revenue / NULLIF(SUM(total_revenue) OVER (), 0), 2) AS revenue_share_pct,
    RANK() OVER (ORDER BY total_revenue DESC) AS revenue_rank
FROM cat_rev
ORDER BY total_revenue DESC;

-- =====================================================================
-- 5. Product Performance View
-- =====================================================================
CREATE OR REPLACE VIEW vw_product_performance AS
WITH prod_rev AS (
    SELECT
        p.product_id,
        pc.category_name_english AS category_name,
        COUNT(DISTINCT o.order_id) AS order_count,
        COUNT(oi.order_item_id) AS units_sold,
        ROUND(SUM(oi.price), 2) AS item_revenue,
        ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
        ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue,
        ROUND(AVG(oi.price), 2) AS avg_unit_price,
        p.unit_cost
    FROM orders o
    JOIN order_items oi ON o.order_id = oi.order_id
    JOIN products p ON oi.product_id = p.product_id
    JOIN product_categories pc ON p.category_name = pc.category_name
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY p.product_id, pc.category_name_english, p.unit_cost
)
SELECT
    product_id,
    category_name,
    order_count,
    units_sold,
    item_revenue,
    freight_revenue,
    total_revenue,
    avg_unit_price,
    unit_cost,
    CASE
        WHEN unit_cost IS NOT NULL THEN ROUND(item_revenue - (units_sold * unit_cost), 2)
        ELSE NULL
    END AS gross_profit,
    ROUND(100.0 * total_revenue / NULLIF(SUM(total_revenue) OVER (), 0), 4) AS contribution_pct,
    RANK() OVER (ORDER BY total_revenue DESC) AS revenue_rank
FROM prod_rev
ORDER BY total_revenue DESC;

-- =====================================================================
-- 6. Customer RFM Segmentation View
-- =====================================================================
CREATE OR REPLACE VIEW vw_customer_rfm AS
WITH dataset_max AS (
    SELECT MAX(order_purchase_timestamp) AS max_ts
    FROM orders
    WHERE order_status NOT IN ('canceled', 'unavailable')
),
cust_agg AS (
    SELECT
        c.customer_unique_id,
        MAX(l.state) AS state,
        MAX(l.city) AS city,
        MAX(l.region_macro) AS region_macro,
        COUNT(DISTINCT o.order_id) AS frequency,
        ROUND(SUM(oi.gross_item_revenue), 2) AS monetary_value,
        MAX(o.order_purchase_timestamp) AS last_order_at,
        MIN(o.order_purchase_timestamp) AS first_order_at,
        EXTRACT(DAY FROM ((SELECT max_ts FROM dataset_max) - MAX(o.order_purchase_timestamp)))::INTEGER AS recency_days
    FROM customers c
    JOIN locations l ON c.location_id = l.location_id
    JOIN orders o ON c.customer_id = o.customer_id
    JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY c.customer_unique_id
)
SELECT
    customer_unique_id,
    state,
    city,
    region_macro,
    recency_days,
    frequency,
    monetary_value,
    last_order_at,
    first_order_at,
    CASE
        WHEN frequency >= 3 AND monetary_value >= 500 THEN 'VIP Loyal'
        WHEN frequency >= 2 THEN 'Repeat Buyer'
        WHEN recency_days <= 90 THEN 'Recent One-Time'
        WHEN recency_days <= 180 THEN 'At Risk'
        ELSE 'Dormant'
    END AS rfm_segment
FROM cust_agg;

-- =====================================================================
-- 7. Regional Performance View
-- =====================================================================
CREATE OR REPLACE VIEW vw_regional_performance AS
SELECT
    l.region_macro,
    l.state,
    COUNT(DISTINCT o.order_id) AS order_count,
    COUNT(DISTINCT c.customer_unique_id) AS unique_customers,
    COUNT(oi.order_item_id) AS units_sold,
    ROUND(SUM(oi.price), 2) AS item_revenue,
    ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
    ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue,
    ROUND(AVG(o.delivery_days), 2) AS avg_delivery_days,
    ROUND(100.0 * SUM(oi.gross_item_revenue) / NULLIF(SUM(SUM(oi.gross_item_revenue)) OVER (), 0), 2) AS revenue_share_pct
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
JOIN locations l ON c.location_id = l.location_id
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
GROUP BY l.region_macro, l.state
ORDER BY total_revenue DESC;

-- =====================================================================
-- 8. Quarterly Revenue & Payment Performance Views
-- =====================================================================
CREATE OR REPLACE VIEW vw_quarterly_revenue AS
WITH quarterly AS (
    SELECT
        DATE_TRUNC('quarter', o.order_purchase_timestamp)::DATE AS quarter_start,
        EXTRACT(YEAR FROM o.order_purchase_timestamp)::INTEGER AS year_num,
        EXTRACT(QUARTER FROM o.order_purchase_timestamp)::INTEGER AS quarter_num,
        COUNT(DISTINCT o.order_id) AS order_count,
        COUNT(DISTINCT c.customer_unique_id) AS unique_customers,
        COUNT(oi.order_item_id) AS units_sold,
        ROUND(SUM(oi.price), 2) AS item_revenue,
        ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
        ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY 1, 2, 3
)
SELECT
    quarter_start,
    year_num,
    quarter_num,
    order_count,
    unique_customers,
    units_sold,
    item_revenue,
    freight_revenue,
    total_revenue,
    ROUND(total_revenue / NULLIF(order_count, 0), 2) AS avg_order_value,
    LAG(total_revenue) OVER (ORDER BY quarter_start) AS prev_quarter_revenue,
    ROUND(
        100.0 * (total_revenue - LAG(total_revenue) OVER (ORDER BY quarter_start))
        / NULLIF(LAG(total_revenue) OVER (ORDER BY quarter_start), 0),
        2
    ) AS qoq_growth_pct,
    SUM(total_revenue) OVER (ORDER BY quarter_start) AS running_total_revenue
FROM quarterly
ORDER BY quarter_start;

CREATE OR REPLACE VIEW vw_payment_performance AS
SELECT
    pay.payment_type,
    COUNT(DISTINCT pay.order_id) AS order_count,
    ROUND(SUM(pay.payment_value), 2) AS total_payment_value,
    ROUND(AVG(pay.payment_value), 2) AS avg_payment_value,
    ROUND(AVG(pay.payment_installments), 2) AS avg_installments,
    ROUND(100.0 * SUM(pay.payment_value) / NULLIF(SUM(SUM(pay.payment_value)) OVER (), 0), 2) AS payment_share_pct
FROM payments pay
JOIN orders o ON pay.order_id = o.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
GROUP BY pay.payment_type
ORDER BY total_payment_value DESC;

-- =====================================================================
-- 9. Anomaly Summary View
-- =====================================================================
CREATE OR REPLACE VIEW vw_anomaly_summary AS
SELECT
    anomaly_id,
    metric_name,
    entity_type,
    entity_id,
    observed_value,
    expected_value,
    deviation_pct,
    z_score,
    isolation_score,
    detection_method,
    severity,
    metric_timestamp,
    detected_at,
    explanation
FROM anomalies
ORDER BY metric_timestamp DESC, anomaly_id DESC;

-- =====================================================================
-- 9. Power BI Star-Schema Views (Fact & Dimensions)
-- =====================================================================
CREATE OR REPLACE VIEW dim_customers AS
SELECT DISTINCT ON (c.customer_unique_id)
    c.customer_unique_id,
    c.customer_id,
    l.location_id,
    l.city,
    l.state,
    l.region_macro,
    l.zip_code_prefix
FROM customers c
JOIN locations l ON c.location_id = l.location_id
ORDER BY c.customer_unique_id, c.customer_id;

CREATE OR REPLACE VIEW dim_products AS
SELECT
    p.product_id,
    pc.category_name,
    pc.category_name_english,
    p.product_weight_g,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm,
    p.unit_cost
FROM products p
JOIN product_categories pc ON p.category_name = pc.category_name;

CREATE OR REPLACE VIEW dim_regions AS
SELECT
    location_id,
    zip_code_prefix,
    city,
    state,
    region_macro
FROM locations;

CREATE OR REPLACE VIEW dim_date AS
SELECT DISTINCT
    DATE(order_purchase_timestamp) AS date_key,
    EXTRACT(YEAR FROM order_purchase_timestamp)::INTEGER AS year_num,
    EXTRACT(QUARTER FROM order_purchase_timestamp)::INTEGER AS quarter_num,
    EXTRACT(MONTH FROM order_purchase_timestamp)::INTEGER AS month_num,
    TO_CHAR(order_purchase_timestamp, 'YYYY-MM') AS year_month,
    TO_CHAR(order_purchase_timestamp, 'Mon YYYY') AS month_label,
    EXTRACT(DOW FROM order_purchase_timestamp)::INTEGER AS day_of_week
FROM orders;

CREATE OR REPLACE VIEW fact_sales AS
SELECT
    oi.order_id,
    oi.order_item_id,
    DATE(o.order_purchase_timestamp) AS date_key,
    o.order_purchase_timestamp,
    o.order_status,
    c.customer_unique_id,
    c.location_id AS customer_location_id,
    oi.product_id,
    oi.seller_id,
    oi.price AS item_revenue,
    oi.freight_value,
    oi.gross_item_revenue AS total_revenue,
    o.delivery_days
FROM order_items oi
JOIN orders o ON oi.order_id = o.order_id
JOIN customers c ON o.customer_id = c.customer_id;

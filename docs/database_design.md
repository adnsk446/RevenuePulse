# RevenuePulse Database Design

## 1. Source Dataset Inspection Summary
RevenuePulse uses the **Olist Brazilian E-Commerce Public Dataset** (8 CSV files, spanning `2016-09-04` to `2018-10-17`):
- `olist_orders_dataset.csv`: 99,441 rows (`order_id`, `customer_id`, `order_status`, 5 timestamp columns)
- `olist_order_items_dataset.csv`: 112,650 rows (`order_id`, `order_item_id`, `product_id`, `seller_id`, `shipping_limit_date`, `price`, `freight_value`)
- `olist_order_payments_dataset.csv`: 103,886 rows
- `olist_customers_dataset.csv`: 99,441 rows (maps order-level `customer_id` to persistent `customer_unique_id`)
- `olist_products_dataset.csv`: 32,951 rows (note: does **not** include product COGS/unit cost or discount columns)
- `product_category_name_translation.csv`: 71 rows
- `olist_sellers_dataset.csv`: 3,095 rows
- `olist_order_reviews_dataset.csv`: 99,224 rows (note: `review_id` can span multiple orders; composite PK `(review_id, order_id)` preserves all valid reviews)

## 2. Normalized Relational Schema
Defined in [database/schema.sql](../database/schema.sql) and [backend/app/database/models.py](../backend/app/database/models.py):
- `product_categories` (PK `category_name`)
- `locations` (PK `location_id`, UNIQUE `(zip_code_prefix, city, state)`, derived `region_macro`)
- `customers` (PK `customer_id`, FK `location_id`, indexed `customer_unique_id`)
- `sellers` (PK `seller_id`, FK `location_id`)
- `products` (PK `product_id`, FK `category_name`, nullable `unit_cost`)
- `orders` (PK `order_id`, FK `customer_id`, derived `delivery_days`)
- `order_items` (PK `(order_id, order_item_id)`, FKs `order_id`, `product_id`, `seller_id`, derived `gross_item_revenue = price + freight_value`)
- `payments` (PK `(order_id, payment_sequential)`, FK `order_id`)
- `order_reviews` (PK `(review_id, order_id)`, FK `order_id`, `review_score BETWEEN 1 AND 5`)
- `anomalies` (PK `anomaly_id`, severity & detection metadata)
- `report_records` (PK `report_id`, PDF report archive)

## 3. Business Metric Definitions & Assumptions
- **Recognized Orders**: `order_status NOT IN ('canceled', 'unavailable')`.
- **Item Product Revenue**: `SUM(order_items.price)`.
- **Freight Revenue**: `SUM(order_items.freight_value)`.
- **Total Revenue (GMV)**: `SUM(order_items.gross_item_revenue)` (`price + freight_value`).
- **Profitability Safeguard**: Because Olist does not provide verified `unit_cost`, `products.unit_cost` remains `NULL` and revenue is **never** misrepresented as profit. Gross profit is computed only when `unit_cost` is present.

## 4. Analytical & Power BI Views
Defined in [database/views.sql](../database/views.sql):
- `vw_executive_kpis`, `vw_daily_revenue`, `vw_monthly_revenue`, `vw_category_performance`, `vw_product_performance`, `vw_customer_rfm`, `vw_regional_performance`, `vw_anomaly_summary`
- Power BI star schema: `fact_sales`, `dim_customers`, `dim_products`, `dim_regions`, `dim_date`

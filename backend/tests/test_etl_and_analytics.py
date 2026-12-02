"""Unit and integration tests for ETL pipeline and SQL/Python analytics calculations."""

from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from backend.app.analytics.customer_analysis import get_customer_analytics
from backend.app.analytics.product_analysis import compare_categories, get_product_performance
from backend.app.analytics.profit_analysis import get_profit_analysis
from backend.app.analytics.revenue_analysis import (
    get_executive_overview,
    get_regional_performance,
    get_revenue_timeseries,
)
from backend.app.etl.extraction import DATASET_FILENAMES
from backend.app.etl.pipeline import run_etl_pipeline


def _write_controlled_olist_csvs(raw_dir: Path) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)

    pd.DataFrame(
        [
            {"product_category_name": "eletronicos", "product_category_name_english": "electronics"},
            {"product_category_name": "beleza_saude", "product_category_name_english": "health_beauty"},
        ]
    ).to_csv(raw_dir / DATASET_FILENAMES["categories"], index=False)

    pd.DataFrame(
        [
            {
                "customer_id": "c1",
                "customer_unique_id": "cu1",
                "customer_zip_code_prefix": "01001",
                "customer_city": "sao paulo",
                "customer_state": "SP",
            },
            {
                "customer_id": "c2",
                "customer_unique_id": "cu1",  # Repeat buyer for cu1!
                "customer_zip_code_prefix": "01001",
                "customer_city": "sao paulo",
                "customer_state": "SP",
            },
            {
                "customer_id": "c3",
                "customer_unique_id": "cu2",
                "customer_zip_code_prefix": "20040",
                "customer_city": "rio de janeiro",
                "customer_state": "RJ",
            },
            {
                "customer_id": "c4",
                "customer_unique_id": "cu3",
                "customer_zip_code_prefix": "30110",
                "customer_city": "belo horizonte",
                "customer_state": "MG",
            },
        ]
    ).to_csv(raw_dir / DATASET_FILENAMES["customers"], index=False)

    pd.DataFrame(
        [
            {
                "seller_id": "s1",
                "seller_zip_code_prefix": "01002",
                "seller_city": "sao paulo",
                "seller_state": "SP",
            }
        ]
    ).to_csv(raw_dir / DATASET_FILENAMES["sellers"], index=False)

    pd.DataFrame(
        [
            {
                "product_id": "p_elec",
                "product_category_name": "eletronicos",
                "product_name_lenght": 20,
                "product_description_lenght": 100,
                "product_photos_qty": 2,
                "product_weight_g": 500,
                "product_length_cm": 20,
                "product_height_cm": 10,
                "product_width_cm": 15,
            },
            {
                "product_id": "p_beauty",
                "product_category_name": "beleza_saude",
                "product_name_lenght": 18,
                "product_description_lenght": 90,
                "product_photos_qty": 1,
                "product_weight_g": 200,
                "product_length_cm": 12,
                "product_height_cm": 8,
                "product_width_cm": 10,
            },
        ]
    ).to_csv(raw_dir / DATASET_FILENAMES["products"], index=False)

    pd.DataFrame(
        [
            {
                "order_id": "o1",
                "customer_id": "c1",
                "order_status": "delivered",
                "order_purchase_timestamp": "2024-01-10 10:00:00",
                "order_approved_at": "2024-01-10 10:15:00",
                "order_delivered_carrier_date": "2024-01-11 12:00:00",
                "order_delivered_customer_date": "2024-01-15 10:00:00",
                "order_estimated_delivery_date": "2024-01-20 00:00:00",
            },
            {
                "order_id": "o2",
                "customer_id": "c2",
                "order_status": "delivered",
                "order_purchase_timestamp": "2024-02-12 14:00:00",
                "order_approved_at": "2024-02-12 14:15:00",
                "order_delivered_carrier_date": "2024-02-13 12:00:00",
                "order_delivered_customer_date": "2024-02-16 14:00:00",
                "order_estimated_delivery_date": "2024-02-22 00:00:00",
            },
            {
                "order_id": "o3",
                "customer_id": "c3",
                "order_status": "shipped",
                "order_purchase_timestamp": "2024-02-20 09:00:00",
                "order_approved_at": "2024-02-20 09:10:00",
                "order_delivered_carrier_date": "2024-02-21 09:00:00",
                "order_delivered_customer_date": "",
                "order_estimated_delivery_date": "2024-02-28 00:00:00",
            },
            {
                # Canceled order must be EXCLUDED from recognized revenue!
                "order_id": "o4_canceled",
                "customer_id": "c4",
                "order_status": "canceled",
                "order_purchase_timestamp": "2024-02-25 11:00:00",
                "order_approved_at": "",
                "order_delivered_carrier_date": "",
                "order_delivered_customer_date": "",
                "order_estimated_delivery_date": "2024-03-05 00:00:00",
            },
        ]
    ).to_csv(raw_dir / DATASET_FILENAMES["orders"], index=False)

    # Known items + 1 invalid negative price item that ETL must reject!
    pd.DataFrame(
        [
            {
                "order_id": "o1",
                "order_item_id": 1,
                "product_id": "p_elec",
                "seller_id": "s1",
                "shipping_limit_date": "2024-01-12 10:00:00",
                "price": 100.00,
                "freight_value": 20.00,
            },
            {
                "order_id": "o2",
                "order_item_id": 1,
                "product_id": "p_elec",
                "seller_id": "s1",
                "shipping_limit_date": "2024-02-14 10:00:00",
                "price": 200.00,
                "freight_value": 30.00,
            },
            {
                "order_id": "o3",
                "order_item_id": 1,
                "product_id": "p_beauty",
                "seller_id": "s1",
                "shipping_limit_date": "2024-02-22 10:00:00",
                "price": 50.00,
                "freight_value": 10.00,
            },
            {
                "order_id": "o4_canceled",
                "order_item_id": 1,
                "product_id": "p_beauty",
                "seller_id": "s1",
                "shipping_limit_date": "2024-02-27 10:00:00",
                "price": 999.00,
                "freight_value": 50.00,
            },
            {
                # Invalid negative price -> must be rejected by ETL validation!
                "order_id": "o3",
                "order_item_id": 2,
                "product_id": "p_beauty",
                "seller_id": "s1",
                "shipping_limit_date": "2024-02-22 10:00:00",
                "price": -25.00,
                "freight_value": 5.00,
            },
        ]
    ).to_csv(raw_dir / DATASET_FILENAMES["order_items"], index=False)

    pd.DataFrame(
        [
            {"order_id": "o1", "payment_sequential": 1, "payment_type": "credit_card", "payment_installments": 2, "payment_value": 120.00},
            {"order_id": "o2", "payment_sequential": 1, "payment_type": "credit_card", "payment_installments": 3, "payment_value": 230.00},
            {"order_id": "o3", "payment_sequential": 1, "payment_type": "boleto", "payment_installments": 1, "payment_value": 60.00},
        ]
    ).to_csv(raw_dir / DATASET_FILENAMES["payments"], index=False)

    pd.DataFrame(
        [
            {
                "review_id": "r1",
                "order_id": "o1",
                "review_score": 5,
                "review_comment_title": "Great",
                "review_comment_message": "Fast delivery",
                "review_creation_date": "2024-01-16 00:00:00",
                "review_answer_timestamp": "2024-01-17 09:00:00",
            }
        ]
    ).to_csv(raw_dir / DATASET_FILENAMES["reviews"], index=False)


def test_etl_and_analytics_against_manual_calculations(tmp_path: Path):
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    db_path = tmp_path / "test_revpulse.db"
    _write_controlled_olist_csvs(raw_dir)

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

    # Run ETL twice to verify idempotency / rerunnability
    summary1 = run_etl_pipeline(source_dir=raw_dir, processed_dir=proc_dir, engine=engine)
    summary2 = run_etl_pipeline(source_dir=raw_dir, processed_dir=proc_dir, engine=engine)

    assert summary1.total_rejected_rows == 1  # negative price item rejected
    assert summary2.inserted_counts["orders"] == 4
    assert summary2.inserted_counts["order_items"] == 4  # o1, o2, o3, o4_canceled

    # Hand-calculated expected values (excluding o4_canceled):
    # o1: 100 + 20 = 120 (Jan, SP, elec)
    # o2: 200 + 30 = 230 (Feb, SP, elec)
    # o3: 50 + 10 = 60   (Feb, RJ, health_beauty)
    # Total item_revenue = 350, freight = 60, total_revenue = 410, orders = 3, unique_customers = 2
    overview = get_executive_overview(engine=engine)
    assert overview["total_orders"] == 3
    assert overview["total_customers"] == 2
    assert overview["total_item_revenue"] == pytest.approx(350.0)
    assert overview["total_freight_revenue"] == pytest.approx(60.0)
    assert overview["total_revenue"] == pytest.approx(410.0)
    assert overview["avg_order_value"] == pytest.approx(410.0 / 3.0, abs=0.02)
    assert overview["cost_data_available"] is False

    # Monthly MoM growth: Jan=120 -> Feb=290 => +141.67%
    ts = get_revenue_timeseries(granularity="month", engine=engine)
    assert len(ts["periods"]) == 2
    assert ts["periods"][0]["total_revenue"] == pytest.approx(120.0)
    assert ts["periods"][1]["total_revenue"] == pytest.approx(290.0)
    assert ts["periods"][1]["growth_pct"] == pytest.approx(141.67, abs=0.02)

    # Category comparison
    cmp_res = compare_categories(["electronics", "health_beauty"], engine=engine)
    matched = {m["category_name"]: m for m in cmp_res["matched"]}
    assert matched["electronics"]["total_revenue"] == pytest.approx(350.0)
    assert matched["health_beauty"]["total_revenue"] == pytest.approx(60.0)

    # Product & Regional performance
    prod = get_product_performance(engine=engine)
    assert prod["top_revenue_products"][0]["product_id"] == "p_elec"
    reg = get_regional_performance(engine=engine)
    by_st = {s["state"]: s for s in reg["by_state"]}
    assert by_st["SP"]["total_revenue"] == pytest.approx(350.0)
    assert by_st["RJ"]["total_revenue"] == pytest.approx(60.0)

    # Customer analytics: cu1 placed 2 orders (repeat!), cu2 placed 1 order -> 50% repeat rate
    cust = get_customer_analytics(engine=engine)
    assert cust["total_unique_customers"] == 2
    assert cust["repeat_customers"] == 1
    assert cust["repeat_customer_rate_pct"] == pytest.approx(50.0)

    # Profit safeguard when unit_cost is NULL vs populated
    profit_no_cost = get_profit_analysis(engine=engine)
    assert profit_no_cost["cost_data_available"] is False
    assert profit_no_cost["gross_profit"] is None

    # Populate verified unit_cost (p_elec=60, p_beauty=30) -> total cost = 2*60 + 1*30 = 150, profit = 350-150 = 200
    with engine.begin() as conn:
        conn.execute(text("UPDATE products SET unit_cost = 60.0 WHERE product_id = 'p_elec'"))
        conn.execute(text("UPDATE products SET unit_cost = 30.0 WHERE product_id = 'p_beauty'"))
    profit_with_cost = get_profit_analysis(engine=engine)
    assert profit_with_cost["cost_data_available"] is True
    assert profit_with_cost["gross_profit"] == pytest.approx(200.0)
    assert profit_with_cost["profit_margin_pct"] == pytest.approx(200.0 / 350.0 * 100.0, abs=0.05)

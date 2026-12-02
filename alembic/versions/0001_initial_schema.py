"""Initial RevenuePulse relational schema migration.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_categories",
        sa.Column("category_name", sa.String(100), primary_key=True),
        sa.Column("category_name_english", sa.String(100), nullable=False),
    )
    op.create_table(
        "locations",
        sa.Column("location_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("zip_code_prefix", sa.String(10), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("region_macro", sa.String(30), nullable=False),
        sa.UniqueConstraint("zip_code_prefix", "city", "state", name="uq_locations_zip_city_state"),
    )
    op.create_table(
        "customers",
        sa.Column("customer_id", sa.String(64), primary_key=True),
        sa.Column("customer_unique_id", sa.String(64), nullable=False),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.location_id"), nullable=False),
    )
    op.create_table(
        "sellers",
        sa.Column("seller_id", sa.String(64), primary_key=True),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.location_id"), nullable=False),
    )
    op.create_table(
        "products",
        sa.Column("product_id", sa.String(64), primary_key=True),
        sa.Column("category_name", sa.String(100), sa.ForeignKey("product_categories.category_name"), nullable=False),
        sa.Column("product_name_length", sa.Integer(), nullable=True),
        sa.Column("product_description_length", sa.Integer(), nullable=True),
        sa.Column("product_photos_qty", sa.Integer(), nullable=True),
        sa.Column("product_weight_g", sa.Numeric(10, 2), nullable=True),
        sa.Column("product_length_cm", sa.Numeric(10, 2), nullable=True),
        sa.Column("product_height_cm", sa.Numeric(10, 2), nullable=True),
        sa.Column("product_width_cm", sa.Numeric(10, 2), nullable=True),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=True),
    )
    op.create_table(
        "orders",
        sa.Column("order_id", sa.String(64), primary_key=True),
        sa.Column("customer_id", sa.String(64), sa.ForeignKey("customers.customer_id"), nullable=False),
        sa.Column("order_status", sa.String(30), nullable=False),
        sa.Column("order_purchase_timestamp", sa.DateTime(), nullable=False),
        sa.Column("order_approved_at", sa.DateTime(), nullable=True),
        sa.Column("order_delivered_carrier_date", sa.DateTime(), nullable=True),
        sa.Column("order_delivered_customer_date", sa.DateTime(), nullable=True),
        sa.Column("order_estimated_delivery_date", sa.DateTime(), nullable=True),
        sa.Column("delivery_days", sa.Numeric(8, 2), nullable=True),
    )
    op.create_table(
        "order_items",
        sa.Column("order_id", sa.String(64), sa.ForeignKey("orders.order_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("order_item_id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.String(64), sa.ForeignKey("products.product_id"), nullable=False),
        sa.Column("seller_id", sa.String(64), sa.ForeignKey("sellers.seller_id"), nullable=False),
        sa.Column("shipping_limit_date", sa.DateTime(), nullable=False),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("freight_value", sa.Numeric(12, 2), nullable=False),
        sa.Column("gross_item_revenue", sa.Numeric(12, 2), nullable=False),
    )
    op.create_table(
        "payments",
        sa.Column("order_id", sa.String(64), sa.ForeignKey("orders.order_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("payment_sequential", sa.Integer(), primary_key=True),
        sa.Column("payment_type", sa.String(30), nullable=False),
        sa.Column("payment_installments", sa.Integer(), nullable=False),
        sa.Column("payment_value", sa.Numeric(12, 2), nullable=False),
    )
    op.create_table(
        "order_reviews",
        sa.Column("review_id", sa.String(64), primary_key=True),
        sa.Column("order_id", sa.String(64), sa.ForeignKey("orders.order_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("review_score", sa.Integer(), nullable=False),
        sa.Column("review_comment_title", sa.Text(), nullable=True),
        sa.Column("review_comment_message", sa.Text(), nullable=True),
        sa.Column("review_creation_date", sa.DateTime(), nullable=True),
        sa.Column("review_answer_timestamp", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "anomalies",
        sa.Column("anomaly_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("metric_name", sa.String(80), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.String(120), nullable=False),
        sa.Column("observed_value", sa.Numeric(14, 4), nullable=False),
        sa.Column("expected_value", sa.Numeric(14, 4), nullable=False),
        sa.Column("deviation_pct", sa.Numeric(10, 4), nullable=False),
        sa.Column("z_score", sa.Numeric(10, 4), nullable=True),
        sa.Column("isolation_score", sa.Numeric(10, 4), nullable=True),
        sa.Column("detection_method", sa.String(50), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("metric_timestamp", sa.DateTime(), nullable=False),
        sa.Column("detected_at", sa.DateTime(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
    )
    op.create_table(
        "report_records",
        sa.Column("report_id", sa.String(64), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("generated_by", sa.String(60), nullable=False),
        sa.Column("llm_assisted", sa.Boolean(), nullable=False),
        sa.Column("summary_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    for tbl in (
        "report_records",
        "anomalies",
        "order_reviews",
        "payments",
        "order_items",
        "orders",
        "products",
        "sellers",
        "customers",
        "locations",
        "product_categories",
    ):
        op.drop_table(tbl)

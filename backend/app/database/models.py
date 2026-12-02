"""SQLAlchemy 2.0 ORM models aligned with database/schema.sql."""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base for RevenuePulse ORM models."""


class ProductCategory(Base):
    __tablename__ = "product_categories"

    category_name: Mapped[str] = mapped_column(String(100), primary_key=True)
    category_name_english: Mapped[str] = mapped_column(String(100), nullable=False)

    products: Mapped[list["Product"]] = relationship(back_populates="category")


class Location(Base):
    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint("zip_code_prefix", "city", "state", name="uq_locations_zip_city_state"),
        Index("idx_locations_state", "state"),
        Index("idx_locations_region_macro", "region_macro"),
    )

    location_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zip_code_prefix: Mapped[str] = mapped_column(String(10), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(10), nullable=False)
    region_macro: Mapped[str] = mapped_column(String(30), nullable=False)


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        Index("idx_customers_unique_id", "customer_unique_id"),
        Index("idx_customers_location_id", "location_id"),
    )

    customer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_unique_id: Mapped[str] = mapped_column(String(64), nullable=False)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)

    location: Mapped["Location"] = relationship()
    orders: Mapped[list["Order"]] = relationship(back_populates="customer")


class Seller(Base):
    __tablename__ = "sellers"
    __table_args__ = (Index("idx_sellers_location_id", "location_id"),)

    seller_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)

    location: Mapped["Location"] = relationship()


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("unit_cost IS NULL OR unit_cost >= 0", name="ck_products_unit_cost_nonneg"),
        Index("idx_products_category", "category_name"),
    )

    product_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category_name: Mapped[str] = mapped_column(
        ForeignKey("product_categories.category_name"), nullable=False
    )
    product_name_length: Mapped[int | None] = mapped_column(Integer, nullable=True)
    product_description_length: Mapped[int | None] = mapped_column(Integer, nullable=True)
    product_photos_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    product_weight_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    product_length_cm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    product_height_cm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    product_width_cm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    category: Mapped["ProductCategory"] = relationship(back_populates="products")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("idx_orders_customer_id", "customer_id"),
        Index("idx_orders_status", "order_status"),
        Index("idx_orders_purchase_ts", "order_purchase_timestamp"),
    )

    order_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"), nullable=False)
    order_status: Mapped[str] = mapped_column(String(30), nullable=False)
    order_purchase_timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    order_approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    order_delivered_carrier_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    order_delivered_customer_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    order_estimated_delivery_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    delivery_days: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)

    customer: Mapped["Customer"] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    payments: Mapped[list["Payment"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    reviews: Mapped[list["OrderReview"]] = relationship(back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("order_item_id >= 1", name="ck_order_items_seq_pos"),
        CheckConstraint("price >= 0", name="ck_order_items_price_nonneg"),
        CheckConstraint("freight_value >= 0", name="ck_order_items_freight_nonneg"),
        CheckConstraint("gross_item_revenue >= 0", name="ck_order_items_gross_nonneg"),
        Index("idx_order_items_product_id", "product_id"),
        Index("idx_order_items_seller_id", "seller_id"),
    )

    order_id: Mapped[str] = mapped_column(
        ForeignKey("orders.order_id", ondelete="CASCADE"), primary_key=True
    )
    order_item_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"), nullable=False)
    seller_id: Mapped[str] = mapped_column(ForeignKey("sellers.seller_id"), nullable=False)
    shipping_limit_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    freight_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    gross_item_revenue: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    order: Mapped["Order"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship()
    seller: Mapped["Seller"] = relationship()


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("payment_sequential >= 1", name="ck_payments_seq_pos"),
        CheckConstraint("payment_installments >= 0", name="ck_payments_installments_nonneg"),
        CheckConstraint("payment_value >= 0", name="ck_payments_value_nonneg"),
        Index("idx_payments_type", "payment_type"),
    )

    order_id: Mapped[str] = mapped_column(
        ForeignKey("orders.order_id", ondelete="CASCADE"), primary_key=True
    )
    payment_sequential: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_type: Mapped[str] = mapped_column(String(30), nullable=False)
    payment_installments: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    order: Mapped["Order"] = relationship(back_populates="payments")


class OrderReview(Base):
    __tablename__ = "order_reviews"
    __table_args__ = (
        CheckConstraint("review_score BETWEEN 1 AND 5", name="ck_reviews_score_range"),
        Index("idx_reviews_order_id", "order_id"),
    )

    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(
        ForeignKey("orders.order_id", ondelete="CASCADE"), primary_key=True
    )
    review_score: Mapped[int] = mapped_column(Integer, nullable=False)
    review_comment_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_comment_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_creation_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_answer_timestamp: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    order: Mapped["Order"] = relationship(back_populates="reviews")


class AnomalyRecord(Base):
    __tablename__ = "anomalies"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_anomalies_severity",
        ),
        Index("idx_anomalies_metric_ts", "metric_timestamp"),
        Index("idx_anomalies_severity", "severity"),
    )

    anomaly_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    metric_name: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(120), nullable=False)
    observed_value: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    expected_value: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    deviation_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    z_score: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    isolation_score: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    detection_method: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    metric_timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None), nullable=False
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)


class ReportRecord(Base):
    __tablename__ = "report_records"

    report_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    generated_by: Mapped[str] = mapped_column(String(60), default="reporting_agent", nullable=False)
    llm_assisted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None), nullable=False
    )

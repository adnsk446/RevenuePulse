"""Unit tests for SQL security validation."""

import pytest

from backend.app.utils.error_handler import UnsafeSQLError
from backend.app.utils.validators import validate_readonly_sql


def test_allows_simple_select():
    result = validate_readonly_sql("SELECT order_id, order_status FROM orders WHERE order_status = 'delivered'")
    assert "orders" in result.referenced_tables
    assert result.applied_limit == 500
    assert "LIMIT 500" in result.sql


def test_allows_cte_and_joins():
    sql = """
    WITH monthly AS (
        SELECT DATE_TRUNC('month', o.order_purchase_timestamp) AS m, SUM(oi.price) AS rev
        FROM orders o
        JOIN order_items oi ON o.order_id = oi.order_id
        GROUP BY 1
    )
    SELECT m, rev FROM monthly ORDER BY m LIMIT 24
    """
    result = validate_readonly_sql(sql)
    assert set(result.referenced_tables) == {"orders", "order_items"}
    assert result.applied_limit == 24


def test_caps_excessive_limit():
    result = validate_readonly_sql("SELECT order_id FROM orders LIMIT 99999", max_rows=200)
    assert result.applied_limit == 200
    assert result.sql.endswith("LIMIT 200")


@pytest.mark.parametrize(
    "bad_sql",
    [
        "",
        "DROP TABLE orders",
        "DELETE FROM orders WHERE order_id = '1'",
        "UPDATE orders SET order_status = 'canceled'",
        "INSERT INTO orders (order_id) VALUES ('x')",
        "ALTER TABLE orders ADD COLUMN foo TEXT",
        "TRUNCATE TABLE orders",
        "SELECT * FROM orders; DROP TABLE orders;",
        "SELECT * INTO temp_orders FROM orders",
        "SELECT * FROM pg_catalog.pg_tables",
        "SELECT pg_sleep(10)",
        "SELECT * FROM secret_admin_table",
    ],
)
def test_rejects_unsafe_sql(bad_sql: str):
    with pytest.raises(UnsafeSQLError):
        validate_readonly_sql(bad_sql)

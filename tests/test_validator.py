import pytest

from app.graph.validator import SQLValidationError, validate_sql

ALLOWED = {"orders", "customers", "order_items", "products"}


def ok(sql: str) -> str:
    return validate_sql(sql, ALLOWED).upper()


def test_adds_limit():
    assert "LIMIT 100" in ok("SELECT * FROM orders")


def test_keeps_small_limit():
    assert "LIMIT 5" in ok("SELECT * FROM orders LIMIT 5")


def test_caps_big_limit():
    out = ok("SELECT * FROM orders LIMIT 100000")
    assert "LIMIT 100" in out and "100000" not in out


def test_join_and_cte_allowed():
    ok("SELECT c.customer_state, COUNT(*) FROM orders o JOIN customers c ON o.customer_id = c.customer_id GROUP BY 1")
    ok("WITH t AS (SELECT * FROM orders) SELECT * FROM t")


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders",
    "UPDATE orders SET order_status = 'x'",
    "INSERT INTO orders (order_id) VALUES ('x')",
    "DROP TABLE orders",
    "SELECT 1; DROP TABLE orders",
    "WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d",
    "SELECT * INTO hack FROM orders",
    "SELECT * FROM raw.customers",
    "SELECT * FROM pg_user",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM sellers",
    "SELECT pg_sleep(10)",
    "SELECT pg_read_file('/etc/passwd')",
    "this is not sql at all ((",
])
def test_blocked(sql):
    with pytest.raises(SQLValidationError):
        validate_sql(sql, ALLOWED)
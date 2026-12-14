"""agent_ro can read analytics views and nothing else."""
import os

import psycopg
import pytest
from dotenv import load_dotenv

load_dotenv()


@pytest.fixture
def ro_conn():
    conn = psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_READONLY_USER"],
        password=os.environ["POSTGRES_READONLY_PASSWORD"],
        autocommit=True,
    )
    yield conn
    conn.close()


def test_can_read_views(ro_conn):
    ro_conn.execute("SELECT set_config('app.user_id', 'admin_all', false)")
    assert ro_conn.execute("SELECT count(*) FROM customers").fetchone()[0] == 99441


def test_no_sensitive_columns_in_views(ro_conn):
    rows = ro_conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = 'analytics'"
    ).fetchall()
    cols = {r[0] for r in rows}
    assert "customer_city" in cols
    assert not cols & {"customer_email", "customer_phone",
                       "payment_installments", "review_comment_message"}


@pytest.mark.parametrize("sql", [
    "SELECT customer_email FROM raw.customers LIMIT 1",
    "SELECT * FROM raw.order_payments LIMIT 1",
])
def test_raw_schema_blocked(ro_conn, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        ro_conn.execute(sql)


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders",
    "UPDATE customers SET customer_city = 'x'",
    "CREATE TABLE analytics.hack (id int)",
    "DROP VIEW customers",
])
def test_writes_blocked(ro_conn, sql):
    with pytest.raises(psycopg.Error):
        ro_conn.execute(sql)


def test_statement_timeout(ro_conn):
    with pytest.raises(psycopg.errors.QueryCanceled):
        ro_conn.execute("SELECT pg_sleep(10)")
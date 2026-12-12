import os
import uuid

import psycopg
import pytest

from app.core.config import get_settings
from app.db.audit import close_audit_pool, run_logged
from app.db.pool import close_pool, run_query


@pytest.fixture(autouse=True, scope="module")
def _close_pools_after():
    yield
    close_audit_pool()
    close_pool()


def admin_fetch(sql: str, params: tuple) -> list[tuple]:
    with psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_ADMIN_USER"],
        password=os.environ["POSTGRES_ADMIN_PASSWORD"],
    ) as conn:
        return conn.execute(sql, params).fetchall()


def test_ok_query_is_logged():
    marker = f"test-{uuid.uuid4()}"
    run_logged("SELECT count(*) FROM orders", question=marker, user_id="tester")
    rows = admin_fetch("SELECT status, row_count, user_id FROM audit.query_log WHERE question = %s", (marker,))
    assert rows == [("ok", 1, "tester")]


def test_failed_query_is_logged_and_raised():
    marker = f"test-{uuid.uuid4()}"
    with pytest.raises(psycopg.errors.UndefinedTable):
        run_logged("SELECT * FROM no_such_table", question=marker, user_id="tester")
    rows = admin_fetch("SELECT status, error FROM audit.query_log WHERE question = %s", (marker,))
    assert rows[0][0] == "error" and "UndefinedTable" in rows[0][1]


@pytest.mark.parametrize("sql", ["SELECT * FROM audit.query_log", "DELETE FROM audit.query_log"])
def test_audit_writer_cannot_read_or_delete(sql):
    with psycopg.connect(get_settings().audit_conninfo) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(sql)


def test_agent_ro_cannot_read_audit():
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        run_query("SELECT * FROM audit.query_log")
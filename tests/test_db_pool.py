import psycopg
import pytest

from app.core.config import get_settings
from app.db.pool import close_pool, run_query


@pytest.fixture(autouse=True, scope="module")
def _close_pool_after():
    yield
    close_pool()


def test_select_one():
    cols, rows = run_query("SELECT 1 AS x")
    assert cols == ["x"] and rows == [(1,)]


def test_runs_as_agent_ro():
    _, rows = run_query("SELECT current_user")
    assert rows == [(get_settings().postgres_readonly_user,)]


def test_search_path_is_analytics():
    _, rows = run_query("SELECT count(*) FROM orders", user_id="admin_all")
    assert rows[0][0] > 0


def test_write_is_blocked():
    with pytest.raises((psycopg.errors.ReadOnlySqlTransaction, psycopg.errors.InsufficientPrivilege)):
        run_query("CREATE TABLE analytics.hack (x int)")


def test_statement_timeout():
    with pytest.raises(psycopg.errors.QueryCanceled):
        run_query("SELECT pg_sleep(6)")
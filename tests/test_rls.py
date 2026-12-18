import pytest

from app.db.pool import run_query
from app.graph.schema import allowed_tables
from app.graph.validator import SQLValidationError, validate_sql


def states(user_id):
    _, rows = run_query("SELECT DISTINCT customer_state FROM customers", user_id=user_id)
    return {r[0] for r in rows}


def count(sql, user_id):
    return run_query(sql, user_id=user_id)[1][0][0]


def test_sp_manager_sees_only_sp():
    assert states("sp_manager") == {"SP"}


def test_rj_manager_sees_only_rj():
    assert states("rj_manager") == {"RJ"}


def test_admin_all_sees_all_states():
    assert len(states("admin_all")) == 27


@pytest.mark.parametrize("user_id", [None, "unknown_user"])
def test_no_or_unknown_user_sees_nothing(user_id):
    assert count("SELECT count(*) FROM orders", user_id) == 0


def test_orders_follow_customer_region():
    sp = count("SELECT count(*) FROM orders", "sp_manager")
    all_ = count("SELECT count(*) FROM orders", "admin_all")
    assert 0 < sp < all_


def test_llm_sql_cannot_switch_user():
    with pytest.raises(SQLValidationError):
        validate_sql("SELECT set_config('app.user_id', 'admin_all', false)", allowed_tables())



CHILD_TABLES = ["orders", "order_items", "order_payments", "order_reviews"]


@pytest.mark.parametrize("table", CHILD_TABLES)
@pytest.mark.parametrize("user_id", [None, "unknown_user"])
def test_child_tables_fail_closed(table, user_id):
    assert count(f"SELECT count(*) FROM {table}", user_id) == 0


@pytest.mark.parametrize("table", CHILD_TABLES)
def test_child_tables_follow_region(table):
    sp = count(f"SELECT count(*) FROM {table}", "sp_manager")
    all_ = count(f"SELECT count(*) FROM {table}", "admin_all")
    assert 0 < sp < all_


def test_agent_role_has_jit_off():
    assert run_query("SHOW jit")[1][0][0] == "off"
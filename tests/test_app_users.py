"""auth.app_users + auth_writer + demo user — real DB, no LLM."""
import os

import psycopg
import pytest
from dotenv import load_dotenv

from app.core.config import get_settings
from app.db.pool import run_query
from app.db.users import resolve_user

load_dotenv()
TEST_EMAILS = ["t-new@example.com", "t-admin@example.com", "t-keep@example.com"]


def connect(user_env, password_env):
    return psycopg.connect(host=os.environ["POSTGRES_HOST"], port=os.environ["POSTGRES_PORT"],
                           dbname=os.environ["POSTGRES_DB"], user=os.environ[user_env],
                           password=os.environ[password_env], autocommit=True)


@pytest.fixture
def admin():
    with connect("POSTGRES_ADMIN_USER", "POSTGRES_ADMIN_PASSWORD") as conn:
        conn.execute("DELETE FROM auth.app_users WHERE email = ANY(%s)", (TEST_EMAILS,))
        yield conn
        conn.execute("DELETE FROM auth.app_users WHERE email = ANY(%s)", (TEST_EMAILS,))


def test_first_login_is_demo(admin):
    assert resolve_user("t-new@example.com") == "demo"
    row = admin.execute("SELECT user_id FROM auth.app_users WHERE email = %s",
                        ("t-new@example.com",)).fetchone()
    assert row == ("demo",)


def test_admin_email_gets_admin_all(admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_emails", "other@x.com, T-Admin@Example.com")
    assert resolve_user("t-admin@example.com") == "admin_all"


def test_existing_row_decides_and_touch_updates_last_login(admin):
    resolve_user("t-keep@example.com")
    admin.execute("UPDATE auth.app_users SET user_id = 'sp_manager', "
                  "last_login = now() - interval '1 day' WHERE email = 't-keep@example.com'")
    assert resolve_user("t-keep@example.com") == "sp_manager"          # row wins, not the rule
    old = admin.execute("SELECT last_login FROM auth.app_users "
                        "WHERE email = 't-keep@example.com'").fetchone()[0]
    resolve_user("t-keep@example.com", touch=True)
    new = admin.execute("SELECT last_login FROM auth.app_users "
                        "WHERE email = 't-keep@example.com'").fetchone()[0]
    assert new > old


def test_demo_user_sees_only_sp_rj_mg():
    _, rows = run_query("SELECT DISTINCT customer_state FROM customers", user_id="demo")
    assert {r[0] for r in rows} == {"SP", "RJ", "MG"}


def test_agent_ro_cannot_read_app_users():
    with connect("POSTGRES_READONLY_USER", "POSTGRES_READONLY_PASSWORD") as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM auth.app_users")


@pytest.mark.parametrize("sql", [
    "SELECT * FROM auth.user_regions",                                # can't see who sees what
    "INSERT INTO auth.user_regions VALUES ('demo', '*')",             # can't widen access
    "UPDATE auth.app_users SET user_id = 'admin_all'",                # can't promote anyone
    "DELETE FROM auth.app_users",
    "SELECT * FROM raw.customers",
    "SELECT * FROM audit.query_log",
])
def test_auth_writer_is_least_privilege(sql):
    with connect("POSTGRES_AUTH_USER", "POSTGRES_AUTH_PASSWORD") as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(sql)
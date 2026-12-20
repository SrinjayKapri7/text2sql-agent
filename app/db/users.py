"""Web-UI users: Google email → app user_id (the RLS identity). Runs as auth_writer."""
from psycopg_pool import ConnectionPool

from app.core.config import get_settings

ADMIN_USER = "admin_all"
DEMO_USER = "demo"

_pool: ConnectionPool | None = None


def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(conninfo=get_settings().auth_conninfo,
                               min_size=1, max_size=2, timeout=5, open=True)
    return _pool


def close_auth_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def resolve_user(email: str, *, touch: bool = False) -> str:
    """Email → user_id. First time: admin emails get admin_all, everyone else demo.
    After that the row in auth.app_users decides (admin can change it there).
    touch=True updates last_login (called once per login / page load, not per query)."""
    new_user_id = ADMIN_USER if email in get_settings().admin_email_set else DEMO_USER
    with _get_pool().connection() as conn:
        row = conn.execute(
            "INSERT INTO auth.app_users (email, user_id) VALUES (%s, %s) "
            "ON CONFLICT (email) DO NOTHING RETURNING user_id",
            (email, new_user_id),
        ).fetchone()
        if row:                                   # brand-new user
            return row[0]
        if touch:
            row = conn.execute(
                "UPDATE auth.app_users SET last_login = now() WHERE email = %s RETURNING user_id",
                (email,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT user_id FROM auth.app_users WHERE email = %s", (email,)
            ).fetchone()
        return row[0]
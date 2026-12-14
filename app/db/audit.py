import time

from psycopg_pool import ConnectionPool

from app.core.config import get_settings
from app.db.pool import run_query

_pool: ConnectionPool | None = None

INSERT_SQL = """
INSERT INTO audit.query_log (user_id, question, sql, status, row_count, duration_ms, error)
VALUES (%s, %s, %s, %s, %s, %s, %s)
"""


def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(conninfo=get_settings().audit_conninfo, min_size=1, max_size=2, timeout=5, open=True)
    return _pool


def close_audit_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def log_query(*, user_id: str | None, question: str | None, sql: str, status: str,
              row_count: int | None = None, duration_ms: int | None = None, error: str | None = None) -> None:
    with _get_pool().connection() as conn:
        conn.execute(INSERT_SQL, (user_id, question, sql, status, row_count, duration_ms, error))


def run_logged(sql: str, *, question: str | None, user_id: str | None) -> tuple[list[str], list[tuple]]:
    """Run SQL as agent_ro and write an audit row for it. No audit row → no result."""
    start = time.perf_counter()
    try:
        cols, rows = run_query(sql, user_id=user_id)
    except Exception as e:
        log_query(user_id=user_id, question=question, sql=sql, status="error",
                  duration_ms=_ms(start), error=f"{type(e).__name__}: {e}"[:500])
        raise
    log_query(user_id=user_id, question=question, sql=sql, status="ok",
              row_count=len(rows), duration_ms=_ms(start))
    return cols, rows


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)
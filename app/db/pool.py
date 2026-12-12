from psycopg_pool import ConnectionPool

from app.core.config import get_settings

_pool: ConnectionPool | None = None


def get_pool() -> ConnectionPool:
    """One shared pool per process, created on first use."""
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            conninfo=get_settings().ro_conninfo,
            min_size=1,
            max_size=5,
            timeout=10,  # seconds to wait for a free connection
            open=True,
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def run_query(sql: str) -> tuple[list[str], list[tuple]]:
    """Run one SQL statement as agent_ro. Returns (column names, rows)."""
    with get_pool().connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            if cur.description is None:
                return [], []
            cols = [d.name for d in cur.description]
            return cols, cur.fetchall()
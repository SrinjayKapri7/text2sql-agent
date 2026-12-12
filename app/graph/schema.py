from functools import lru_cache

from app.db.pool import run_query

SCHEMA_SQL = """
SELECT table_name, column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'analytics'
ORDER BY table_name, ordinal_position
"""


@lru_cache
def _load() -> dict[str, list[str]]:
    _, rows = run_query(SCHEMA_SQL)
    tables: dict[str, list[str]] = {}
    for table, col, dtype in rows:
        tables.setdefault(table, []).append(f"{col} {dtype}")
    return tables


def get_schema_text() -> str:
    """e.g. 'orders(order_id text, order_status text, ...)' one line per view."""
    return "\n".join(f"{t}({', '.join(cols)})" for t, cols in _load().items())


def allowed_tables() -> set[str]:
    """View names agent_ro can read. Used by the validator in step 3."""
    return set(_load())
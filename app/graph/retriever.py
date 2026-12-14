# app/graph/retriever.py
from functools import lru_cache

from langchain_openai import OpenAIEmbeddings

from app.core.config import get_settings
from app.db.pool import get_pool
from app.graph.schema import _load, allowed_tables

TOP_K = 8   # nearest description rows to look at

SEARCH_SQL = """
SELECT table_name
FROM rag.schema_docs
ORDER BY embedding OPERATOR(public.<=>) %s::public.vector
LIMIT %s
"""

DOCS_SQL = """
SELECT table_name, column_name, content
FROM rag.schema_docs
WHERE table_name = ANY(%s)
ORDER BY table_name, column_name
"""


@lru_cache
def _embedder() -> OpenAIEmbeddings:
    s = get_settings()
    return OpenAIEmbeddings(model=s.openai_embedding_model, api_key=s.openai_api_key)


def retrieve_tables(question: str, k: int = TOP_K) -> list[str]:
    """Tables whose descriptions are closest to the question."""
    vec = _embedder().embed_query(question)
    with get_pool().connection() as conn:
        rows = conn.execute(SEARCH_SQL, (str(vec), k)).fetchall()

    tables: list[str] = []
    for (t,) in rows:
        if t in allowed_tables() and t not in tables:   # safety: only real views
            tables.append(t)

    # orders links customers to items/payments/reviews → add it if 2+ tables
    if len(tables) >= 2 and "orders" not in tables:
        tables.append("orders")
    return tables


def get_relevant_schema(question: str) -> str:
    """Schema text for the prompt: only the retrieved tables, with descriptions."""
    tables = retrieve_tables(question)
    with get_pool().connection() as conn:
        rows = conn.execute(DOCS_SQL, (tables,)).fetchall()

    desc = {(t, c): text for t, c, text in rows}
    types = _load()                       # {"orders": ["order_id text", ...]}

    lines: list[str] = []
    for t in tables:
        lines.append(f"{t}: {desc.get((t, ''), '')}")
        for col_type in types[t]:
            col = col_type.split(" ", 1)[0]
            note = desc.get((t, col), "")
            lines.append(f"  - {col_type}" + (f"  -- {note}" if note else ""))
    return "\n".join(lines)
# app/graph/retriever.py
from functools import lru_cache

from langchain_openai import OpenAIEmbeddings

from app.core.config import get_settings
from app.core.tracing import embedding_span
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

FEWSHOT_SQL = """
SELECT question, sql
FROM rag.fewshot
ORDER BY embedding OPERATOR(public.<=>) %s::public.vector
LIMIT %s
"""


@lru_cache
def _embedder() -> OpenAIEmbeddings:
    s = get_settings()
    return OpenAIEmbeddings(model=s.openai_embedding_model, api_key=s.openai_api_key)


def retrieve_tables(question: str, k: int = TOP_K) -> list[str]:
    """Tables whose descriptions are closest to the question."""
    vec = embed_query(question)
    with get_pool().connection() as conn:
        rows = conn.execute(SEARCH_SQL, (str(vec), k)).fetchall()

    tables: list[str] = []
    for (t,) in rows:
        if t in allowed_tables() and t not in tables:   # safety: only real views
            tables.append(t)

    # orders links customers to items/payments/reviews → add it if 2+ tables
    if len(tables) >= 2 and "orders" not in tables:
        tables.append("orders")
    # The state and city of an order, payment or review are in customers. "orders from GO" doesn't say
    # "customer", so the search can miss it. Only a candidate: the picker still decides.
    if "orders" in tables and "customers" not in tables:
        tables.append("customers")
    return tables


def _docs(tables: list[str]) -> dict[tuple[str, str], str]:
    with get_pool().connection() as conn:
        rows = conn.execute(DOCS_SQL, (tables,)).fetchall()
    return {(t, c): text for t, c, text in rows}


def table_cards(tables: list[str]) -> str:
    """Short list for the picker: table description + column names."""
    desc, types = _docs(tables), _load()
    return "\n".join(
        f"- {t}: {desc.get((t, ''), '')} | columns: "
        + ", ".join(ct.split(' ', 1)[0] for ct in types[t])
        for t in tables
    )


def schema_for_tables(tables: list[str]) -> str:
    """Full schema text for generate_sql: columns, types, descriptions."""
    desc, types = _docs(tables), _load()
    lines: list[str] = []
    for t in tables:
        lines.append(f"{t}: {desc.get((t, ''), '')}")
        for col_type in types[t]:
            col = col_type.split(" ", 1)[0]
            note = desc.get((t, col), "")
            lines.append(f"  - {col_type}" + (f"  -- {note}" if note else ""))
    return "\n".join(lines)


def get_relevant_schema(question: str) -> str:
    return schema_for_tables(retrieve_tables(question))


@lru_cache(maxsize=256)
def embed_query(question: str) -> list[float]:
    """One OpenAI call per new question (repeats come from lru_cache: no call, no cost, no span)."""
    with embedding_span(get_settings().openai_embedding_model, question) as done:
        vec = _embedder().embed_query(question)
        done(len(vec))
    return vec


def get_examples(question: str, k: int = 3) -> str:
    """Top-k vetted examples closest to the question, formatted for the prompt."""
    with get_pool().connection() as conn:
        rows = conn.execute(FEWSHOT_SQL, (str(embed_query(question)), k)).fetchall()
    return "\n\n".join(f"Q: {q}\nSQL: {sql}" for q, sql in rows)

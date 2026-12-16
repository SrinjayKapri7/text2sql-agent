"""Embed app/graph/schema_docs.py and save it into rag.schema_docs.
Runs as ADMIN (only admin may write rag). Re-run after editing descriptions.
Run from project root:  uv run python -m scripts.build_schema_index
"""
import os
from pathlib import Path

import numpy as np
import psycopg
from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings
from pgvector.psycopg import register_vector

from app.core.config import get_settings
from app.graph.schema_docs import DOCS

from app.graph.fewshot_examples import EXAMPLES

ROOT = Path(__file__).resolve().parents[1]

UPSERT = """
INSERT INTO rag.schema_docs (table_name, column_name, content, embedding)
VALUES (%s, %s, %s, %s)
ON CONFLICT (table_name, column_name)
DO UPDATE SET content = EXCLUDED.content, embedding = EXCLUDED.embedding
"""

FEWSHOT_UPSERT = """
INSERT INTO rag.fewshot (question, sql, embedding)
VALUES (%s, %s, %s)
ON CONFLICT (question) DO UPDATE SET sql = EXCLUDED.sql, embedding = EXCLUDED.embedding
"""


def connect_admin() -> psycopg.Connection:
    load_dotenv(ROOT / ".env")
    return psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_ADMIN_USER"],
        password=os.environ["POSTGRES_ADMIN_PASSWORD"],
    )


def main() -> None:
    s = get_settings()
    embedder = OpenAIEmbeddings(
        model=s.openai_embedding_model,
        api_key=s.openai_api_key,
    )

    # embed "table.column: description" so names also match the question
    texts = [
        f"{t}.{c}: {content}" if c else f"{t}: {content}"
        for t, c, content in DOCS
    ]
    vectors = embedder.embed_documents(texts)        # one API call for all rows

    with connect_admin() as conn:                     # one transaction
        register_vector(conn)
        with conn.cursor() as cur:
            for (table, column, content), vec in zip(DOCS, vectors):
                cur.execute(UPSERT, (table, column, content, np.array(vec)))

            # remove rows that are no longer in DOCS
            keys = {(t, c) for t, c, _ in DOCS}
            cur.execute("SELECT table_name, column_name FROM rag.schema_docs")
            for t, c in cur.fetchall():
                if (t, c) not in keys:
                    cur.execute(
                        "DELETE FROM rag.schema_docs WHERE table_name=%s AND column_name=%s",
                        (t, c),
                    )
            
            # ---- few-shot examples ----
            ex_vectors = embedder.embed_documents([q for q, _ in EXAMPLES])
            for (q, sql), vec in zip(EXAMPLES, ex_vectors):
                cur.execute(FEWSHOT_UPSERT, (q, sql, np.array(vec)))
            cur.execute(
                "DELETE FROM rag.fewshot WHERE NOT (question = ANY(%s))",
                ([q for q, _ in EXAMPLES],),
            )

    print(f"Indexed {len(DOCS)} schema docs and {len(EXAMPLES)} few-shot examples.")


if __name__ == "__main__":
    main()
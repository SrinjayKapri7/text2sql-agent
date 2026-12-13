# tests/test_e2e.py
import os

import psycopg
import pytest

from app.graph.graph import build_graph
from app.graph.nodes import validate


def _last_audit(user_id: str):
    conn = psycopg.connect(
        host="127.0.0.1", port=5433,
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_ADMIN_USER"],
        password=os.environ["POSTGRES_ADMIN_PASSWORD"],
    )
    with conn:
        return conn.execute(
            "SELECT status, sql FROM audit.query_log "
            "WHERE user_id = %s ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()


@pytest.mark.llm
def test_e2e_question_returns_rows_and_audits_ok():
    out = build_graph().invoke(
        {"question": "How many orders are there?", "user_id": "e2e"}
    )
    assert not out.get("error")
    assert len(out["rows"]) == 1
    status, _ = _last_audit("e2e")
    assert status == "ok"


def test_blocked_sql_is_audited():
    out = validate(
        {"question": "x", "sql": "DELETE FROM analytics.orders", "user_id": "e2e-b"}
    )
    assert out["error"]
    assert out["sql"] == ""
    status, sql = _last_audit("e2e-b")
    assert status == "blocked"
    assert "DELETE" in sql
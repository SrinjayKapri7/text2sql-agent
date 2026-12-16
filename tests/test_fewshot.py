import psycopg
import pytest

from app.db.pool import run_query
from app.graph.fewshot_examples import EXAMPLES
from app.graph.retriever import get_examples
from app.graph.schema import allowed_tables
from app.graph.validator import validate_sql


@pytest.mark.parametrize("question, sql", EXAMPLES)
def test_every_example_is_safe_and_runs(question, sql):
    safe = validate_sql(sql, allowed_tables())        # vetted: passes the validator
    _, rows = run_query(safe, user_id="admin_all")    # and really works on the DB
    assert len(rows) > 0


@pytest.mark.llm
def test_similar_example_is_retrieved():
    assert "How many orders are there?" in get_examples("how many orders were placed in total")


def test_agent_ro_cannot_write_fewshot():
    with pytest.raises(psycopg.Error):
        run_query("DELETE FROM rag.fewshot")
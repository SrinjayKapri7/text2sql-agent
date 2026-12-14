import psycopg
import pytest

from app.db.pool import run_query
from app.graph.retriever import get_relevant_schema, retrieve_tables
from app.graph.schema import allowed_tables


@pytest.mark.llm
@pytest.mark.parametrize("question, needed", [
    ("Which payment method is used most in SP?", {"order_payments", "customers"}),
    ("Top 5 product categories by total revenue", {"products", "order_items"}),
    ("Average review score per month", {"order_reviews", "orders"}),
])
def test_retrieval_recall(question, needed):
    assert needed <= set(retrieve_tables(question))


@pytest.mark.llm
def test_retrieved_tables_are_allowed_views():
    assert set(retrieve_tables("How many customers per state?")) <= allowed_tables()


@pytest.mark.llm
def test_relevant_schema_hides_sensitive_columns():
    text = get_relevant_schema("Show customer email and phone numbers")
    for col in ("customer_email", "customer_phone", "review_comment_message"):
        assert col not in text


def test_agent_ro_cannot_write_rag():
    with pytest.raises(psycopg.Error):
        run_query("DELETE FROM rag.schema_docs")
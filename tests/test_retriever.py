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


def test_customers_is_always_a_candidate_next_to_orders(monkeypatch):
    """"orders from GO" doesn't say 'customer', but the state is in customers."""
    from contextlib import nullcontext
    from types import SimpleNamespace

    from app.graph import retriever

    found = SimpleNamespace(execute=lambda *a: SimpleNamespace(
        fetchall=lambda: [("order_reviews",), ("orders",), ("order_reviews",)]))
    monkeypatch.setattr(retriever, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(retriever, "get_pool",
                        lambda: SimpleNamespace(connection=lambda: nullcontext(found)))
    monkeypatch.setattr(retriever, "allowed_tables", lambda: {"orders", "order_reviews", "customers"})
    assert set(retrieve_tables("average review score of orders from GO")) == {
        "orders", "order_reviews", "customers"}

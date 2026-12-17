import pytest

from app.graph.nodes import pick_tables
from app.graph.retriever import retrieve_tables

pytestmark = pytest.mark.llm


def picked(q):
    return set(pick_tables({"question": q})["tables"])


def test_picker_drops_extra_tables():
    t = picked("Which payment method is used most in SP?")
    assert {"order_payments", "customers"} <= t
    assert "sellers" not in t


def test_picker_category_revenue():
    t = picked("Top 5 product categories by total revenue")
    assert {"products", "order_items"} <= t
    assert "customers" not in t


def test_picker_only_returns_real_views():
    from app.graph.schema import allowed_tables
    assert picked("Average review score per month") <= allowed_tables()
"""Langfuse tracing: PII never leaves the server, rows are never traced, one answer = one trace.
No network: spans go to an in-memory exporter instead of Langfuse Cloud."""
import json
from typing import TypedDict

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langfuse import Langfuse
from langgraph.graph import END, START, StateGraph
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.api import query as query_api
from app.core import tracing
from app.core.config import get_settings
from app.main import app

EXPORTER = InMemorySpanExporter()
LF = Langfuse(public_key="pk-lf-test", secret_key="sk-lf-test", base_url="http://127.0.0.1:9",
              span_exporter=EXPORTER, mask=tracing.mask_pii)


@pytest.fixture
def traced(monkeypatch):
    """Tracing ON, but into memory."""
    EXPORTER.clear()
    monkeypatch.setattr(tracing, "get_langfuse", lambda: LF)
    yield EXPORTER


def spans():
    LF.flush()
    return EXPORTER.get_finished_spans()


# ---------- the mask ----------
def test_rows_are_never_traced_only_counted():
    out = tracing.mask_pii(data={"rows": [("ana@shop.com", 1), ("b", 2)], "columns": ["email", "n"]})
    assert out == {"rows": "<2 rows hidden>", "columns": ["email", "n"]}


def test_pii_is_masked_in_nested_text():
    data = {"messages": [{"role": "user",
                          "content": "orders of ana@shop.com, +1 415 555 2671, cpf 123.456.789-09"}]}
    text = json.dumps(tracing.mask_pii(data=data))
    assert "ana@shop.com" not in text and "555 2671" not in text and "789-09" not in text
    assert "<EMAIL_ADDRESS>" in text


def test_card_number_is_masked():
    assert "4111" not in tracing.mask_pii(data="paid with 4111 1111 1111 1111")


def test_sql_numbers_and_flags_stay_readable():
    sql = ("SELECT count(*) FROM orders WHERE order_purchase_timestamp >= '2018-01-01' "
           "AND order_purchase_timestamp < '2018-02-01' LIMIT 100")
    data = {"sql": sql, "attempts": 2, "cache_hit": False, "route": "hard", "x": None}
    assert tracing.mask_pii(data=data) == data


def test_mask_failure_hides_the_text(monkeypatch):
    import app.graph.output_guard as og

    def boom(_):
        raise RuntimeError("presidio down")
    monkeypatch.setattr(og, "redact", boom)
    tracing._clean_text.cache_clear()
    try:
        assert tracing.mask_pii(data={"q": "ana@shop.com"}) == {"q": "<hidden: PII check failed>"}
    finally:
        tracing._clean_text.cache_clear()


def test_unknown_objects_become_masked_text():
    class Msg:
        def __str__(self):
            return "mail me at ana@shop.com"
    assert tracing.mask_pii(data=[Msg()]) == ["mail me at <EMAIL_ADDRESS>"]


# ---------- tracing off ----------
def test_tracing_off_means_no_config(monkeypatch):
    monkeypatch.setattr(tracing, "get_langfuse", lambda: None)
    assert tracing.new_trace_id() is None
    assert tracing.graph_config(None, user_id="demo") == {}


def test_tests_never_trace_by_default():
    assert get_settings().tracing_enabled is False        # tests/conftest.py


# ---------- a real (tiny) LangGraph, traced ----------
class S(TypedDict, total=False):
    question: str
    sql: str
    rows: list
    error: str | None


def tiny_graph():
    llm = FakeListChatModel(responses=["SELECT customer_city FROM customers LIMIT 100"])

    def generate(s):
        return {"sql": llm.invoke([("system", "rules"), ("human", s["question"])]).content}

    def run(s):
        return {"rows": [("ana@shop.com", "Sao Paulo")], "error": None}

    g = StateGraph(S)
    g.add_node("generate", generate)
    g.add_node("run", run)
    g.add_edge(START, "generate")
    g.add_edge("generate", "run")
    g.add_edge("run", END)
    return g.compile()


def test_one_answer_is_one_trace_with_user_and_session(traced):
    tid = tracing.new_trace_id()
    cfg = tracing.graph_config(tid, user_id="demo", session_id="conv-1", tags=["api"])
    tiny_graph().invoke({"question": "cities of ana@shop.com"}, config=cfg)
    got = spans()
    names = {s.name for s in got}
    assert {"text2sql", "generate", "run", "FakeListChatModel"} <= names
    assert {format(s.context.trace_id, "032x") for s in got} == {tid}
    for s in got:
        assert s.attributes["user.id"] == "demo" and s.attributes["session.id"] == "conv-1"
    everything = json.dumps([dict(s.attributes) for s in got], default=str)
    assert "ana@shop.com" not in everything                    # not in prompt, input, output
    assert "Sao Paulo" not in everything                       # rows never traced
    assert "<1 rows hidden>" in everything


def test_streamed_answer_stays_in_one_trace(traced, monkeypatch):
    """FastAPI streams step by step; every step must still land in the same trace."""
    monkeypatch.setattr(query_api, "get_graph", tiny_graph)
    key = get_settings().api_key_list[0]
    r = TestClient(app).post("/v1/query/stream", json={"question": "cities please"},
                             headers={"X-API-Key": key})
    result = json.loads(r.text.strip().split("\n\n")[-1].split("data: ", 1)[1])
    assert result["status"] == "ok" and result["trace_id"]
    got = spans()
    assert len(got) >= 4
    assert {format(s.context.trace_id, "032x") for s in got} == {result["trace_id"]}
    roots = [s for s in got if s.attributes.get("langfuse.internal.as_root")]
    assert [s.name for s in roots] == ["text2sql"]              # one root ...
    ids = {s.context.span_id for s in got}
    assert all(s.parent.span_id in ids for s in got if s is not roots[0])   # ... all others nested


def test_json_answer_returns_trace_id(traced, monkeypatch):
    monkeypatch.setattr(query_api, "get_graph", tiny_graph)
    key = get_settings().api_key_list[0]
    body = TestClient(app).post("/v1/query", json={"question": "cities"},
                                headers={"X-API-Key": key}).json()
    assert body["trace_id"] and len(body["trace_id"]) == 32
    assert {format(s.context.trace_id, "032x") for s in spans()} == {body["trace_id"]}

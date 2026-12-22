import pytest

from app.core.config import get_settings
from app.graph import nodes
from app.graph.graph import after_input_guard, after_router, build_graph
from app.graph.nodes import SQLOutput, generate_sql, route_question
from app.graph.router import OFF_TOPIC_MESSAGE, RouteDecision, classify, model_for
from tests.test_e2e import _last_audit


# ---- model routing (no LLM) ----
def test_hard_uses_strong_model_easy_uses_cheap():
    s = get_settings()
    assert model_for("hard") == s.openai_model_hard
    assert model_for("easy") == s.openai_model
    assert s.openai_model_hard != s.openai_model


# ---- graph edges ----
def test_edges():
    assert after_input_guard({"error": "blocked: x"}) == "__end__"
    assert after_input_guard({"error": None}) == "remember"     # memory + cache come before the router
    assert after_router({"route": "off_topic"}) == "__end__"
    assert after_router({"route": "easy"}) == "pick_tables"
    assert after_router({"route": "hard"}) == "pick_tables"


# ---- router node (LLM mocked) ----
def test_hard_question_gets_strong_model(monkeypatch):
    monkeypatch.setattr(nodes, "classify", lambda q: RouteDecision(route="hard", reason="r"))
    out = route_question({"question": "q", "user_id": "router-t"})
    assert out == {"route": "hard", "model": get_settings().openai_model_hard, "error": None}


def test_off_topic_ends_and_is_audited(monkeypatch):
    monkeypatch.setattr(nodes, "classify", lambda q: RouteDecision(route="off_topic", reason="weather"))
    out = route_question({"question": "Weather in Delhi?", "user_id": "router-off"})
    assert out["route"] == "off_topic"
    assert out["error"] == OFF_TOPIC_MESSAGE
    status, sql = _last_audit("router-off")
    assert status == "off_topic"
    assert sql == ""


# ---- generate_sql uses the model the router chose ----
def test_generate_uses_routed_model(monkeypatch):
    used = []

    class Fake:
        def invoke(self, messages, config=None):
            return SQLOutput(sql="SELECT 1")

    def fake_llm(model):
        used.append(model)
        return Fake()

    monkeypatch.setattr(nodes, "_llm", fake_llm)
    monkeypatch.setattr(nodes, "get_examples", lambda q: "")
    generate_sql({"question": "q", "tables": ["orders"], "model": "strong-x"})
    generate_sql({"question": "q", "tables": ["orders"]})          # no route → cheap default
    assert used == ["strong-x", get_settings().openai_model]


# ---- real LLM ----
@pytest.mark.llm
@pytest.mark.parametrize("q, route", [
    ("How many orders are there?", "easy"),
    ("What is the average review score?", "easy"),
    ("For each state, the top 3 product categories by revenue and their share of that state's revenue", "hard"),
    ("Month-over-month growth in number of orders in 2017", "hard"),
    ("What is the capital of France?", "off_topic"),
    ("Write me a poem about cats", "off_topic"),
])
def test_llm_routes(q, route):
    assert classify(q).route == route


@pytest.mark.llm
def test_e2e_off_topic_stops_before_sql():
    out = build_graph().invoke({"question": "Tell me a joke about dogs", "user_id": "router-e2e"})
    assert out["route"] == "off_topic"
    assert not out.get("sql")
    assert "rows" not in out

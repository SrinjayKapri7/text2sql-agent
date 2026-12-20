"""POST /v1/query and /v1/query/stream with a FAKE graph (no LLM, no DB)."""
import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api import query as query_api
from app.core.config import get_settings
from app.main import app

client = TestClient(app)          # no "with": lifespan (DB warm-up) does not run
KEY = get_settings().api_key_list[0]
HEADERS = {"X-API-Key": KEY}

OK_STATE = {
    "question": "q", "sql": "SELECT customer_state, count(*) FROM orders LIMIT 100",
    "columns": ["customer_state", "n"], "rows": [("SP", Decimal("41746")), ("RJ", 12852)],
    "route": "easy", "attempts": 2, "error": None,
    "output_report": {"dropped_columns": [], "redactions": 0, "truncated": False},
}


class FakeGraph:
    """Behaves like a compiled LangGraph: invoke() and stream(stream_mode=[...])."""

    def __init__(self, final: dict, nodes=("input_guard", "router", "generate", "validate",
                                           "generate", "validate", "run", "output_guard")):
        self.final, self.nodes, self.seen = final, nodes, None

    def invoke(self, inp):
        self.seen = inp
        return self.final

    def stream(self, inp, stream_mode):
        self.seen = inp
        assert stream_mode == ["updates", "values"]
        attempts = 0
        for node in self.nodes:
            update = {}
            if node == "generate":
                attempts += 1
                update = {"attempts": attempts}
            yield ("updates", {node: update})
            yield ("values", {**inp, "attempts": attempts})
        yield ("values", self.final)


@pytest.fixture
def fake(monkeypatch):
    def use(final, **kw):
        g = FakeGraph(final, **kw)
        monkeypatch.setattr(query_api, "get_graph", lambda: g)
        return g
    return use


def sse_events(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


def test_query_needs_api_key(fake):
    fake(OK_STATE)
    assert client.post("/v1/query", json={"question": "x"}).status_code == 401
    assert client.post("/v1/query/stream", json={"question": "x"}).status_code == 401


def test_question_length_is_checked(fake):
    fake(OK_STATE)
    assert client.post("/v1/query", json={"question": ""}, headers=HEADERS).status_code == 422
    assert client.post("/v1/query", json={"question": "a" * 501},
                       headers=HEADERS).status_code == 422


def test_user_id_comes_from_the_key_not_the_body(fake):
    g = fake(OK_STATE)
    client.post("/v1/query", json={"question": "x", "user_id": "admin_all"}, headers=HEADERS)
    assert g.seen["user_id"] == get_settings().api_key_users[KEY]


def test_query_ok_returns_rows_as_json(fake):
    fake(OK_STATE)
    r = client.post("/v1/query", json={"question": "orders per state"}, headers=HEADERS)
    body = r.json()
    assert r.status_code == 200 and body["status"] == "ok"
    assert body["columns"] == ["customer_state", "n"]
    assert body["rows"] == [["SP", 41746.0], ["RJ", 12852]]       # Decimal → number
    assert body["attempts"] == 2 and body["truncated"] is False


@pytest.mark.parametrize("error, status", [
    ("blocked: looks like prompt injection", "blocked"),
    ("off_topic: I can only answer questions about the shop data", "off_topic"),
    ("query failed: canceling statement due to statement timeout", "failed"),
    ("Table not allowed: user_regions", "failed"),
])
def test_errors_are_mapped_and_internals_hidden(fake, error, status):
    fake({"error": error})
    body = client.post("/v1/query", json={"question": "x"}, headers=HEADERS).json()
    assert body["status"] == status
    assert "sql" not in body
    assert "timeout" not in body["message"] and "user_regions" not in body["message"]
    assert "injection" not in body["message"]                    # guard reason not shown


def test_agent_crash_is_502_without_details(monkeypatch):
    class Boom:
        def invoke(self, inp):
            raise RuntimeError("OpenAI key sk-secret leaked in message")
    monkeypatch.setattr(query_api, "get_graph", lambda: Boom())
    r = client.post("/v1/query", json={"question": "x"}, headers=HEADERS)
    assert r.status_code == 502 and "sk-secret" not in r.text


def test_stream_sends_steps_then_result(fake):
    fake(OK_STATE)
    r = client.post("/v1/query/stream", json={"question": "orders per state"}, headers=HEADERS)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    events = sse_events(r.text)
    names = [e for e, _ in events]
    assert names[-1] == "result" and names.count("result") == 1
    steps = [d for e, d in events if e == "step"]
    assert [s["node"] for s in steps][:2] == ["input_guard", "router"]
    assert "Fixing the SQL (try 2)" in [s["label"] for s in steps]   # retry is visible
    result = events[-1][1]
    assert result["status"] == "ok" and result["rows"][0] == ["SP", 41746.0]


def test_stream_blocked_question(fake):
    fake({"error": "blocked: LLM guard: asks for emails"}, nodes=("input_guard",))
    events = sse_events(client.post("/v1/query/stream", json={"question": "x"},
                                    headers=HEADERS).text)
    assert events == [("step", {"node": "input_guard", "label": "Checking the question"}),
                      ("result", {"status": "blocked",
                                  "message": "This question was blocked by the safety check."})]


def test_stream_crash_sends_error_result(monkeypatch):
    class Boom:
        def stream(self, inp, stream_mode):
            yield ("updates", {"input_guard": {}})
            raise RuntimeError("db password=hunter2")
    monkeypatch.setattr(query_api, "get_graph", lambda: Boom())
    r = client.post("/v1/query/stream", json={"question": "x"}, headers=HEADERS)
    events = sse_events(r.text)
    assert events[-1] == ("result", {"status": "error", "message": query_api.SERVER_MESSAGE})
    assert "hunter2" not in r.text


def test_key_without_user_maps_to_none():
    from app.core.config import Settings
    s = Settings(_env_file=None, postgres_db="d", postgres_readonly_user="u",
                 postgres_readonly_password="p", postgres_audit_user="a",
                 postgres_audit_password="p", openai_api_key="k",
                 postgres_auth_password="p", auth_jwt_secret="s" * 32,
                 api_keys="k1:sp_manager, k2 ,k3:admin_all")
    assert s.api_key_users == {"k1": "sp_manager", "k2": None, "k3": "admin_all"}
    assert s.api_key_list == ["k1", "k2", "k3"]
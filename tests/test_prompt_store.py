"""Prompt versioning + embedding cost. No network: OpenAI = a mock HTTP transport,
Langfuse prompts = fake versions, spans = in-memory exporter (tests/tracing_memory.py)."""
import json

import httpx
import pytest
from langchain_openai import ChatOpenAI
from langfuse.api import NotFoundError, Prompt_Text
from langfuse.model import TextPromptClient

from app.core import tracing
from app.graph import guardrails, nodes, prompt_store, retriever
from app.graph import router as router_mod
from app.graph.graph import build_graph
from app.graph.prompt_store import LOCAL_PROMPTS, get_prompt, to_langfuse, variables
from app.graph.prompts import SYSTEM_PROMPT
from scripts.push_prompts import push
from tests.tracing_memory import LF, spans, traced  # noqa: F401  (traced = fixture)

VERSIONS = {"sql-generator": 4, "table-picker": 2, "input-guard": 3, "router": 5,
            "follow-up-rewriter": 6}


def remote(name, text=None, version=None):
    return TextPromptClient(Prompt_Text(
        name=name, version=version or VERSIONS[name], prompt=text or to_langfuse(name),
        type="text", config={}, labels=["production"], tags=[]))


@pytest.fixture(autouse=True)
def not_paused(monkeypatch):
    monkeypatch.setattr(prompt_store, "_paused_until", 0.0)


# ---------- local copy ----------
def test_tracing_off_uses_the_local_prompt():
    p = get_prompt("sql-generator", schema="S", examples="E")
    assert p.text == SYSTEM_PROMPT.format(schema="S", examples="E")
    assert p.version is None and p.config == {}


@pytest.mark.parametrize("name", LOCAL_PROMPTS)
def test_langfuse_copy_gives_exactly_the_local_text(name):
    values = {v: f"<{v} value>" for v in variables(name)}
    assert remote(name).compile(**values) == LOCAL_PROMPTS[name].format(**values)


# ---------- Langfuse version ----------
def test_langfuse_version_is_used(traced, monkeypatch):  # noqa: F811
    monkeypatch.setattr(LF, "get_prompt", lambda name, **k: remote(name, "NEW TEXT", 7))
    p = get_prompt("router")
    assert (p.text, p.version) == ("NEW TEXT", 7)
    assert p.config["metadata"]["langfuse_prompt"].version == 7


@pytest.mark.parametrize("error", [NotFoundError(body={}), httpx.ConnectError("down")])
def test_langfuse_problem_uses_local_and_does_not_ask_again(traced, monkeypatch, error):  # noqa: F811
    calls = []

    def fail(name, **k):
        calls.append(name)
        raise error
    monkeypatch.setattr(LF, "get_prompt", fail)
    assert get_prompt("router").text == LOCAL_PROMPTS["router"]
    assert get_prompt("input-guard").version is None
    assert calls == ["router"]                       # the 2nd prompt did not wait for Langfuse


def test_bad_edit_in_langfuse_is_refused(traced, monkeypatch):  # noqa: F811
    """Someone deletes {{schema}} in the Langfuse UI → the agent keeps the safe local prompt."""
    monkeypatch.setattr(LF, "get_prompt", lambda name, **k: remote(name, "Write SQL. {{examples}}"))
    p = get_prompt("sql-generator", schema="S", examples="E")
    assert p.version is None and "S" in p.text


# ---------- push script ----------
def test_push_makes_a_new_version_only_when_text_changed():
    created = []

    class FakeLangfuse:
        def get_prompt(self, name, **k):
            if name == "router":
                raise NotFoundError(body={})                    # first time
            return remote(name, "old text" if name == "table-picker" else None)

        def create_prompt(self, *, name, prompt, labels, **k):
            created.append((name, labels))
            return remote(name, prompt, 9)

    report = push(FakeLangfuse(), "staging")
    assert sorted(created) == [("router", ["staging"]), ("table-picker", ["staging"])]
    assert report["router"] == "v9 published" and report["input-guard"] == "v3 unchanged"


# ---------- the real graph, traced ----------
ANSWERS = {
    "GuardVerdict": {"is_attack": False, "reason": "ok"},
    "Standalone": {"question": "Orders per state in 2017"},
    "RouteDecision": {"route": "easy", "reason": "simple"},
    "TablePick": {"tables": ["orders"]},
    "SQLOutput": {"sql": "SELECT count(*) FROM orders"},
}


def fake_openai(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    answer = ANSWERS[body["response_format"]["json_schema"]["name"]]
    return httpx.Response(200, json={
        "id": "x", "object": "chat.completion", "created": 1, "model": body["model"],
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": json.dumps(answer)}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}})


@pytest.fixture
def offline_agent(monkeypatch):
    """The real graph and real LangChain chains; only OpenAI, DB and Redis are faked."""
    def llm(schema, model="gpt-4o-mini"):
        http = httpx.Client(transport=httpx.MockTransport(fake_openai))
        return ChatOpenAI(model=model, api_key="x", http_client=http).with_structured_output(schema)

    class FakeEmbedder:
        def embed_query(self, q):
            return [0.0] * 1536

    monkeypatch.setattr(guardrails, "_guard_llm", lambda: llm(guardrails.GuardVerdict))
    monkeypatch.setattr(router_mod, "_router_llm", lambda: llm(router_mod.RouteDecision))
    monkeypatch.setattr(nodes, "_rewriter", lambda: llm(nodes.Standalone))
    monkeypatch.setattr(nodes, "_picker", lambda: llm(nodes.TablePick))
    monkeypatch.setattr(nodes, "_llm", lambda model: llm(nodes.SQLOutput, model))
    monkeypatch.setattr(retriever, "_embedder", FakeEmbedder)
    monkeypatch.setattr(tracing, "count_tokens", lambda model, text: 7)
    retriever.embed_query.cache_clear()

    monkeypatch.setattr(nodes, "load_history", lambda u, c: [{"question": "Orders per state", "sql": "S"}])
    monkeypatch.setattr(nodes, "save_turn", lambda *a: None)
    monkeypatch.setattr(nodes, "_scope", lambda u: "scope")
    monkeypatch.setattr(nodes, "cache_lookup", lambda *a: None)
    monkeypatch.setattr(nodes, "cache_store", lambda *a: None)
    monkeypatch.setattr(nodes, "retrieve_tables", lambda q: [retriever.embed_query(q) and "orders"])
    monkeypatch.setattr(nodes, "table_cards", lambda t: "- orders")
    monkeypatch.setattr(nodes, "schema_for_tables", lambda t: "orders: ...")
    monkeypatch.setattr(nodes, "get_examples", lambda q: "")
    monkeypatch.setattr(nodes, "allowed_tables", lambda: {"orders"})
    monkeypatch.setattr(nodes, "run_logged", lambda sql, **k: (["n"], [(99441,)]))
    yield
    retriever.embed_query.cache_clear()


def test_every_llm_call_shows_its_prompt_version(traced, monkeypatch, offline_agent):  # noqa: F811
    monkeypatch.setattr(LF, "get_prompt", lambda name, **k: remote(name))
    tid = tracing.new_trace_id()
    out = build_graph().invoke(
        {"question": "and in 2017?", "user_id": "demo", "person": "p1", "conversation_id": "c1", "use_cache": True},
        config=tracing.graph_config(tid, user_id="demo", session_id="c1"))
    assert out["rows"] == [(99441,)]

    got = spans()
    assert {format(s.context.trace_id, "032x") for s in got} == {tid}
    llm_calls = [s for s in got if s.attributes["langfuse.observation.type"] == "generation"]
    linked = [(s.attributes.get("langfuse.observation.prompt.name"),
               s.attributes.get("langfuse.observation.prompt.version"))
              for s in sorted(llm_calls, key=lambda s: s.start_time)]
    assert linked == [("input-guard", 3), ("follow-up-rewriter", 6), ("input-guard", 3),
                      ("router", 5), ("table-picker", 2), ("sql-generator", 4)]


def test_embedding_is_in_the_same_trace_with_tokens(traced, monkeypatch, offline_agent):  # noqa: F811
    monkeypatch.setattr(LF, "get_prompt", lambda name, **k: remote(name))
    tid = tracing.new_trace_id()
    build_graph().invoke(
        {"question": "and in 2017?", "user_id": "demo", "person": "p1", "conversation_id": "c1", "use_cache": True},
        config=tracing.graph_config(tid, user_id="demo", session_id="c1"))
    got = spans()
    emb = [s for s in got if s.attributes["langfuse.observation.type"] == "embedding"]
    assert len(emb) == 1                             # cache + tables + save: one real API call
    e = emb[0]
    assert format(e.context.trace_id, "032x") == tid
    parent = next(s for s in got if s.context.span_id == e.parent.span_id)
    assert parent.name == "cache"                    # nested under the step that needed it
    a = e.attributes
    assert a["langfuse.observation.model.name"] == "text-embedding-3-small"
    assert json.loads(a["langfuse.observation.usage_details"]) == {"input": 7, "total": 7}
    assert json.loads(a["langfuse.observation.output"]) == {"dimensions": 1536}   # no vector
    assert a["user.id"] == "demo" and a["session.id"] == "c1"


def test_embedding_outside_a_trace_makes_no_trace(traced, offline_agent):  # noqa: F811
    retriever.embed_query("standalone script call")
    assert spans() == ()


def test_token_count_failure_never_breaks_the_answer(monkeypatch):
    def boom(model):
        raise OSError("no network")
    monkeypatch.setattr(tracing, "_encoding", boom)
    assert tracing.count_tokens("text-embedding-3-small", "hi") is None

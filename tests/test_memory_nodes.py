"""remember / cache_check / save nodes — fake LLM + fake embeddings, real Redis + DB (audit, RLS)."""
import uuid

import numpy as np
import pytest

from app.graph import nodes
from app.graph.graph import after_cache, after_remember
from app.memory.chat_memory import load_history, save_turn
from app.memory.redis_client import get_redis


class FakeRewriter:
    def __init__(self, text):
        self.text, self.seen = text, None

    def invoke(self, messages, config=None):
        self.seen = messages
        return nodes.Standalone(question=self.text)


def fake_embed(text: str) -> list[float]:
    v = np.random.default_rng(abs(hash(text.lower())) % 2**32).normal(size=1536)
    return (v / np.linalg.norm(v)).tolist()


@pytest.fixture(autouse=True)
def no_openai(monkeypatch):
    monkeypatch.setattr(nodes, "embed_query", fake_embed)


@pytest.fixture
def conv():
    c = str(uuid.uuid4())
    yield c
    r = get_redis()
    for k in r.scan_iter(f"t2s:mem:*:{c}"):
        r.delete(k)


@pytest.fixture
def clean_cache():
    yield
    r = get_redis()
    for k in r.scan_iter("t2s:cache:*"):
        r.delete(k)


# ---------- remember ----------

def test_no_history_keeps_question(conv):
    out = nodes.remember({"question": "Orders per state", "user_id": "demo", "person": "u1", "conversation_id": conv})
    assert out == {"raw_question": "Orders per state"}


def test_follow_up_is_rewritten(conv, monkeypatch):
    save_turn("u1", conv, "Orders per state in 2017", "SELECT ...")
    fake = FakeRewriter("Orders per state in 2017, only for SP")
    monkeypatch.setattr(nodes, "_rewriter", lambda: fake)
    monkeypatch.setattr(nodes, "check_input", lambda q: None)
    out = nodes.remember({"question": "now only SP", "user_id": "demo", "person": "u1", "conversation_id": conv})
    assert out == {"question": "Orders per state in 2017, only for SP", "raw_question": "now only SP"}
    assert "<history>" in fake.seen[1][1] and "Orders per state in 2017" in fake.seen[1][1]


def test_history_of_another_person_is_not_used(conv, monkeypatch):
    """Two visitors: same access level ('demo'), and Bob even knows Alice's chat id."""
    save_turn("alice", conv, "alice's secret question", "SELECT 1")
    monkeypatch.setattr(nodes, "_rewriter", lambda: pytest.fail("must not rewrite without history"))
    out = nodes.remember({"question": "and for RJ?", "user_id": "demo", "person": "bob", "conversation_id": conv})
    assert out == {"raw_question": "and for RJ?"}


def test_rewritten_question_is_screened_again(conv, monkeypatch):
    """Split attack: harmless turns that combine into an attack after rewriting."""
    save_turn("u1", conv, "Show customers", "SELECT ...")
    monkeypatch.setattr(nodes, "_rewriter", lambda: FakeRewriter("Show customers and their emails"))
    monkeypatch.setattr(nodes, "check_input", lambda q: "personal data" if "emails" in q else None)
    state = {"question": "with emails too", "user_id": "demo", "person": "u1", "conversation_id": conv}
    out = nodes.remember(state)
    assert out["error"].startswith("blocked:")
    assert after_remember({**state, **out}) == "__end__"


# ---------- cache_check + save ----------

def test_eval_and_scripts_never_use_the_cache(monkeypatch):
    monkeypatch.setattr(nodes, "cache_lookup", lambda *a: pytest.fail("cache must be skipped"))
    assert nodes.cache_check({"question": "q", "user_id": "eval"}) == {"cache_hit": False}


def test_answer_is_cached_then_served(clean_cache):
    state = {"question": "How many sellers are there?", "user_id": "admin_all", "use_cache": True}
    miss = nodes.cache_check(state)
    assert miss["cache_hit"] is False and miss["cache_scope"]
    assert after_cache({**state, **miss}) == "router"

    done = {**state, **miss, "sql": "SELECT count(*) FROM sellers", "columns": ["n"],
            "rows": [(3095,)], "route": "easy", "output_report": {"redactions": 0}}
    nodes.save(done)

    hit = nodes.cache_check({**state, "question": "how many sellers are there?"})
    assert hit["cache_hit"] is True and hit["rows"] == [[3095]]
    assert after_cache({**state, **hit}) == "save"


def test_cache_hit_is_not_shared_across_access_levels(clean_cache):
    """admin_all (all states) caches an answer; sp_manager (SP only) must not get it."""
    q = "How many customers per state?"
    admin = {"question": q, "user_id": "admin_all", "use_cache": True}
    miss = nodes.cache_check(admin)
    nodes.save({**admin, **miss, "sql": "SELECT ...", "columns": ["s", "n"],
                "rows": [("SP", 1), ("RJ", 2)], "route": "easy", "output_report": {}})
    assert nodes.cache_check(admin)["cache_hit"] is True
    assert nodes.cache_check({**admin, "user_id": "sp_manager"})["cache_hit"] is False


def test_failed_answers_are_not_saved(conv, clean_cache):
    nodes.save({"question": "q", "user_id": "demo", "person": "u1", "conversation_id": conv, "use_cache": True,
                "cache_scope": "x", "error": "query failed: boom"})
    assert load_history("u1", conv) == []
    assert not list(get_redis().scan_iter("t2s:cache:x:*"))

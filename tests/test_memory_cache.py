"""Chat memory + semantic cache — real Redis, no LLM (vectors are made up)."""
import uuid

import numpy as np
import pytest

from app.core.config import get_settings
from app.memory import chat_memory, semantic_cache
from app.memory.chat_memory import load_history, save_turn
from app.memory.redis_client import get_redis
from app.memory.semantic_cache import lookup, scope_for, store

DIM = 1536


def vec(seed: int, noise: float = 0.0, base: int | None = None) -> list[float]:
    """Unit vector; same seed → same vector. noise > 0 → a slightly different vector."""
    v = np.random.default_rng(seed if base is None else base).normal(size=DIM)
    if noise:
        v = v + noise * np.random.default_rng(seed + 1000).normal(size=DIM)
    return (v / np.linalg.norm(v)).tolist()


ANSWER = {"sql": "SELECT 1", "columns": ["n"], "rows": [[1]], "route": "easy", "output_report": {}}


@pytest.fixture
def scope():
    """A fresh scope per test, cleaned up afterwards."""
    s = f"test-{uuid.uuid4().hex[:8]}"
    yield s
    r = get_redis()
    for k in r.scan_iter(f"t2s:cache:{s}:*"):
        r.delete(k)


@pytest.fixture
def conv():
    c = str(uuid.uuid4())
    yield c
    r = get_redis()
    for k in r.scan_iter(f"t2s:mem:*:{c}"):
        r.delete(k)


# ---------- chat memory ----------

def test_memory_keeps_last_turns_oldest_first(conv):
    n = get_settings().memory_turns
    for i in range(n + 2):
        save_turn("u1", conv, f"q{i}", f"SELECT {i}")
    history = load_history("u1", conv)
    assert [t["question"] for t in history] == [f"q{i}" for i in range(2, n + 2)]


def test_memory_is_per_user(conv):
    save_turn("alice", conv, "alice's question", "SELECT 1")
    assert load_history("bob", conv) == []                      # same conversation id, other user


def test_memory_expires(conv):
    save_turn("u1", conv, "q", "SELECT 1")
    ttl = get_redis().ttl(f"t2s:mem:u1:{conv}")
    assert 0 < ttl <= get_settings().memory_ttl_s


# ---------- semantic cache ----------

def test_same_question_same_scope_hits(scope):
    store(scope, "How many orders are there?", vec(1), ANSWER)
    hit = lookup(scope, "How many orders are there?", vec(1))
    assert hit and hit["answer"] == ANSWER and hit["similarity"] >= 0.999


def test_close_meaning_hits_far_meaning_misses(scope):
    store(scope, "How many orders are there?", vec(1), ANSWER)
    assert lookup(scope, "Count all orders", vec(1, noise=0.15)) is not None     # ~0.99 similar
    assert lookup(scope, "Average review score", vec(2)) is None                 # unrelated


def test_other_scope_never_hits(scope):
    """Cross-user leak test: an all-states answer must never reach an SP-only user."""
    all_states, sp_only = scope_for(["*"]), scope_for(["SP"])
    assert all_states != sp_only
    store(scope + all_states, "Customers per state", vec(3), ANSWER)
    assert lookup(scope + sp_only, "Customers per state", vec(3)) is None


def test_numbers_must_match(scope):
    store(scope, "Top 5 categories by revenue", vec(4), ANSWER)
    assert lookup(scope, "Top 10 categories by revenue", vec(4)) is None          # same vector!
    assert lookup(scope, "top 5 categories by revenue", vec(4)) is not None


@pytest.mark.parametrize("saved, asked", [
    ("How many orders are from SP?", "How many orders are from RJ?"),
    ("Which state has the most sellers?", "Which state has the fewest sellers?"),
    ("How many orders were delivered?", "How many orders were not delivered?"),
    ("How many orders were delivered?", "How many orders were canceled?"),
    ("Orders in TO", "Orders in SP"),
    ("How many orders are there?", "How many orders in TO?"),                      # TO = Tocantins
    ("Revenue in March 2018", "Revenue in May 2018"),
    ("Orders from sellers in SP to customers in RJ", "Orders from sellers in RJ to customers in SP"),
    ("How many orders are there?", "How many orders are there per state?"),
])
def test_one_different_word_is_a_different_question(scope, saved, asked):
    """Worst case: the embeddings are identical. The wrong answer must still never be served."""
    store(scope, saved, vec(5), ANSWER)
    assert lookup(scope, asked, vec(5)) is None
    assert lookup(scope, saved, vec(5)) is not None


@pytest.mark.parametrize("saved, asked", [
    ("How many orders were delivered?", "Show me the number of delivered orders"),
    ("Revenue per state in 2018", "What is the revenue by state in 2018?"),
    ("Which 5 states have the most sellers?", "Give me the 5 states with the most sellers"),
])
def test_other_wording_still_hits(scope, saved, asked):
    store(scope, saved, vec(6), ANSWER)
    assert lookup(scope, asked, vec(6, noise=0.15)) is not None


def test_scope_ignores_state_order():
    assert scope_for(["SP", "RJ", "MG"]) == scope_for(["MG", "SP", "RJ"])
    assert scope_for(["SP", "RJ"]) != scope_for(["SP", "RJ", "MG"])               # permission change


def test_entries_expire_and_are_capped(scope, monkeypatch):
    monkeypatch.setattr(get_settings(), "cache_max_entries", 3)
    for i in range(5):
        store(scope, f"question {chr(97 + i)}", vec(10 + i), ANSWER)
    r = get_redis()
    assert r.zcard(f"t2s:cache:{scope}:idx") == 3                                 # newest 3 kept
    assert lookup(scope, "question a", vec(10)) is None                           # oldest dropped
    key = next(r.scan_iter(f"t2s:cache:{scope}:e:*"))
    assert 0 < r.ttl(key) <= get_settings().cache_ttl_s


# ---------- Redis down → the agent still works ----------

def test_redis_down_fails_open(monkeypatch):
    import redis
    dead = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2, socket_timeout=0.2)
    monkeypatch.setattr(chat_memory, "get_redis", lambda: dead)
    monkeypatch.setattr(semantic_cache, "get_redis", lambda: dead)
    assert load_history("u1", "c1") == []
    save_turn("u1", "c1", "q", "SELECT 1")                                       # no exception
    assert lookup("s", "q", vec(1)) is None
    store("s", "q", vec(1), ANSWER)                                               # no exception

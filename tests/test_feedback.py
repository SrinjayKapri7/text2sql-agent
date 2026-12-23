"""👍/👎 → Langfuse score. Real Redis, fake Langfuse (nothing leaves the machine)."""
import secrets

import pytest
from fastapi.testclient import TestClient
from redis import RedisError

from app.api import feedback as feedback_api
from app.api import query as query_api
from app.core import tracing
from app.core.security import Identity, current_identity
from app.main import app
from app.memory import trace_owner
from app.memory.redis_client import get_redis


class FakeLangfuse:
    def __init__(self):
        self.scores = []

    def create_score(self, **kw):
        self.scores.append(kw)


@pytest.fixture
def lf(monkeypatch):
    fake = FakeLangfuse()
    monkeypatch.setattr(tracing, "get_langfuse", lambda: fake)
    return fake


@pytest.fixture
def as_user():
    """Client logged in as the given app user."""
    def use(user_id):
        app.dependency_overrides[current_identity] = lambda: Identity(user_id, key_id="test")
        return TestClient(app)
    yield use
    app.dependency_overrides.clear()


@pytest.fixture
def trace_id():
    tid = secrets.token_hex(16)
    yield tid
    get_redis().delete(f"t2s:trace:{tid}")


def test_vote_becomes_a_score_on_the_trace(lf, as_user, trace_id):
    trace_owner.remember_owner(trace_id, "demo")
    r = as_user("demo").post("/v1/feedback", json={"trace_id": trace_id, "rating": "up"})
    assert r.status_code == 204
    [s] = lf.scores
    assert (s["trace_id"], s["name"], s["value"], s["data_type"]) == (
        trace_id, "user-feedback", 1, "BOOLEAN")


def test_changing_the_vote_replaces_it(lf, as_user, trace_id):
    trace_owner.remember_owner(trace_id, "demo")
    c = as_user("demo")
    c.post("/v1/feedback", json={"trace_id": trace_id, "rating": "up"})
    c.post("/v1/feedback", json={"trace_id": trace_id, "rating": "down"})
    assert [s["value"] for s in lf.scores] == [1, 0]
    assert lf.scores[0]["score_id"] == lf.scores[1]["score_id"]     # same id → one vote


def test_cannot_rate_someone_elses_answer(lf, as_user, trace_id):
    trace_owner.remember_owner(trace_id, "admin_all")
    r = as_user("demo").post("/v1/feedback", json={"trace_id": trace_id, "rating": "down"})
    assert r.status_code == 404 and lf.scores == []


@pytest.mark.parametrize("user", ["demo", None])
def test_unknown_answer_or_user_is_refused(lf, as_user, trace_id, user):
    trace_owner.remember_owner(trace_id, None)                      # key without a user: not stored
    r = as_user(user).post("/v1/feedback", json={"trace_id": trace_id, "rating": "up"})
    assert r.status_code == 404 and lf.scores == []


@pytest.mark.parametrize("body", [
    {"trace_id": "../../x", "rating": "up"},
    {"trace_id": "a" * 32, "rating": "five stars"},
    {"trace_id": "a" * 32},
])
def test_bad_input_is_422(lf, as_user, body):
    assert as_user("demo").post("/v1/feedback", json=body).status_code == 422


def test_login_is_required(lf):
    r = TestClient(app).post("/v1/feedback", json={"trace_id": "a" * 32, "rating": "up"})
    assert r.status_code == 401


def test_tracing_off_or_redis_down_is_503(lf, as_user, monkeypatch):
    body = {"trace_id": "a" * 32, "rating": "up"}

    def down(*a):
        raise RedisError("down")
    monkeypatch.setattr(feedback_api, "is_owner", down)
    assert as_user("demo").post("/v1/feedback", json=body).status_code == 503
    monkeypatch.setattr(tracing, "get_langfuse", lambda: None)
    assert as_user("demo").post("/v1/feedback", json=body).status_code == 503


def test_every_answer_saves_its_owner_and_expires(monkeypatch, trace_id):
    monkeypatch.setattr(query_api, "new_trace_id", lambda: trace_id)
    query_api.run_config(query_api.QueryRequest(question="q"), "demo")
    assert trace_owner.is_owner(trace_id, "demo")
    assert 0 < get_redis().ttl(f"t2s:trace:{trace_id}") <= 24 * 60 * 60

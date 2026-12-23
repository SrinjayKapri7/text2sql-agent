"""Rate limits + daily cost limits. Real Redis, fake agent (no LLM)."""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from langchain_openai import ChatOpenAI
from pydantic import BaseModel
from redis import RedisError

from app.api import query as query_api
from app.core import cost, limits, security
from app.core.config import get_settings
from app.core.security import Identity
from app.db import users
from app.main import app
from app.memory.redis_client import get_redis

client = TestClient(app)
S = get_settings()
API_KEY = {"X-API-Key": S.api_key_list[0]}
ANA, BOB = Identity("demo", email="ana@example.com"), Identity("demo", email="bob@example.com")
Q = {"question": "orders per state"}


def small(**changes):
    """The normal settings with some limits changed."""
    base = {"questions_per_minute": 3, "requests_per_minute": 5, "user_daily_usd": 0.10,
            "app_daily_usd": 1.00, "question_reserve_usd": 0.02}
    return S.model_copy(update={**base, **changes})


def spent(prefix, who="app"):
    return int(get_redis().get(f"{prefix}:usd:{limits._today()}:{who}") or 0)


def refused(identity, s):
    with pytest.raises(HTTPException) as e:
        limits.reserve_question(identity, s)
    return e.value


@pytest.fixture
def login(monkeypatch):
    """Headers of a visitor who signed in with Google."""
    monkeypatch.setattr(users, "resolve_user", lambda email, touch=False: "demo")

    def headers(email):
        now = int(time.time())
        token = jwt.encode({"sub": email, "iss": security.JWT_ISSUER, "aud": security.JWT_AUDIENCE,
                            "iat": now, "exp": now + 60},
                           S.auth_jwt_secret.get_secret_value(), algorithm="HS256")
        return {"Authorization": f"Bearer {token}"}
    return headers


@pytest.fixture
def use_settings():
    def use(s):
        app.dependency_overrides[get_settings] = lambda: s
    yield use
    app.dependency_overrides.clear()


class Agent:
    """Fake graph. `tokens` = what its one LLM call used (gpt-4.1)."""

    def __init__(self, tokens=(1000, 100), error=None):
        self.tokens, self.error, self.calls = tokens, error, 0

    def _llm_call(self, config):
        self.calls += 1
        if self.error:
            raise self.error
        for cb in config["callbacks"]:
            cb.on_llm_end(llm_result("gpt-4.1-2025-04-14", *self.tokens))

    def invoke(self, inp, config=None):
        self._llm_call(config)
        return {"question": inp["question"], "sql": "SELECT 1", "columns": ["n"], "rows": [(1,)]}

    def stream(self, inp, stream_mode, config=None):
        yield "updates", {"input_guard": {}}
        self._llm_call(config)
        yield "values", {"question": inp["question"], "sql": "SELECT 1", "columns": ["n"], "rows": [(1,)]}


def llm_result(model, tokens_in, tokens_out):
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, LLMResult
    msg = AIMessage(content="", response_metadata={"model_name": model}, usage_metadata={
        "input_tokens": tokens_in, "output_tokens": tokens_out, "total_tokens": tokens_in + tokens_out})
    return LLMResult(generations=[[ChatGeneration(message=msg)]])


@pytest.fixture
def agent(monkeypatch):
    def use(**kw):
        a = Agent(**kw)
        monkeypatch.setattr(query_api, "get_graph", lambda: a)
        return a
    return use


# ---------- questions per minute ----------
def test_too_many_questions_are_refused_with_retry_after():
    s = small()
    for _ in range(3):
        limits.reserve_question(ANA, s).settle()
    e = refused(ANA, s)
    assert e.status_code == 429 and e.detail["code"] == "rate"
    assert 1 <= int(e.headers["Retry-After"]) <= 60


def test_visitors_do_not_use_up_each_others_questions():
    """All visitors share the app user 'demo': the limit must be per email."""
    s = small()
    for _ in range(3):
        limits.reserve_question(ANA, s).settle()
    limits.reserve_question(BOB, s).settle()                 # still allowed
    assert refused(ANA, s).detail["code"] == "rate"


def test_window_slides(monkeypatch):
    s = small()
    now = time.time()
    monkeypatch.setattr(limits.time, "time", lambda: now)
    for _ in range(3):
        limits.reserve_question(ANA, s).settle()
    now += 59
    assert refused(ANA, s).headers["Retry-After"] == "1"
    now += 2
    limits.reserve_question(ANA, s).settle()                 # the old ones are out of the window


# ---------- dollars per day ----------
def test_daily_budget_of_one_visitor():
    s = small(questions_per_minute=100)
    q = limits.reserve_question(ANA, s)
    q.meter.on_llm_end(llm_result("gpt-4.1", 40_000, 1_000))  # $0.088 of $0.10
    q.settle()
    e = refused(ANA, s)
    assert e.status_code == 429 and e.detail["code"] == "user_budget"
    assert int(e.headers["Retry-After"]) <= 24 * 60 * 60
    limits.reserve_question(BOB, s)                          # Bob has his own budget


def test_whole_app_budget_stops_many_accounts():
    s = small(app_daily_usd=0.05)
    limits.reserve_question(ANA, s)
    limits.reserve_question(BOB, s)
    e = refused(Identity("demo", email="carl@example.com"), s)
    assert e.detail["code"] == "app_budget"


def test_new_day_new_budget(monkeypatch):
    s = small(user_daily_usd=0.02)
    limits.reserve_question(ANA, s)
    assert refused(ANA, s).detail["code"] == "user_budget"
    monkeypatch.setattr(limits, "_today", lambda: "2099-01-01")
    limits.reserve_question(ANA, s)


def test_parallel_questions_cannot_pass_the_budget_together():
    s = small(questions_per_minute=100)                      # $0.10 / $0.02 reserve = 5 questions

    def ask(_):
        try:
            return limits.reserve_question(ANA, s)
        except HTTPException:
            return None
    with ThreadPoolExecutor(20) as pool:
        allowed = [q for q in pool.map(ask, range(20)) if q]
    assert len(allowed) == 5


def test_a_refused_question_costs_nothing(own_limits):
    s = small(questions_per_minute=1)
    limits.reserve_question(ANA, s).settle()
    before = spent(own_limits)
    refused(ANA, s)
    assert spent(own_limits) == before


def test_real_cost_replaces_the_reservation(own_limits):
    q = limits.reserve_question(ANA, small())
    assert spent(own_limits) == 20_000                       # reserved: $0.02
    q.meter.on_llm_end(llm_result("gpt-4o-mini-2024-07-18", 1000, 100))   # $0.00021
    q.settle()
    q.settle()                                               # twice = still counted once
    assert spent(own_limits) == 210 + cost.EMBEDDINGS_MICRO_USD


def test_closed_tab_or_unknown_usage_keeps_the_reservation(own_limits):
    limits.reserve_question(ANA, small()).settle(finished=False)
    assert spent(own_limits) == 20_000
    q = limits.reserve_question(ANA, small())
    q.meter.uncertain = True
    q.settle()
    assert spent(own_limits) == 40_000


# ---------- who gets which limit ----------
def test_owner_and_scripts_get_the_higher_limits():
    s = small(admin_emails="owner@example.com", trusted_questions_per_minute=77)
    assert limits.limits_for(Identity("x", email="owner@example.com"), s).questions_per_minute == 77
    assert limits.limits_for(Identity("admin_all", key_id="abc"), s).questions_per_minute == 77
    assert limits.limits_for(ANA, s).questions_per_minute == 3


def test_no_email_or_key_in_redis(own_limits):
    limits.reserve_question(ANA, small())
    names = b" ".join(get_redis().scan_iter(f"{own_limits}:*")).decode()
    assert names and "ana" not in names and "@" not in names


# ---------- Redis down ----------
def test_redis_down_means_no_questions(monkeypatch, agent):
    a = agent()

    class Down:
        def eval(self, *args):
            raise RedisError("down")
    monkeypatch.setattr(limits, "get_redis", lambda: Down())
    r = client.post("/v1/query", json=Q, headers=API_KEY)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "unavailable"
    assert a.calls == 0


# ---------- through the API ----------
@pytest.mark.parametrize("path", ["/v1/query", "/v1/query/stream"])
def test_api_counts_the_real_cost(path, agent, login, own_limits):
    agent(tokens=(1000, 100))
    r = client.post(path, json=Q, headers=login("ana@example.com"))
    assert r.status_code == 200
    assert spent(own_limits) == 2800 + cost.EMBEDDINGS_MICRO_USD       # 1000 × $2 + 100 × $8 per 1M


@pytest.mark.parametrize("path", ["/v1/query", "/v1/query/stream"])
def test_api_answers_429_before_the_agent_runs(path, agent, login, use_settings):
    a = agent()
    use_settings(small(questions_per_minute=1))
    h = login("ana@example.com")
    assert client.post(path, json=Q, headers=h).status_code == 200
    r = client.post(path, json=Q, headers=h)
    assert r.status_code == 429 and a.calls == 1
    assert r.json()["detail"]["message"] == limits.MESSAGES["rate"]
    assert client.post(path, json=Q, headers=login("bob@example.com")).status_code == 200


def test_invalid_question_costs_nothing(agent, login, own_limits):
    agent()
    r = client.post("/v1/query", json={"question": ""}, headers=login("ana@example.com"))
    assert r.status_code == 422 and spent(own_limits) == 0


def test_agent_crash_still_settles(agent, login, own_limits):
    agent(error=RuntimeError("boom"))
    r = client.post("/v1/query/stream", json=Q, headers=login("ana@example.com"))
    assert json.loads(r.text.strip().split("data: ")[-1])["status"] == "error"
    assert spent(own_limits) == cost.EMBEDDINGS_MICRO_USD              # no LLM call was billed


def test_closed_tab_keeps_the_reservation(agent, own_limits):
    agent()
    quota = limits.reserve_question(ANA, small())
    stream = query_api.query_stream(query_api.QueryRequest(**Q), "demo", quota)
    next(stream)                                             # first step arrives ...
    stream.close()                                           # ... and the visitor leaves
    assert spent(own_limits) == 20_000


@pytest.mark.parametrize("method, path, body", [
    ("GET", "/v1/ping", None),
    ("GET", "/v1/me", None),
    ("GET", "/v1/usage", None),
    ("POST", "/v1/feedback", {"trace_id": "a" * 32, "rating": "up"}),
])
def test_every_other_endpoint_is_limited_too(method, path, body, login, use_settings, monkeypatch):
    from app.api import routes
    monkeypatch.setattr(routes, "run_query", lambda *a, **k: ([], [[["SP"]]]))
    use_settings(small(requests_per_minute=2))
    h = login("ana@example.com")
    codes = [client.request(method, path, json=body, headers=h).status_code for _ in range(3)]
    assert codes[2] == 429 and 429 not in codes[:2]


# ---------- today's credit in dollars (shown in the UI) ----------
def test_credit_shows_my_money_and_the_apps_money(agent, login, use_settings):
    agent(tokens=(10_000, 624))                              # $0.024992 + embeddings
    use_settings(small())                                    # $0.10 per visitor, $1 for the app
    ana, bob = login("ana@example.com"), login("bob@example.com")

    def credit(h):
        return client.get("/v1/usage", headers=h).json()
    assert credit(ana) == {"you": {"left_usd": 0.1, "limit_usd": 0.1, "used_up": False},
                           "app": {"left_usd": 1.0, "limit_usd": 1.0, "used_up": False}}
    client.post("/v1/query", json=Q, headers=ana)
    assert credit(ana)["you"]["left_usd"] == pytest.approx(0.075, abs=1e-4)
    assert credit(bob)["you"]["left_usd"] == 0.1             # Bob's own money: untouched
    assert credit(bob)["app"]["left_usd"] == pytest.approx(0.975, abs=1e-4)      # shared


def test_used_up_exactly_when_the_next_question_is_refused():
    s = small(user_daily_usd=0.05)                           # $0.02 reserve → 2 questions
    limits.reserve_question(ANA, s)
    assert limits.credit(ANA, s)["you"]["used_up"] is False
    limits.reserve_question(ANA, s)
    assert limits.credit(ANA, s)["you"]["used_up"] is True
    assert refused(ANA, s).detail["code"] == "user_budget"


def test_app_limit_is_shown_as_its_own_reason():
    """Bob used nothing: he must not read 'your credit is used up'."""
    s = small(app_daily_usd=0.03)
    limits.reserve_question(ANA, s)
    bob = limits.credit(BOB, s)
    assert bob["you"]["used_up"] is False and bob["app"]["used_up"] is True
    assert refused(BOB, s).detail["code"] == "app_budget"


def test_usage_needs_login():
    assert client.get("/v1/usage").status_code == 401


# ---------- the meter, with a real ChatOpenAI client and a fake OpenAI server ----------
class Out(BaseModel):
    sql: str


def fake_openai(status=200, finish="stop"):
    def answer(request):
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "no"}})
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 1, "model": "gpt-4.1-2025-04-14",
            "choices": [{"index": 0, "finish_reason": finish,
                         "message": {"role": "assistant", "content": '{"sql": "SELECT 1"}'}}],
            "usage": {"prompt_tokens": 1500, "completion_tokens": 50, "total_tokens": 1550}})
    return ChatOpenAI(model="gpt-4.1", api_key="k", temperature=0, max_tokens=2000, max_retries=0,
                      http_client=httpx.Client(transport=httpx.MockTransport(answer)),
                      ).with_structured_output(Out)


def test_meter_reads_the_tokens_openai_reports():
    m = cost.CostMeter()
    fake_openai().invoke("hi", config={"callbacks": [m]})
    assert m.micro_usd == 1500 * 2 + 50 * 8 + cost.EMBEDDINGS_MICRO_USD
    assert m.uncertain is False


def test_refused_call_is_free_but_a_cut_off_answer_is_not():
    refused_call, cut_off = cost.CostMeter(), cost.CostMeter()
    with pytest.raises(Exception):
        fake_openai(status=500).invoke("hi", config={"callbacks": [refused_call]})
    assert refused_call.uncertain is False
    with pytest.raises(Exception):
        fake_openai(finish="length").invoke("hi", config={"callbacks": [cut_off]})
    assert cut_off.uncertain is True


def test_unknown_model_is_never_free():
    assert cost.price_of("gpt-4.1-2025-04-14") == (2.00, 8.00)
    assert cost.price_of("gpt-4.1-mini") == cost.UNKNOWN_PRICE
    assert cost.price_of("some-new-model") == cost.UNKNOWN_PRICE


def test_models_in_the_config_have_a_price():
    for model in (S.openai_model, S.openai_model_hard):
        assert cost.price_of(model) != cost.UNKNOWN_PRICE, f"add {model} to PRICES"

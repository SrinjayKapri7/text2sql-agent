"""JWT login (web UI) — no DB, no LLM: resolve_user and run_query are swapped for fakes."""
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app.api import query as query_api
from app.api import routes
from app.core import security
from app.core.config import get_settings
from app.db import users
from app.main import app

client = TestClient(app)
SECRET = get_settings().auth_jwt_secret.get_secret_value()
API_KEY = get_settings().api_key_list[0]


def make_token(sub="Recruiter@Example.com", *, secret=SECRET, iss=security.JWT_ISSUER,
               aud=security.JWT_AUDIENCE, lifetime=300, iat_offset=0, alg="HS256", drop=()):
    now = int(time.time()) + iat_offset
    claims = {"sub": sub, "iss": iss, "aud": aud, "iat": now, "exp": now + lifetime}
    for k in drop:
        claims.pop(k)
    return jwt.encode(claims, secret, algorithm=alg)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    calls = []

    def fake_resolve(email, *, touch=False):
        calls.append((email, touch))
        return "admin_all" if email == "owner@example.com" else "demo"

    monkeypatch.setattr(users, "resolve_user", fake_resolve)
    monkeypatch.setattr(routes, "run_query",
                        lambda sql, user_id=None: (["my_states"], [[["SP", "RJ", "MG"]]]))
    return calls


def test_valid_token_gives_me(fakes):
    r = client.get("/v1/me", headers=bearer(make_token()))
    assert r.status_code == 200
    assert r.json() == {"user_id": "demo", "email": "recruiter@example.com",
                        "states": ["MG", "RJ", "SP"]}
    assert ("recruiter@example.com", True) in fakes          # /me updates last_login


@pytest.mark.parametrize("token", [
    make_token(lifetime=-120),                               # expired (beyond 30 s leeway)
    make_token(secret="x" * 40),                             # signed with another secret
    make_token(aud="some-other-api"),
    make_token(iss="evil-ui"),
    make_token(lifetime=3600),                               # lives too long (> 10 min)
    make_token(drop=("exp",)),
    make_token(drop=("iat",)),
    make_token(sub="not-an-email"),
    make_token(alg="HS512"),                                 # only HS256 is accepted
    "not.a.jwt",
])
def test_bad_tokens_are_401(token):
    assert client.get("/v1/me", headers=bearer(token)).status_code == 401


def test_alg_none_is_refused():
    now = int(time.time())
    token = jwt.encode({"sub": "a@b.com", "iss": security.JWT_ISSUER,
                        "aud": security.JWT_AUDIENCE, "iat": now, "exp": now + 60},
                       key=None, algorithm="none")
    assert client.get("/v1/me", headers=bearer(token)).status_code == 401


def test_bad_token_does_not_fall_back_to_api_key():
    headers = {**bearer(make_token(secret="y" * 40)), "X-API-Key": API_KEY}
    assert client.get("/v1/me", headers=headers).status_code == 401


def test_no_credentials_is_401():
    assert client.get("/v1/me").status_code == 401
    assert client.post("/v1/query", json={"question": "x"}).status_code == 401


def test_api_key_still_works_for_scripts():
    r = client.get("/v1/me", headers={"X-API-Key": API_KEY})
    assert r.status_code == 200
    assert r.json()["email"] is None
    assert r.json()["user_id"] == get_settings().api_key_users[API_KEY]


class SeeUser:
    def __init__(self):
        self.seen = None

    def invoke(self, inp, config=None):
        self.seen = inp
        return {"error": "off_topic: only shop data"}


def test_query_runs_as_the_token_user_not_the_body(monkeypatch, fakes):
    g = SeeUser()
    monkeypatch.setattr(query_api, "get_graph", lambda: g)
    r = client.post("/v1/query", json={"question": "x", "user_id": "admin_all"},
                    headers=bearer(make_token("someone@example.com")))
    assert r.status_code == 200
    assert g.seen["user_id"] == "demo"
    assert ("someone@example.com", False) in fakes            # queries don't touch last_login


def test_owner_token_maps_to_admin(monkeypatch):
    g = SeeUser()
    monkeypatch.setattr(query_api, "get_graph", lambda: g)
    client.post("/v1/query", json={"question": "x"}, headers=bearer(make_token("owner@example.com")))
    assert g.seen["user_id"] == "admin_all"


def test_short_secret_is_refused_at_startup():
    from pydantic import ValidationError

    from app.core.config import Settings
    with pytest.raises(ValidationError):
        Settings(_env_file=None, postgres_db="d", postgres_readonly_user="u",
                 postgres_readonly_password="p", postgres_audit_user="a",
                 postgres_audit_password="p", openai_api_key="k", api_keys="k1:x",
                 postgres_auth_password="p", auth_jwt_secret="short")


def test_two_visitors_share_the_access_level_but_not_the_person(monkeypatch):
    """RLS uses user_id; chat memory uses person. Same chat id, different person → different memory."""
    seen = []
    for email in ("ana@example.com", "bob@example.com", "ANA@example.com"):
        g = SeeUser()
        monkeypatch.setattr(query_api, "get_graph", lambda: g)
        client.post("/v1/query", headers=bearer(make_token(email)), json={
            "question": "x", "conversation_id": "8a1b6c2e-3f4d-4e5a-9b8c-7d6e5f4a3b2c",
            "person": "someone-else"})
        seen.append(g.seen)
    ana, bob, ana_again = seen
    assert ana["user_id"] == bob["user_id"] == "demo"
    assert ana["person"] != bob["person"] and ana["person"] == ana_again["person"]
    assert "someone-else" not in (ana["person"], bob["person"])       # the body can't choose it
    assert "ana" not in ana["person"]
